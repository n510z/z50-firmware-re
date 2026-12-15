#!/usr/bin/env python3
"""gen_data_protos.py — extern-декларации данных (DAT_/UNK_/PTR_/строки) для auto-дерева.

Проблема [из RECONSTRUCTION-STATUS]: Ghidra хранит ТИПЫ данных в своей БД, а в
C-экспорте ссылки DAT_xxx/_DAT_xxx/UNK_xxx нигде не объявлены → файл не
компилируется даже синтаксически (undeclared identifier). Это главный рычаг
cc-check (30% база).

Решение: один проход по дереву собирает ВСЕ идентификаторы данных и контексты
использования, классифицирует и генерирует:
  - firmware/protos/data_decls.h  — все декларации (для линковок/справки)
  - build/data_decls.json         — {идент: строка-декларация} для cc_check
    (per-file инъекция: в каждый файл подставляются ТОЛЬКО его идентификаторы)

Классификация использования:
  cast    (DAT_x *)                -> typedef struct {…} DAT_x;   (редко)
  indexed DAT_x[…]                 -> extern undefined1 DAT_x[];  (массив)
  scalar  DAT_x = / = DAT_x        -> extern undefined4 DAT_x;    (слово)
  _DAT_x                           -> extern undefined4 _DAT_x;   (слово-алиас)
  UNK_x                            -> extern undefined1 UNK_x[];  (неизв. размер)
  PTR_x                            -> extern void *PTR_x;         (указатель-объект)

Запуск: python scripts/gen_data_protos.py [--apply-cc]
"""
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# env Z50_TREE=arm926 — дерево второго процессора (см. cc_check.TREE_SFX)
TREE_SFX = f"-{os.environ['Z50_TREE']}" if os.environ.get("Z50_TREE") else ""
AUTO = ROOT / "firmware" / f"auto{TREE_SFX}"
OUT_H = ROOT / "firmware" / f"protos{TREE_SFX}" / "data_decls.h"
OUT_JSON = ROOT / "build" / f"data_decls{TREE_SFX}.json"

# + строковые метки Гидры s_<текст>_<адрес> / u_… (UTF-16) и PTR_ на них/на DAT_
# (в дереве ARM926 строки не встроены литералами) [2026-11-09]
# [2026-11-09, план 100 % этап 1д] + DAT_x_N (суффикс Гидры), _FUN_/_UNK_/_LAB_ (слово по
# адресу функции/метки), любые PTR_…<адрес> (PTR_PTR_, PTR_LAB_x_1_y)
IDENT_RE = re.compile(r"\b(_?DAT_[0-9a-fA-F]+(?:_\d+)?|_?UNK_[0-9a-fA-F]+"
                      r"|_(?:FUN|LAB)_[0-9a-fA-F]{8}"
                      r"|PTR_\w*?[0-9a-fA-F]{8}"
                      r"|[su]_\w+?_[0-9a-fA-F]{8})\b")
_DATA_NAME = r"(?:_?DAT|_?UNK)_[0-9a-fA-F]+(?:_\d+)?"
CAST_PTR_RE = re.compile(r"\(\s*(" + _DATA_NAME + r")\s*\*+\s*\)")
CAST_PLAIN_RE = re.compile(r"\(\s*(" + _DATA_NAME + r")\s*\)(?=\s*(?:[\w(~!]|\*(?!=)|&(?!&)))")
_PREV_WORD_RE = re.compile(r"(\w+)\s*$")


def cast_names(text: str) -> set:
    """Метки, стоящие в позиции ТИПА приведения [этап 1а]. `(DAT_x *)` — всегда;
    `(DAT_x)` — только если дальше операнд и перед `(` нет имени/`)`/`]`: иначе это
    вызов `f(DAT_x)`, `switch(DAT_x)`, `if (DAT_x)` (кроме `return (DAT_x)y`).
    Раньше любой `(DAT_x)` объявлял метку типом — 202 из 219 файлов ARM926 не
    компилировались только из-за этого."""
    out = {m.group(1) for m in CAST_PTR_RE.finditer(text)}
    for m in CAST_PLAIN_RE.finditer(text):
        before = text[max(0, m.start() - 40):m.start()].rstrip()
        if before and (before[-1] in ")]" or before[-1].isalnum() or before[-1] == "_"):
            w = _PREV_WORD_RE.search(before)
            if not (w and w.group(1) == "return"):
                continue
        out.add(m.group(1))
    return out


def struct_types(tree_sfx: str) -> dict:
    """Адрес → (тип, число записей) из STRUCTURES сида типов (gen_type_seed) —
    именованные данные с известной структурой объявляются ею: `sensor_ctx.driver_blob`,
    `resizer_t2_table[i].count` [этап 3, 2026-11-10]. Только главное дерево."""
    if tree_sfx:
        return {}
    try:
        from gen_type_seed import STRUCTURES
    except ImportError:
        return {}
    return {int(s["addr"], 16): (s["name"], s.get("count")) for s in STRUCTURES if s.get("addr")}


def named_data(tree_sfx: str) -> dict:
    """Данные с именами из symbols (kind != func) и «функции», которых нет в дереве
    (адрес в данных, напр. buffer_pool_static_table) — им тоже нужны объявления
    [этап 1е]. Без имён, уже объявленных во включаемых all_protos.h заголовках.
    Возвращает {имя: адрес}."""
    sp = ROOT / "symbols" / ("symbols-arm926.json" if tree_sfx else "symbols.json")
    idx = ROOT / "firmware" / f"INDEX{tree_sfx}.csv"
    if not sp.exists():
        return {}
    syms = json.loads(sp.read_text(encoding="utf-8"))["symbols"]
    in_tree = set()
    if idx.exists():
        import csv
        in_tree = {r["addr"] for r in csv.DictReader(open(idx, encoding="utf-8"))}
    names = {v["name"]: int(k, 16) for k, v in syms.items()
             if v["kind"] != "func" or int(k, 16) and f"{int(k, 16):08x}" not in in_tree}
    protos = ROOT / "firmware" / f"protos{tree_sfx}" / "all_protos.h"
    hdr = ""
    if protos.exists():
        for inc in re.findall(r'#include "\.\./include/([^"]+)"', protos.read_text(encoding="utf-8")):
            p = ROOT / "firmware" / "include" / inc
            if p.exists():
                hdr += p.read_text(encoding="utf-8", errors="replace")
    return {n: a for n, a in names.items()
            if n.isidentifier() and not re.search(r"\b" + re.escape(n) + r"\b", hdr)}


ALIAS_PREFIXES = ("_DAT_", "_FUN_", "_LAB_", "_UNK_")


def decls_for(name: str, kinds: set, casts: bool, stype=None):
    """(main, cast, object) — три варианта декларации для per-file выбора.
    stype — (тип, число записей) именованной структуры (struct_types)."""
    base = name.lstrip("_")
    obj = None
    if stype and not name.startswith("_"):
        t, cnt = stype
        obj = f"extern {t} {name}[{cnt}];" if cnt else f"extern {t} {name};"
    elif "fcall" in kinds:
        obj = f"extern code *{name};"             # (*NAME)(…) — указатель на функцию [1в]
    elif "alias" in kinds:
        # слово-алиас Гидры `_DAT_x` / `_name` (4 байта по адресу метки); если его
        # разыменовывают или индексируют — указатель на слова [этап 3, 2026-11-10:
        # раньше всегда скаляр → 230 файлов главного дерева «unary '*' (have undefined4)»]
        obj = (f"extern undefined4 *{name};" if {"deref", "indexed"} & kinds
               else f"extern undefined4 {name};")
    elif base.startswith("PTR_"):
        # указатель-объект; не void *: `*(&PTR_x)[i]` и `return *PTR_x` — значение [этап 3]
        obj = f"extern undefined4 *{name};"
    elif base.startswith("s_"):
        obj = f"extern char {name}[];"
    elif base.startswith("u_"):
        obj = f"extern unsigned short {name}[];"
    elif base.startswith("UNK_"):
        # байт неизвестного размера: скаляр годится и для `&UNK_x + i`, `(&UNK_x)[i]`,
        # и для `UNK_x = 0xfe` (с [1] — «assignment to array») [этап 3]; [1] — если UNK_x[i]
        obj = f"extern undefined1 {name}[1];" if "indexed" in kinds else f"extern undefined1 {name};"
    elif ("indexed" in kinds and "word" in kinds) or "deref" in kinds:
        obj = f"extern undefined1 *{name};"       # универсально: указатель
    elif "indexed" in kinds:
        obj = f"extern undefined1 {name}[1];"
    else:
        obj = f"extern undefined4 {name};"
    if casts:
        typedef = f"typedef struct {{ undefined1 _[16]; }} {name};"
        return (typedef, typedef, obj)
    return (obj, None, obj)


def main() -> int:
    t0 = time.time()
    usage = defaultdict(Counter)     # name -> Counter(kind)
    files = sorted(AUTO.rglob("*.c"))
    named = named_data(TREE_SFX)
    stypes = struct_types(TREE_SFX)
    # `_name` — слово-алиас именованной метки (как `_DAT_x`): `_capture_delayed_stop_flag`
    named_re = re.compile(r"\b(_?(?:" + "|".join(sorted(map(re.escape, named), key=len, reverse=True))
                          + r"))\b") if named else None
    print(f"скан {len(files)} файлов… (именованных данных: {len(named)})")
    for p in files:
        text = p.read_text(encoding="utf-8", errors="replace")
        ids = set(IDENT_RE.findall(text))
        if named_re:
            ids |= set(named_re.findall(text))
        if not ids:
            continue
        casts = cast_names(text)
        # контексты: индексация, присваивание/чтение как слово
        for name in ids:
            esc = re.escape(name)
            c = usage[name]
            alias = name.startswith(ALIAS_PREFIXES) or (name.startswith("_") and name[1:] in named)
            if alias:
                c["alias"] += 1
            elif name in casts:
                c["cast"] += 1
            # (*NAME)(…) — вызов через указатель на функцию [1в]
            if re.search(r"\(\s*\*\s*" + esc + r"\s*\)\s*\(", text):
                c["fcall"] += 1
            # именованный символ, вызванный как функция, — это функция, не данные
            if not alias and name in named and re.search(r"(?<![\w*])" + esc + r"\s*\(", text):
                c["call"] += 1
            if re.search(esc + r"\s*\[", text):
                c["indexed"] += 1
            if re.search(r"[^_&]\b" + esc + r"\b\s*(=[^=]|\+=|-=|\|=|&=|\^=)", text) or \
               re.search(r"=\s*" + esc + r"\b", text):
                c["word"] += 1
            if re.search(r"&" + esc + r"\b", text):
                c["addr"] += 1
            # прямое разыменование `*DAT_x` (не умножение `a * DAT_x`): слово
            # здесь — указатель [2026-11-09, дерево ARM926: «unary '*' (have undefined4)»]
            # + после приведения без пробела: `(int)*DAT_x`, `(code *)*DAT_x` [1б];
            #   `) * DAT_x` с пробелами — умножение (так печатает Гидра)
            if re.search(r"(?:^|[=(,;!&|?:{}<>+\-~]|\breturn)\s*\*\s*" + esc + r"\b", text, re.M) or \
               re.search(r"\)\*" + esc + r"\b", text):
                c["deref"] += 1

    n_all = len(usage)
    # JSON v2: идент -> [main, cast|None, object] — выбор в cc_check per-file
    decls = {}
    for name, c in usage.items():
        if "call" in c and "fcall" not in c:
            continue   # именованная функция вне дерева, вызывается — прототип, не данные
        decls[name] = list(decls_for(name, set(c), "cast" in c, stypes.get(named.get(name))))

    classes = Counter(
        "cast" if "cast" in c else
        "fptr" if "fcall" in c else
        "string" if name.startswith(("s_", "u_")) else
        "array" if ("indexed" in c or name.lstrip("_").startswith(("UNK_", "PTR_"))) else
        ("word-alias" if name.startswith(("_DAT_", "_FUN_", "_LAB_", "_UNK_")) else "word")
        for name, c in usage.items() if name in decls)

    OUT_JSON.parent.mkdir(exist_ok=True)
    OUT_JSON.write_text(json.dumps(decls, ensure_ascii=False, sort_keys=True),
                        encoding="utf-8")

    hdr = ["/*",
           " * data_decls.h — автогенерация scripts/gen_data_protos.py. НЕ редактировать.",
           " *",
           " * Extern-декларации данных, на которые ссылается декомпилированный код",
           " * (DAT_/UNK_/PTR_). Типы — нижняя оценка по характеру использования:",
           " * индексация -> массив байт; иначе слово; _DAT_ — слово-алиас Гидры.",
           " * Идентификаторы с КАСТОМ (DAT_x*) — typedef-структуры; полная схема",
           " * (main/cast/object) — build/data_decls.json.",
           f" * Идентификаторов: {n_all} (word={classes['word']}, array={classes['array']},",
           f" * word-alias={classes['word-alias']}, cast={classes['cast']}).",
           " */",
           "#ifndef RECON_DATA_DECLS_H",
           "#define RECON_DATA_DECLS_H",
           "#include \"../include/ghidra_types.h\"",
           ""]
    body = [d[0] for d in sorted(decls.values())]
    hdr += body
    hdr += ["", "#endif /* RECON_DATA_DECLS_H */", ""]
    OUT_H.write_text("\n".join(hdr), encoding="utf-8")

    print(f"OK: уникальных идентификаторов {n_all}; "
          f"классы: {dict(classes)}")
    print(f"  {OUT_H} ({len(body)} строк), {OUT_JSON.name}")
    print(f"  {time.time()-t0:.0f} c")
    return 0


if __name__ == "__main__":
    sys.exit(main())
