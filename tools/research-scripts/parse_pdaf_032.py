# -*- coding: utf-8 -*-
"""Оффлайн-разбор NVRAM-элементов 0x32 (источник позиций PDAF) и 0x23 (параметры)
для вопроса №1 дока 28 / досье 29 §7-A. Только чтение локальных файлов.
Элемент 0x32: буфер 0xC9975CFC, размер 0x57F00, три сегмента +0x80/+0x13F80/+0x4FC80.
Элемент 0x23: буфер 0xC9960200, размер 0x300.
Файлы-контейнеры: nvram-item-2a-c996effc.bin (база 0xC996EFFC), nvram-item-11-c994f000.bin (база 0xC994F000).
"""
import struct, sys
from collections import Counter

NV = r"Z:/proshivka/mv10/evidence/camera/SAPP-RESUME-R13-2026-11-18/emu-inputs/nvram/"
W = 5600  # ширина растра в координатах генератора Z50 (movw #0x15E0 в 0x1025B70A)

def load(name, base, addr, size):
    with open(NV + name, "rb") as f:
        f.seek(addr - base)
        return f.read(size)

def scan_words(seg, label):
    n = len(seg) // 4
    words = struct.unpack_from("<%dI" % n, seg)
    plaus = [p for p in words if 0 < p < W * 4200]  # растр до ~4200 строк
    ys = [p // W for p in plaus]
    print("%s: байт=%d слов=%d правдоподобных p=%d (из них y<=3800: %d)"
          % (label, len(seg), n, len(plaus), sum(1 for y in ys if y <= 3800)))
    if plaus:
        good = [y for y in ys if y <= 3800]
        if good:
            print("   y: min=%d max=%d уникальных=%d" % (min(good), max(good), len(set(good))))
            m12 = Counter(y % 12 for y in good)
            print("   y mod 12:", dict(sorted(m12.items(), key=lambda kv: -kv[1])[:6]))
            top = Counter(good)
            hi = sorted(top.items())[-8:]
            print("   верхние y (count):", hi)
    print("   первые 24 слова:", ["%08x" % w for w in words[:24]])
    # 16-битный вариант
    h = struct.unpack_from("<%dH" % (len(seg) // 2), seg)
    ph = [v for v in h if 0 < v < W]
    if len(ph) > len(plaus) // 2 and ph:
        print("   [16-бит] правдоподобных=%d, max=%d, первые: %s" % (len(ph), max(ph), [hex(v) for v in h[:16]]))
    return words

print("=" * 70)
print("Элемент 0x32 (источник): буфер 0xC9975CFC, 0x57F00 байт")
buf = load("nvram-item-2a-c996effc.bin", 0xC996EFFC, 0xC9975CFC, 0x57F00)
print("голова элемента (0x80 байт):")
print("  слова:", ["%08x" % w for w in struct.unpack_from("<32I", buf)])
for off, name in ((0x80, "сегмент A (+0x80)"), (0x13F80, "сегмент B (+0x13F80)"), (0x4FC80, "сегмент C (+0x4FC80)")):
    seg = buf[off:off + 0x3E00]  # до следующего маркера; размер между сегментами ~0x3F000
    scan_words(seg, name)

print("=" * 70)
print("Элемент 0x23 (параметры): буфер 0xC9960200, 0x300 байт")
p = load("nvram-item-11-c994f000.bin", 0xC994F000, 0xC9960200, 0x300)
pw = struct.unpack("<%dI" % (0x300 // 4), p)
for i in range(0, len(pw), 8):
    row = pw[i:i + 8]
    print("  +0x%03x:" % (i * 4), " ".join("%08x" % w for w in row))
ph = struct.unpack("<%dH" % (0x300 // 2), p)
print("  как u16, первые 64:", [hex(v) for v in ph[:64]])
print("  интерес (88/80/104/5568/5600/3712/3780/3465/154/1587):",
      {hex(k): ph.count(k) for k in (88, 80, 104, 5568, 5600, 3712, 3780, 3465, 154, 1587) if ph.count(k)})
