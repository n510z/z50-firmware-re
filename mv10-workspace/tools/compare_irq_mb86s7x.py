# Сравнение номеров GIC SPI в DTS MB86S70/73 (LKML) с таблицей прерываний Z50.
# В DTS: interrupts = <0 N flags> -> SPI номер N (GIC ID = 32 + N).
# Z50: имена прерываний в evidence/irq-name-table-z50-z6-z30.txt с номерами.
# Запуск: python -I compare_irq_mb86s7x.py
import re
import html as htmlmod

DTS_HTML = r"Z:\proshivka\mv10\socionext-docs\downloads\mb86s70-dts-lkml-2014.html"
IRQ_TABLE = r"Z:\proshivka\mv10\evidence\irq-name-table-z50-z6-z30.txt"

raw = open(DTS_HTML, encoding="utf-8", errors="replace").read()
text = htmlmod.unescape(re.sub(r"<[^>]+>", "", raw))
flat = " ".join(text.split())

# все вхождения interrupts = <0 N ...> с ближайшим узлом слева
nodes = []
for m in re.finditer(r"interrupts\s*=\s*<0\s+(0x[0-9a-f]+|\d+)", flat):
    num = int(m.group(1), 0)
    left = flat[max(0, m.start() - 220):m.start()]
    node = re.findall(r"(\w[\w-]*@\w+|\w[\w-]*)\s*\{", left)
    label = node[-1] if node else "?"
    nodes.append((num, label))

print(f"MB86S7X: {len(nodes)} SPI-прерываний из DTS (номер GIC = 32+N)")
for num, label in sorted(nodes):
    print(f"  GIC {32 + num:3d} (SPI {num:3d})  <- {label}")

print("\n--- Z50 (из evidence/irq-name-table-z50-z6-z30.txt, диапазоны) ---")
z50 = open(IRQ_TABLE, encoding="utf-8", errors="replace").read()
print(z50[:1500])
