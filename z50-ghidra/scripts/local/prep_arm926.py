#!/usr/bin/env python3
"""prep_arm926.py — входные данные для отдельной программы Гидры «прошивка ARM926».

Блоб 0x119ec030..0x11c32ef0 образа EG (длина — слово по 0x11c32ef0, 0x246ec0)
главный CPU копирует в 0xc1000000 (задача 0x102f9874) и запускает ARM926EJ-S
(docs/ARM926-RU.md, опыт E-04). Здесь:
  arm926.bin  — байты блоба;
  arm.txt     — ARM-входы (векторы + E92D-прологи из build/arm_entries.txt);
  thumb.txt   — Thumb-входы атласа (entries.tsv) в диапазоне блоба;
  varargs.tsv — variadic-функции (build/varargs.tsv) в диапазоне блоба;
всё пересчитано в адреса ARM926: link = addr - 0x119ec030 + 0xc1000000.

Запуск: python scripts/local/prep_arm926.py <stock.bin> <entries.tsv> <workdir>
Затем Гидра: язык ARM:LE:32:v7 (на v5t виснет на Thumb-2 грузе), база 0xc1000000, preScript Z50Arm926Seed.java
<workdir> thumb.txt arm.txt, Z50ParamIdOn.java; postScript Z50VarArgs.java
varargs.tsv, Z50FullExport.java <workdir>/export 8 (см. docs/ARM926-RU.md).
"""
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = 0x10020000
IMAGE = 0x119ec030
SIZE_WORD = 0x11c32ef0
LINK = 0xc1000000


def main() -> int:
    stock, entries, work = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    d = stock.read_bytes()
    n = struct.unpack_from("<I", d, SIZE_WORD - BASE)[0]
    work.mkdir(parents=True, exist_ok=True)
    (work / "arm926.bin").write_bytes(d[IMAGE - BASE:IMAGE - BASE + n])

    def inside(a):
        return IMAGE <= a < IMAGE + n

    def link(a):
        return a - IMAGE + LINK

    thumb = [int(l.split("\t")[0], 16) for l in entries.read_text(encoding="utf-8").splitlines()
             if l.strip() and not l.startswith("#")]
    arm_src = ROOT / "build" / "arm_entries.txt"
    arm = [int(x, 16) for x in arm_src.read_text(encoding="utf-8").split()] if arm_src.exists() else []
    arm_l = {link(a) for a in arm if inside(a)}
    vectors = struct.unpack_from("<8I", d, IMAGE - BASE + 0x20)      # литералы ldr pc,[pc,#..]
    arm_l |= {v for v in vectors if LINK <= v < LINK + n and not v & 1}
    th_l = {link(a) for a in thumb if inside(a)}
    # входы, на которые ведут только таблицы IPCU (scripts/local/ipcu_map.py), уже в линк-адресах
    ex = ROOT / "symbols" / "arm926-extra-entries.txt"
    if ex.exists():
        th_l |= {int(x, 16) for x in ex.read_text(encoding="utf-8").splitlines()
                 if x.strip() and not x.startswith("#")}
    th_l = sorted(th_l - arm_l)
    (work / "arm.txt").write_text("".join(f"{a:08x}\n" for a in sorted(arm_l)))
    (work / "thumb.txt").write_text("".join(f"{a:08x}\n" for a in th_l))
    va = []
    va_src = ROOT / "build" / "varargs.tsv"
    if va_src.exists():
        for line in va_src.read_text(encoding="utf-8").splitlines():
            a, named, why = line.split("\t")
            if inside(int(a, 16)):
                va.append(f"{link(int(a, 16)):08x}\t{named}\t{why}\n")
    (work / "varargs.tsv").write_text("".join(va))
    print(f"blob 0x{n:x} -> 0x{LINK:x}..0x{LINK + n:x}: ARM {len(arm_l)}, Thumb {len(th_l)}, "
          f"varargs {len(va)}, reset 0x{vectors[0]:x}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
