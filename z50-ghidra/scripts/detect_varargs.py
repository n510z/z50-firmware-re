#!/usr/bin/env python3
"""detect_varargs.py — поиск функций с переменным числом аргументов (printf-типа).

Признак [S] — ARM AAPCS-пролог variadic-функции: безымянные регистровые
аргументы r1..r3 сбрасываются в стек ВПЛОТНУЮ к стековым аргументам
(push {r1-r3} / stmdb), и адрес первого из них уходит дальше как va_list.
В декомпиляте Гидры это выглядит так:

    uStack_c = param_2;  uStack_8 = param_3;  uStack_4 = param_4;
    FUN_11aec768(buf, 0x60, param_1, &uStack_c);      // vsnprintf(..., fmt, ap)

Правило: есть цепочка `<x>_K = param_N; ... uStack_4 = param_4;` с шагом 4
по смещению (uStack_c/8/4 ↔ param_2/3/4), и `&<первая>` встречается в теле.
Тогда именованных параметров = N-1 (для примера выше — 1: fmt).
Пустые тела (`return;`) с плавающей арностью в местах вызова и строковым
первым аргументом — отключённые логгеры: variadic с 1 именованным.

Выход: build/varargs.tsv (addr \t named \t reason) — вход Z50VarArgs.java
(помечает сигнатуры в Гидре как varargs перед экспортом).
Запуск: python scripts/detect_varargs.py [--export-dir DIR]   (по умолчанию firmware/auto)
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

DEF_RE = re.compile(r"^[A-Za-z_][\w \t\*]*?\b((?:thunk_)?FUN_([0-9a-f]{8}))\s*\(([^)]*)\)\s*\{",
                    re.M)
SPILL_RE = re.compile(r"\b((?:uStack|local)_([0-9a-f]+))\s*=\s*param_([1-4])\s*;")


def detect(body: str):
    """-> named-count или None"""
    # param_N -> {смещение: имя}; один параметр может копироваться в несколько слотов
    spills = {}
    for m in SPILL_RE.finditer(body):
        spills.setdefault(int(m.group(3)), {})[int(m.group(2), 16)] = m.group(1)
    if 4 not in spills.get(4, {}):
        return None                     # r3 должен лечь в самое верхнее слово кадра
    n = 4
    while n - 1 >= 1 and (4 * (5 - n) + 4) in spills.get(n - 1, {}):
        n -= 1
    if n == 1:
        return None                     # r0 в va-область не кладут (именованных ≥1)
    first_var = spills[n][4 * (5 - n)]
    if not re.search(r"&" + re.escape(first_var) + r"\b", body):
        return None
    return n - 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--export-dir", help="каталог export (c/**.c); по умолчанию firmware/auto")
    ap.add_argument("--out", default=str(ROOT / "build" / "varargs.tsv"))
    args = ap.parse_args()
    src_root = Path(args.export_dir) / "c" if args.export_dir else ROOT / "firmware" / "auto"

    found = {}
    for fp in src_root.rglob("*.c"):
        text = fp.read_text(encoding="utf-8", errors="replace")
        for m in DEF_RE.finditer(text):
            body = text[m.end():]
            end = body.find("\n}\n")
            body = body[:end if end > 0 else len(body)]
            params = m.group(3).strip()
            if params.count(",") + 1 > 4:
                continue                # стековые параметры у определения — не трогаем
            named = detect(body)
            if named is not None:
                found[m.group(2)] = (named, "spill-r%d-r3" % named)

    # отключённые логгеры: пустое тело + плавающая арность + строка первым (arity_report)
    rep = ROOT / "build" / "arity-report.json"
    if rep.exists():
        for r in json.loads(rep.read_text(encoding="utf-8")).get("spread", []):
            if r["str_first"] and r["def"] == 0 and r["addr"] not in found \
                    and len(r["calls"]) >= 3:
                found[r["addr"]] = (1, "empty-log-stub")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="\n") as f:
        for a in sorted(found):
            f.write(f"{a}\t{found[a][0]}\t{found[a][1]}\n")
    by = {}
    for n, why in found.values():
        by[why] = by.get(why, 0) + 1
    print(f"variadic-функций: {len(found)} {by} -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
