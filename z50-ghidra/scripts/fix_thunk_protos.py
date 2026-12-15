#!/usr/bin/env python3
"""fix_thunk_protos.py — прототипы переходников по их определениям (план 100 %, этап 2).

import_ghidra объявляет переходники `extern T thunk_…();` (без списка аргументов):
сигнатура Гидры у переходника часто фиктивна, а места вызова передают разное число
аргументов. Но в C такое объявление НЕСОВМЕСТИМО с определением, если у него есть
параметр, меняющийся при продвижении аргументов (`undefined1`, `byte`, `short`,
`float`…), или `...` — gcc: «conflicting types» в файле самого переходника
(главный CPU 73 файла, ARM926 14 — переходники к логгеру FUN_c10913e4 с `...`).

Для каждого такого переходника смотрим все места вызова в дереве:
  - все вызовы совпадают с определением по числу аргументов (для `...` — не меньше
    обязательных) → полный прототип из определения;
  - иначе, если имя используется только в вызовах → объявление убираем (gnu89:
    неявное объявление у вызывающих, конфликта нет); строка-комментарий остаётся;
  - иначе (имя берут как адрес) → `()` как было (остаток, этап 5).

Правит firmware/protos{-arm926}/*/protos.h на месте; import_ghidra вызывает в конце.
Запуск: python scripts/fix_thunk_protos.py [--dry]   (env Z50_TREE=arm926 — ARM926)
"""
import argparse
import csv
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TREE_SFX = f"-{os.environ['Z50_TREE']}" if os.environ.get("Z50_TREE") else ""

THUNK_DECL_RE = re.compile(r"^extern (.+?) (thunk_\w+)\(\); /\* 0x([0-9a-f]{8}) thunk \*/$", re.M)
# типы, которые меняются при продвижении аргументов (default argument promotions)
PROMOTED = {"undefined", "undefined1", "undefined2", "byte", "char", "uchar", "sbyte", "short",
            "ushort", "word", "bool", "float", "wchar16", "signed char", "unsigned char",
            "unsigned short", "short int", "unsigned short int"}


def split_args(s: str) -> list:
    """Аргументы через запятую на верхнем уровне скобок."""
    out, depth, cur = [], 0, []
    for ch in s:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if "".join(cur).strip():
        out.append("".join(cur).strip())
    return out


def param_type(p: str) -> str:
    """Тип параметра без имени: `undefined1 param_1` -> `undefined1`."""
    p = p.strip()
    m = re.match(r"^(.*?)\b[A-Za-z_]\w*\s*$", p)
    return re.sub(r"\s+", " ", (m.group(1) if m else p).strip())


def call_sites(text: str, names_re, def_name: str = None):
    """(имя, число аргументов) для каждого вызова; None — имя не в вызове."""
    for m in names_re.finditer(text):
        name = m.group(1)
        if name == def_name:
            continue
        j = m.end()
        while j < len(text) and text[j] in " \t\r\n":
            j += 1
        if j >= len(text) or text[j] != "(":
            yield name, None
            continue
        depth, k = 0, j
        while k < len(text):
            if text[k] == "(":
                depth += 1
            elif text[k] == ")":
                depth -= 1
                if depth == 0:
                    break
            k += 1
        inner = text[j + 1:k]
        yield name, (0 if not inner.strip() or inner.strip() == "void" else len(split_args(inner)))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    protos = ROOT / "firmware" / f"protos{TREE_SFX}"
    auto = ROOT / "firmware" / f"auto{TREE_SFX}"
    index = {r["addr"]: r for r in csv.DictReader(open(ROOT / "firmware" / f"INDEX{TREE_SFX}.csv",
                                                       encoding="utf-8"))}
    # 1) переходники с несовместимым определением
    cand = {}   # имя -> (ret, [типы параметров], variadic, def_line, protos.h)
    for ph in sorted(protos.glob("*/protos.h")):
        for m in THUNK_DECL_RE.finditer(ph.read_text(encoding="utf-8")):
            ret, name, addr = m.groups()
            row = index.get(addr)
            if not row:
                continue
            src = (ROOT / row["file"]).read_text(encoding="utf-8", errors="replace")
            # определение бывает перенесено: `void thunk_x\n    (params)`, `undefined4\nthunk_x(…`
            d = re.search(r"^([A-Za-z_][\w \t]*\**(?:[ \t]+|[ \t]*\n))" + re.escape(name)
                          + r"\s*\(([^;{)]*)\)[ \t]*$", src, re.M)
            if not d:
                continue
            params = [] if d.group(2).strip() in ("", "void") else split_args(re.sub(r"\s+", " ", d.group(2)))
            variadic = bool(params) and params[-1] == "..."
            fixed = [param_type(p) for p in params if p != "..."]
            if variadic or any(t in PROMOTED for t in fixed):
                plist = re.sub(r"\s+", " ", d.group(2)).strip()
                cand[name] = (ret, fixed, variadic, f"{d.group(1).strip()} {name}({plist})", ph)
    if not cand:
        print("переходников с несовместимым определением нет")
        return 0
    # 2) места вызова по всему дереву
    names_re = re.compile(r"\b(" + "|".join(sorted(map(re.escape, cand), key=len, reverse=True)) + r")\b")
    arities, nonc = defaultdict(set), defaultdict(int)
    for p in auto.rglob("*.c"):
        text = p.read_text(encoding="utf-8", errors="replace")
        if not names_re.search(text):
            continue
        own = re.search(r"^[A-Za-z_][\w \t]*\**(?:[ \t]+|[ \t]*\n)(thunk_\w+)\s*\([^;{)]*\)[ \t]*$",
                        text, re.M)
        own = own.group(1) if own and own.group(1) in cand else None
        for name, n in call_sites(text, names_re, own):
            if n is None:
                nonc[name] += 1
            else:
                arities[name].add(n)
    # 3) решение и правка
    stats = defaultdict(int)
    edits = defaultdict(dict)   # protos.h -> {старая строка: новая}
    for name, (ret, fixed, variadic, defline, ph) in sorted(cand.items()):
        ar = arities.get(name, set())
        ok = all(n >= len(fixed) for n in ar) if variadic else ar <= {len(fixed)}
        old = re.search(r"^extern .+? " + re.escape(name) + r"\(\); /\* 0x[0-9a-f]{8} thunk \*/$",
                        ph.read_text(encoding="utf-8"), re.M).group(0)
        tag = old[old.index("/* "):]
        if ok:
            new = f"extern {defline}; {tag[:-3]}, прототип по определению */"
            stats["proto"] += 1
        elif not nonc.get(name):
            new = (f"/* {name}: без прототипа — вызовы с разным числом аргументов "
                   f"{sorted(ar)}, определение {len(fixed)}{'+' if variadic else ''}; {tag[3:]}")
            stats["dropped"] += 1
        else:
            stats["kept()"] += 1
            continue
        edits[ph][old] = new
    for ph, rep in edits.items():
        t = ph.read_text(encoding="utf-8")
        for o, n in rep.items():
            t = t.replace(o, n)
        if not a.dry:
            ph.write_text(t, encoding="utf-8", newline="\n")
    print(f"{TREE_SFX or 'main'}: переходников с несовместимым определением {len(cand)}: "
          f"прототип по определению {stats['proto']}, без прототипа {stats['dropped']}, "
          f"оставлено () {stats['kept()']}{' (dry)' if a.dry else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
