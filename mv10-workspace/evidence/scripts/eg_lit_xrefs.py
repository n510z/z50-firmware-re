"""Literal-pool refs to an address (or range) in Z50 EG, with enclosing Thumb function (push ..lr).
Usage: python -I eg_lit_xrefs.py <eg.bin> <addr> [<addr>...]
"""
import struct, sys
d = open(sys.argv[1], 'rb').read(); B = 0x10020000; N = len(d)
def h(o): return struct.unpack_from('<H', d, o)[0]
def fstart(a):
    o = a - B
    for k in range(o & ~1, max(0, o - 0x3000), -2):
        x = h(k)
        if (x & 0xFF00) == 0xB500: return B + k
        if x == 0xE92D and (h(k + 2) & 0x4000): return B + k
    return 0
for x in sys.argv[2:]:
    t = int(x, 16); p = struct.pack('<I', t)
    refs = []; o = d.find(p)
    while o >= 0 and len(refs) < 60:
        if o % 4 == 0: refs.append(B + o)
        o = d.find(p, o + 1)
    fs = sorted(set(fstart(r) for r in refs))
    print(f'0x{t:08x}: {len(refs)} literal refs; functions: {", ".join(hex(f) for f in fs[:30])}')
