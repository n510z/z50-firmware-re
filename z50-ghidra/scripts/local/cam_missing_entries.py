#!/usr/bin/env python3
"""cam_missing_entries.py — входы функций главного CPU, которые Гидра не создала, но
которые вызывают Arm926Cam_*/Arm926CamReq_* (docs/ARM926-RU.md §8.3).

Ищет в z50-eg-stock.bin все Thumb BL на эти функции; для мест вызова вне функций
дерева (firmware/INDEX.csv) берёт ближайший предшествующий пролог `push {…,lr}`
(0xb5xx) или `stmdb sp!,{…,lr}` (0xe92d 0x4xxx), лежащий после конца предыдущей
известной функции. Пишет symbols/main-extra-entries.txt (Thumb-входы для
Z50FullSeed.java: добавить к entries.tsv перед прогоном Гидры главного CPU).

Запуск: python scripts/local/cam_missing_entries.py
"""
import bisect
import csv
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from paths import STOCK_BIN  # noqa: E402

BASE = 0x10020000
SCAN_BACK = 0x400
MAX_GAP = 0x4000   # место вызова дальше от кода дерева — скорее совпадение в данных


def bl_target(pc, h1, h2):
    if (h1 & 0xf800) != 0xf000 or (h2 & 0xd000) != 0xd000:
        return None
    s = (h1 >> 10) & 1
    i1 = 1 - (((h2 >> 13) & 1) ^ s)
    i2 = 1 - (((h2 >> 11) & 1) ^ s)
    off = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3ff) << 12) | ((h2 & 0x7ff) << 1)
    return pc + 4 + (off - (1 << 25) if s else off)


def main() -> int:
    b = Path(STOCK_BIN).read_bytes()
    rows = list(csv.DictReader(open(ROOT / "firmware" / "INDEX.csv", encoding="utf-8")))
    targets = {int(r["addr"], 16) for r in rows if r["name"].startswith(("Arm926CamReq_", "Arm926Cam_"))}
    # функции из прошлого прогона по этому же файлу (cam_missing_*, после имён — по note)
    # считаются неизвестными: их вход пересчитывается (в 3c он был смещён на push)
    syms = json.loads((ROOT / "symbols" / "symbols.json").read_text(encoding="utf-8"))["symbols"]
    redo = {r["addr"] for r in rows if r["name"].startswith("cam_missing_")
            or "вход Гидры смещён" in syms.get("0x" + r["addr"], {}).get("note", "")}
    fn = sorted((int(r["addr"], 16), int(r["size"] or 0)) for r in rows if r["addr"] not in redo)
    starts = [a for a, _ in fn]
    known = set(starts)
    out = {}
    for o in range(0, min(len(b), 0x01400000) - 4, 2):
        h1, h2 = struct.unpack_from("<HH", b, o)
        t = bl_target(BASE + o, h1, h2) if (h1 & 0xf800) == 0xf000 else None
        if t not in targets:
            continue
        site = BASE + o
        i = bisect.bisect_right(starts, site) - 1
        if i >= 0 and fn[i][0] <= site < fn[i][0] + max(fn[i][1], 2):
            continue   # внутри функции дерева
        floor = fn[i][0] + fn[i][1] if i >= 0 else site - SCAN_BACK
        if site - floor > MAX_GAP:
            print(f"пропуск {site:08x}: до ближайшей функции {site - floor:#x} байт (данные?)")
            continue
        a = site - 2
        while a >= max(floor, site - SCAN_BACK):
            h = struct.unpack_from("<H", b, a - BASE)[0]
            h2 = struct.unpack_from("<H", b, a - BASE + 2)[0]
            if (h & 0xff00) == 0xb500 or (h == 0xe92d and h2 & 0x4000):
                break
            a -= 2
        else:
            # хвост функции, которую Гидра оборвала (ложный noreturn?) — входом не лечится
            print(f"нет пролога: место {site:08x} (после {fn[i][0]:08x}+{fn[i][1]:#x})")
            continue
        # до push бывает подготовка аргументов: `mov r2, r1` (0x46xx) и `movw r1, #код`
        # (запросы boot 0x102fa…) — вход раньше push (прогон 3c брал push: вход смещён)
        while a - 2 >= floor:
            h1, h2 = struct.unpack_from("<HH", b, a - 4 - BASE)
            if a - 4 >= floor and (h1 & 0xfbf0) == 0xf240 and (h2 & 0x8000) == 0:   # movw rd, #imm16
                a -= 4
            elif (struct.unpack_from("<H", b, a - 2 - BASE)[0] & 0xff00) == 0x4600:  # mov rd, rm
                a -= 2
            else:
                break
        if a not in known:
            out.setdefault(a, []).append(site)
    lines = [f"{a:08x}\t{'push' }\t{len(s)}\tcam-missing  # вызовы: {' '.join(f'{x:08x}' for x in s)}"
             for a, s in sorted(out.items())]
    p = ROOT / "symbols" / "main-extra-entries.txt"
    p.write_text("# Thumb-входы главного CPU, пропущенные Гидрой (cam_missing_entries.py)\n"
                 "# формат entries.tsv: addr\tprologue\tcallers\tmodule\n" + "\n".join(lines) + "\n",
                 encoding="utf-8")
    print(f"входов: {len(out)} (мест вызова {sum(len(s) for s in out.values())}) -> {p.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
