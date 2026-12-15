# Сравнение номеров GIC SPI в DTS MB86S70/73 (LKML) с таблицей прерываний Z50.
# В DTS: interrupts = <0 N flags> -> SPI номер N (GIC ID = 32 + N).
# Z50: имена прерываний в таблице (например, evidence/irq-name-table-z50-z6-z30.txt).
# Запуск: python -I compare_irq_mb86s7x.py --dts-html <файл> --irq-table <файл>
import argparse
import re
import html as htmlmod

parser = argparse.ArgumentParser(
    description="Сравнение SPI-номеров из DTS MB86S70/73 с таблицей прерываний Z50")
parser.add_argument("--dts-html", required=True,
                    help="HTML с DTS MB86S70/73 из LKML (в рабочей среде: "
                         "mv10/socionext-docs/downloads/mb86s70-dts-lkml-2014.html)")
parser.add_argument("--irq-table", required=True,
                    help="таблица имён прерываний Z50 (в рабочей среде: "
                         "mv10/evidence/irq-name-table-z50-z6-z30.txt; в репозитории: "
                         "evidence/irq-name-table-z50-z6-z30.txt)")
args = parser.parse_args()

raw = open(args.dts_html, encoding="utf-8", errors="replace").read()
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

print("\n--- Z50 (из таблицы прерываний, диапазоны) ---")
z50 = open(args.irq_table, encoding="utf-8", errors="replace").read()
print(z50[:1500])
