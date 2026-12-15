# Читает текстовую таблицу SYSCONF T-Kernel из образа Z50 по адресу 0x10552080
# и печатает строки с числом процессоров (TSysPrNum/TKerPrNum) и соседние лимиты.
# Запуск: python -I dump_sysconf.py
IMAGE = r"Z:\proshivka\emulator\firmware\extracted\z50-eg-stock.bin"
BASE = 0x10020000
SYSCONF_VA = 0x10552080
MAX_LEN = 0x400

data = open(IMAGE, "rb").read()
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
