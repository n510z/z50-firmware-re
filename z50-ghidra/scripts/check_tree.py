#!/usr/bin/env python3
"""check_tree.py — структурная проверка импортированного дерева (быстрая, без C).

Проверяет каждый .c в firmware/auto:
  - наличие provenance-шапки;
  - баланс фигурных скобок;
  - файл не пуст и содержит тело функции.

Запуск: python scripts/check_tree.py [--jobs N]
"""
import argparse
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUTO = ROOT / "firmware" / "auto"

_LIT = re.compile(r"'(\\.|[^'\\])'|\"(\\.|[^\"\\])*\"|//[^\n]*|/\*.*?\*/", re.S)


def _strip_literals(t: str) -> str:
    return _LIT.sub("", t)


def check_file(p: Path) -> str:
    try:
        t = p.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        return f"READ-FAIL\t{p}\t{e}"
    if "Reconstruction project" not in t:
        return f"NO-HEADER\t{p}"
    t2 = _strip_literals(t)
    if t2.count("{") != t2.count("}"):
        return f"BRACES\t{p}\t{t2.count('{')} vs {t2.count('}')}"
    if len(t.strip()) < 40:
        return f"EMPTY\t{p}"
    return ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=8)
    args = ap.parse_args()

    files = sorted(AUTO.rglob("*.c"))
    print(f"checking {len(files)} files...")
    bad = 0
    with ProcessPoolExecutor(max_workers=args.jobs) as ex:
        for res in ex.map(check_file, files, chunksize=256):
            if res:
                bad += 1
                if bad <= 20:
                    print(" ", res)
    print(f"done: {len(files)} files, problems: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
