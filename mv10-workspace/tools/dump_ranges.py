# Дизассемблировка заданных диапазонов ARM/Thumb из образа Z50.
# Запуск: python -I dump_ranges.py "start1:end1,start2:end2,..." arm|thumb
import sys

import capstone

IMAGE = r"Z:\proshivka\emulator\firmware\extracted\z50-eg-stock.bin"
BASE = 0x10020000

spec, mode_name = sys.argv[1], sys.argv[2]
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
