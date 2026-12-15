# Анализ: сколько ядер стартует прошивка Z50.
# 1) Ищем все вхождения литералов 0x04008FFC (почтовый ящик вторичных ядер)
#    и 0xBABEBABE (магнитуда запуска) в образе.
# 2) Дизассемблируем окружение каждого вхождения и классифицируем писателей.
# 3) Ищем в T-Kernel код перебора ядер (сравнения с 1/2/3 рядом с ящиком).
# Запуск: python -I find_secondary_core_start.py --image <файл образа>
import argparse
import struct

import capstone

parser = argparse.ArgumentParser(
    description="Поиск литералов почтового ящика вторичных ядер и магии запуска в образе EG Z50")
parser.add_argument("--image", required=True,
                    help="файл образа z50-eg-stock.bin (в рабочей среде: "
                         "emulator/firmware/extracted/z50-eg-stock.bin)")
args = parser.parse_args()

IMAGE = args.image
BASE = 0x10020000
MAILBOX = 0x04008FFC
MAGIC = 0xBABEBABE

data = open(IMAGE, "rb").read()
print(f"image size = {len(data)} (0x{len(data):x}), base = 0x{BASE:x}")

# --- 1) литералы адреса ящика и магического слова ---
def find_le32(value):
    pat = struct.pack("<I", value)
    out = []
    pos = 0
    while True:
        i = data.find(pat, pos)
        if i < 0:
            break
        out.append(BASE + i)
        pos = i + 1
    return out

mb_sites = find_le32(MAILBOX)
magic_sites = find_le32(MAGIC)
print(f"\nliteral 0x{MAILBOX:08X} (mailbox addr): {len(mb_sites)} hits")
for a in mb_sites:
    print(f"  0x{a:08x}")
print(f"literal 0x{MAGIC:08X} (startup magic): {len(magic_sites)} hits")
for a in magic_sites:
    print(f"  0x{a:08x}")

# --- 2) дизассемблируем код вокруг каждого литерала ящика ---
md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM)
md.detail = False

def disasm_around(va, before=0x20, after=0x40):
    off = va - BASE
    start = max(0, off - before)
    # выравнивание на 4 байта
    start &= ~3
    code = data[start:off + after]
    lines = []
    for ins in md.disasm(code, BASE + start):
        lines.append(f"  {ins.address:08x}  {ins.mnemonic:8s} {ins.op_str}")
    return "\n".join(lines)

print("\n=== context of each mailbox-literal site ===")
for a in mb_sites:
    print(f"\n--- literal at 0x{a:08x} ---")
    print(disasm_around(a))
