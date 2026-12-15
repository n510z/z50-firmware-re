# Поиск BL/BLX-вызовов заданных адресов в ARM-образе (без дизассемблирования всего файла).
# Запуск: python -I find_bl_xrefs.py --image <файл образа> <target1> [target2 ...]
import argparse
import struct

parser = argparse.ArgumentParser(
    description="Поиск прямых вызовов BL/BLX заданных адресов в образе EG Z50 (база 0x10020000)")
parser.add_argument("--image", required=True,
                    help="файл образа z50-eg-stock.bin (в рабочей среде: "
                         "emulator/firmware/extracted/z50-eg-stock.bin)")
parser.add_argument("targets", nargs="+", help="адреса целей (hex или dec), например 0x10127e50")
args = parser.parse_args()

IMAGE = args.image
BASE = 0x10020000

targets = [int(t, 0) for t in args.targets]
data = open(IMAGE, "rb").read()
n = len(data)

# ARM BL: 0xEB...... ; BLX imm: 0xFA....../0xFB...... (H=0/1) — unconditional
# Проверяем каждое выровненное слово как потенциальный BL.
found = {t: [] for t in targets}
for off in range(0, n - 4, 4):
    w = struct.unpack_from("<I", data, off)[0]
    if (w >> 24) == 0xEB:  # BL
        imm = w & 0x00FFFFFF
        if imm & 0x800000:
            imm -= 0x1000000
        pc = BASE + off
        tgt = pc + 8 + imm * 4
        if tgt in found:
            found[tgt].append(("BL", pc))
    elif (w >> 24) in (0xFA, 0xFB):  # BLX imm (ARM->Thumb)
        imm = w & 0x00FFFFFF
        h = w & 0x01000000
        if imm & 0x800000:
            imm -= 0x1000000
        pc = BASE + off
        tgt = pc + 8 + imm * 4 + (4 if h else 0)
        if tgt in found:
            found[tgt].append(("BLX", pc))

for t in targets:
    refs = found[t]
    print(f"\ntarget 0x{t:08x}: {len(refs)} call sites")
    for kind, pc in refs[:40]:
        print(f"  {kind} from 0x{pc:08x}")
