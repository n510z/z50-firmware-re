# Читает текстовую таблицу SYSCONF T-Kernel из образа Z50 по адресу 0x10552080
# и печатает строки с числом процессоров (TSysPrNum/TKerPrNum) и соседние лимиты.
# Запуск: python -I dump_sysconf.py --image <файл образа>
import argparse

parser = argparse.ArgumentParser(
    description="Печать текстовой таблицы SYSCONF T-Kernel из образа EG Z50")
parser.add_argument("--image", required=True,
                    help="файл образа z50-eg-stock.bin (в рабочей среде: "
                         "emulator/firmware/extracted/z50-eg-stock.bin)")
parser.add_argument("--address", type=lambda s: int(s, 0), default=0x10552080,
                    help="адрес таблицы SYSCONF (по умолчанию 0x10552080)")
parser.add_argument("--max-len", type=lambda s: int(s, 0), default=0x400,
                    help="максимум читаемых байтов (по умолчанию 0x400)")
args = parser.parse_args()

BASE = 0x10020000
SYSCONF_VA = args.address
MAX_LEN = args.max_len

data = open(args.image, "rb").read()
off = SYSCONF_VA - BASE
raw = data[off : off + MAX_LEN]

# Таблица — текст «ключ\tзначение\0» подряд; печатаем до первого мусора.
keys = []
pos = 0
while pos < len(raw):
    end = raw.find(b"\x00", pos)
    if end < 0:
        break
    entry = raw[pos:end]
    if len(entry) < 2 or not all(32 <= b < 127 or b in (9, 10, 13) for b in entry):
        break
    keys.append(entry.decode("ascii", "replace"))
    pos = end + 1

print(f"SYSCONF entries at 0x{SYSCONF_VA:x}: {len(keys)}")
for e in keys:
    print("  " + e.replace("\t", " = "))
