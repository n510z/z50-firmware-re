# Дизассемблировка заданных диапазонов ARM/Thumb из образа Z50.
# Запуск: python -I dump_ranges.py --image <файл образа> "start1:end1,start2:end2,..." arm|thumb
import argparse

import capstone

parser = argparse.ArgumentParser(
    description="Дизассемблировка диапазонов ARM/Thumb из образа EG Z50 (база 0x10020000)")
parser.add_argument("--image", required=True,
                    help="файл образа z50-eg-stock.bin (в рабочей среде: "
                         "emulator/firmware/extracted/z50-eg-stock.bin)")
parser.add_argument("ranges", help='диапазоны "start:end" через запятую, например 0x10020000:0x10020100')
parser.add_argument("mode", choices=["arm", "thumb"], help="режим дизассемблера")
args = parser.parse_args()

IMAGE = args.image
BASE = 0x10020000

spec, mode_name = args.ranges, args.mode
mode = capstone.CS_MODE_THUMB if mode_name == "thumb" else capstone.CS_MODE_ARM
md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM | mode)

data = open(IMAGE, "rb").read()

for chunk in spec.split(","):
    a, b = chunk.split(":")
    va_start, va_end = int(a, 0), int(b, 0)
    off = va_start - BASE
    code = data[off : off + (va_end - va_start)]
    print(f"\n===== {mode_name} 0x{va_start:08x}..0x{va_end:08x} =====")
    for ins in md.disasm(code, va_start):
        print(f"  {ins.address:08x}  {ins.mnemonic:8s} {ins.op_str}")
