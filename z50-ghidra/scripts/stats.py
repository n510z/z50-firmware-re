#!/usr/bin/env python3
"""stats.py — статистика reconstruction-дерева."""
import csv
import collections
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    idx = ROOT / "firmware" / "INDEX.csv"
    if not idx.exists():
        print("INDEX.csv нет — сначала make import")
        return 2
    mods = collections.Counter()
    origins = collections.Counter()
    evid = collections.Counter()
    named = 0
    total = 0
    with open(idx, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            total += 1
            mods[row["module"]] += 1
            origins[row["origin"]] += 1
            if row["evidence"]:
                evid[row["evidence"]] += 1
            if not row["name"].startswith("FUN_") and not row["name"].startswith("thunk_"):
                named += 1
    print(f"всего функций: {total}")
    print(f"с именами (не FUN_/thunk_): {named} ({100*named/total:.1f}%)")
    print("по происхождению:", dict(origins))
    print("по классу доказательности:", dict(evid))
    print(f"\nмодулей: {len(mods)}")
    for m, n in mods.most_common(30):
        print(f"  {n:6d}  {m}")
    rest = sum(n for _, n in mods.most_common()[30:])
    print(f"  ... ещё {rest} в остальных модулях")

    # диски
    auto = ROOT / "firmware" / "auto"
    nfiles = sum(1 for _ in auto.rglob("*.c"))
    size = sum(p.stat().st_size for p in auto.rglob("*.c"))
    print(f"\nфайлов .c: {nfiles}, суммарно {size/1e6:.1f} МБ")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
