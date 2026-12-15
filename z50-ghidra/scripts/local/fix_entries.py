#!/usr/bin/env python3
"""fix_entries.py — чистка сид-входов атласа перед анализом Гидры (B1, 2026-11-09).

Атлас (eg_atlas.py) ищет только Thumb-входы. Аудит прогона 2026-11-09 показал два
дефекта, дающих ~1 000 функций с `halt_baddata` и ~7 000 мест вызова «в мусор»:

1. ARM-функции, размеченные как Thumb [S]: 4-выровненный вход, первое слово —
   ARM `push {...,lr}` (E92Dxxxx, бит LR), следующие 4 слова — ARM-условия
   (cond ≤ 0xE, ≥3 из них AL). Это ядро T-Kernel (0x1003xxxx, cpu_support в ARM)
   и библиотека 0x11ab–0x11bf. Такие входы уходят в arm_entries.txt и
   дизассемблируются в ARM-режиме (Z50FullSeed, 3-й аргумент).
2. Вход на 2 байта раньше функции [S]: по адресу — терминатор предыдущей
   (`bx lr` 4770 / `b.n` E0xx–E7xx / `pop {..,pc}` BDxx), по +2 — пролог push
   (B5xx / E92D). Если на сам адрес нет ни одного BL/BLX — вход сдвигается на +2
   (если на него есть вызовы — это настоящая пустая заглушка, не трогаем).

Запуск: python fix_entries.py <stock.bin> <entries.tsv> <out_entries.tsv> <out_arm.txt>
"""
import struct
import sys
from collections import Counter

BASE = 0x10020000
# прошивка второго процессора ARM926 внутри EG (E-04): главный CPU её только
# копирует в 0xc1000000; разбирается отдельно (scripts/local/prep_arm926.py)
ARM926_IMAGE = (0x119ec030, 0x11c32ef0)


def bl_targets(d: bytes) -> Counter:
    """все цели Thumb BL/BLX образа (по сырым байтам)"""
    c = Counter()
    for o in range(0, len(d) - 4, 2):
        h1, h2 = struct.unpack_from("<2H", d, o)
        if (h1 & 0xF800) != 0xF000 or (h2 & 0xC000) != 0xC000:
            continue
        s = (h1 >> 10) & 1
        i1 = 1 - (((h2 >> 13) & 1) ^ s)
        i2 = 1 - (((h2 >> 11) & 1) ^ s)
        off = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
        if s:
            off -= 1 << 25
        t = BASE + o + 4 + off
        if (h2 & 0x1000) == 0:
            t &= ~3                     # BLX -> ARM
        c[t] += 1
    return c


def is_arm(d: bytes, a: int) -> bool:
    if a & 3:
        return False
    o = a - BASE
    w = struct.unpack_from("<I", d, o)[0]
    if (w & 0xFFFF0000) != 0xE92D0000 or not (w & 0x4000):
        return False
    conds = [x >> 28 for x in struct.unpack_from("<4I", d, o + 4)]
    return all(c <= 0xE for c in conds) and sum(c == 0xE for c in conds) >= 3


def svc_wrappers(d: bytes) -> list:
    """ARM-обёртки системных вызовов ядра [S, 2026-11-10]: `stmdb sp!,{r4}|{lr}|{r0-r3}`
    (+ add r4,sp,#4 / mov r0,sp) -> ldr|mov ip -> svc #4/6/9. Пролог без LR (`{r4}`,
    `{r0-r3}`) is_arm() не ловит, а вызовы идут из Thumb через переходник `bx pc` —
    Гидра такие обёртки не создавала (tk_set_flg 0x10036338, td_hok_int 0x10035b5c…)."""
    out = []
    for o in range(0x10035a00 - BASE, 0x10053400 - BASE, 4):
        w = struct.unpack_from("<I", d, o)[0]
        if (w & 0xFFFFFF00) != 0xEF000000 or (w & 0xFF) not in (4, 6, 9):
            continue
        start = None
        for back in range(1, 6):
            i = struct.unpack_from("<I", d, o - 4 * back)[0]
            if (i & 0xFFFF0000) == 0xE92D0000:
                start = o - 4 * back
            elif i not in (0xE28D4004, 0xE1A0000D) and (i & 0xFFFFF000) not in (0xE59FC000, 0xE3A0C000):
                break
        if start is not None:
            out.append(BASE + start)
    return out


def is_term(h: int) -> bool:
    return h == 0x4770 or 0xE000 <= h <= 0xE7FF or (h & 0xFF00) == 0xBD00


def is_push(d: bytes, o: int) -> bool:
    h = struct.unpack_from("<H", d, o)[0]
    return (h & 0xFF00) == 0xB500 or h == 0xE92D


def main() -> int:
    stock, src, out_tsv, out_arm = sys.argv[1:5]
    d = open(stock, "rb").read()
    lines = open(src, encoding="utf-8").read().splitlines()
    rows = [l for l in lines if l.strip() and not l.startswith("#")]
    addrs = {int(l.split("\t")[0], 16) for l in rows}
    bl = bl_targets(d)
    arm, out, shifted, dropped, arm926 = [], [], 0, 0, 0
    for line in rows:
        f = line.split("\t")
        a = int(f[0], 16)
        o = a - BASE
        if ARM926_IMAGE[0] <= a < ARM926_IMAGE[1]:
            arm926 += 1                 # код ARM926 (база 0xc1000000) — отдельная программа
            continue
        if not (0 <= o < len(d) - 20):
            out.append(line)
            continue
        if is_arm(d, a):
            arm.append(a)
            continue
        h = struct.unpack_from("<H", d, o)[0]
        if is_term(h) and is_push(d, o + 2) and bl[a] == 0:
            if a + 2 in addrs:
                dropped += 1            # настоящий вход уже есть
                continue
            f[0] = f"{a + 2:08x}"
            shifted += 1
        out.append("\t".join(f))
    n_arm = len(arm)
    arm = sorted(set(arm) | set(svc_wrappers(d)))
    print(f"ARM-обёрток svc добавлено: {len(arm) - n_arm}")
    with open(out_tsv, "w", encoding="utf-8", newline="\n") as fo:
        fo.write(lines[0] + "\n" if lines and lines[0].startswith("#") else "")
        fo.write("\n".join(out) + "\n")
    with open(out_arm, "w", encoding="utf-8", newline="\n") as fo:
        fo.write("\n".join(f"{a:08x}" for a in arm) + "\n")
    print(f"входов {len(rows)}: ARM {len(arm)}, сдвинуто +2 {shifted}, "
          f"снято дублей {dropped}, Thumb {len(out)}, вынесено в ARM926 {arm926}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
