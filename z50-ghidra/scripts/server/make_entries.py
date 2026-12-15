# Write the Ghidra seed list (addr, prologue, callers, module) from an eg_atlas.py database.
import sqlite3
import sys

db = sqlite3.connect(sys.argv[1])
mods = {}
try:
    for f, m in db.execute('select func, file from modules'):
        mods.setdefault(f, m)
except sqlite3.OperationalError:
    pass  # atlas built without the module-label step
rows = db.execute("select addr, prologue, callers from functions "
                  "where prologue != 'none' or callers >= 2 order by addr").fetchall()
with open(sys.argv[2], 'w', encoding='utf-8', newline='\n') as o:
    o.write('# addr\tprologue\tcallers\tmodule (scripts/eg_atlas.py candidates)\n')
    for a, p, c in rows:
        o.write(f'{a:08x}\t{p}\t{c}\t{mods.get(a, "")}\n')
print(len(rows), 'entries')
