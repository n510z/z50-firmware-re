"""Scan Z50 EG Thumb-2 code for MOVW/MOVT pairs building 32-bit constants with a given high half.
Usage: python -I eg_movt_scan.py <eg.bin> <hi16_hex> [...]
"""
import struct, sys, collections
d = open(sys.argv[1], 'rb').read(); B = 0x10020000
his = {int(x, 16) for x in sys.argv[2:]}
def h(o): return struct.unpack_from('<H', d, o)[0]
def imm16(a, b): return ((a & 0xF) << 12) | (((a >> 10) & 1) << 11) | (((b >> 12) & 7) << 8) | (b & 0xFF)
END = 0x10560000 - B
out = collections.defaultdict(list)
for o in range(0, END - 4, 2):
    a, b = h(o), h(o + 2)
    if (a & 0xFBF0) == 0xF2C0 and not (b & 0x8000):        # MOVT
        hi = imm16(a, b)
        if hi in his:
            rd = (b >> 8) & 0xF; lo = None
            for k in range(o - 2, max(0, o - 40), -2):         # MOVW same rd before
                x, y = h(k), h(k + 2)
                if (x & 0xFBF0) == 0xF240 and not (y & 0x8000) and ((y >> 8) & 0xF) == rd:
                    lo = imm16(x, y); break
            out[hi].append((B + o, lo))
for hi, lst in sorted(out.items()):
    c = collections.Counter(lo for _, lo in lst)
    print(f'0x{hi:04x}: {len(lst)} movt;', ', '.join(f'{"?" if lo is None else hex(lo)}x{n}' for lo, n in sorted(c.items(), key=lambda t: (t[0] is None, t[0] or 0))))
