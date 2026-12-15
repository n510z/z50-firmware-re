"""gapscan.py <eg.bin> <INDEX.csv> <out.tsv> — Thumb function starts inside gaps between tree
functions (main code 0x10020000..0x10560000). A start is an instruction right after a terminator
(bx lr / pop {..pc} / b / b.w / ldr pc / literal pool) that is either a push{..lr}/push.w{..lr}
prologue, or referenced by a pointer (addr|1) or a Thumb BL. Kept only if referenced
(pointer or BL) — a bare push after a terminator inside a gap is reported separately."""
import bisect
import csv
import os
import struct
import sys
from collections import Counter

sys.path += [os.environ["Z50_PYTHON_LIBS"]] if os.environ.get("Z50_PYTHON_LIBS") else []  # каталог с capstone, если модуль не установлен
import capstone

BASE, LO, HI = 0x10020000, 0x10020000, 0x10560000
data = open(sys.argv[1], "rb").read()
rows = []
with open(sys.argv[2], encoding="utf-8") as f:
    for r in csv.DictReader(f):
        a = int(r["addr"], 16)
        rows.append((a, max(int(r["size"] or 0), 2)))
rows.sort()

# pointer references (any aligned word == addr|1) over the whole image, and Thumb BL targets
words = struct.unpack_from(f"<{len(data) // 4}I", data[: len(data) // 4 * 4])
ptr = Counter(w & ~1 for w in words if (w & 1) and LO <= w < HI)
hw = struct.unpack_from(f"<{(HI - BASE) // 2}H", data[: HI - BASE])
bl = Counter()
for i in range(len(hw) - 1):
    h1, h2 = hw[i], hw[i + 1]
    if (h1 & 0xF800) != 0xF000 or (h2 & 0xD000) != 0xD000:
        continue
    s = (h1 >> 10) & 1
    i1 = 1 - (((h2 >> 13) & 1) ^ s)
    i2 = 1 - (((h2 >> 11) & 1) ^ s)
    off = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    if s:
        off -= 1 << 25
    bl[(BASE + i * 2 + 4 + off) & 0xFFFFFFFF] += 1

md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
TERM = ("bx", "b", "b.w", "pop", "pop.w", "ldr", "ldr.w")


def is_term(ins):
    m, o = ins.mnemonic, ins.op_str
    if m in ("bx",) and "lr" in o:
        return True
    if m in ("b", "b.w"):
        return True
    if m in ("pop", "pop.w") and "pc" in o:
        return True
    if m in ("ldr", "ldr.w") and o.startswith("pc,"):
        return True
    return False


out = []
for (a, s), (b, _) in zip(rows, rows[1:]):
    g0, g1 = a + s, b
    if g1 - g0 < 4 or not (LO <= g0 < HI) or g1 - g0 > 0x4000:
        continue
    pos = g0
    prev_term = True     # start of gap = after previous function end
    while pos < g1:
        ins = next(md.disasm(data[pos - BASE: pos - BASE + 4], pos), None)
        if ins is None:
            pos += 2
            prev_term = True
            continue
        if prev_term and pos & 1 == 0:
            prologue = ins.mnemonic in ("push", "push.w") and "lr" in ins.op_str
            refs = ptr.get(pos, 0) + bl.get(pos, 0)
            if prologue or refs:
                out.append((pos, ins.mnemonic, ptr.get(pos, 0), bl.get(pos, 0), "prologue" if prologue else "ref"))
        prev_term = is_term(ins)
        pos += ins.size
with open(sys.argv[3], "w", encoding="utf-8") as fo:
    for p, m, pr, b_, k in out:
        fo.write(f"{p:08x}\t{m}\t{pr}\t{b_}\t{k}\n")
c = Counter((k, (pr + b_) > 0) for *_, pr, b_, k in [(o[0], o[1], o[2], o[3], o[4]) for o in out])
print("candidates", len(out), dict(c))
print("prologue+referenced", sum(1 for o in out if o[4] == "prologue" and o[2] + o[3] > 0))
