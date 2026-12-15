"""Dump the {name_ptr, func_ptr} table of OpenVG/EGL entry points from Z50 C2.60 EG.
Usage: python -I dump_vg_egl_table.py <z50-eg-stock.bin> <out.txt>
"""
import struct, sys
d = open(sys.argv[1], 'rb').read(); B = 0x10020000
DATA_SRC, DATA_DST = 0x11D0D614, 0xC1800000
def u32(a): return struct.unpack_from('<I', d, a - B)[0]
def cstr(a):
    o = a - B
    if not (0 <= o < len(d)): return None
    e = d.find(b'\0', o, o + 80)
    s = d[o:e]
    return s.decode() if e > o and all(32 <= c < 127 for c in s) else None
def ok(p):
    n = cstr(u32(p)); f = u32(p + 4)
    return n and (n.startswith('vg') or n.startswith('egl')) and B <= (f & ~1) < 0x11E00000
start = int(sys.argv[3], 16) if len(sys.argv) > 3 else 0x11d0e930
while ok(start - 8): start -= 8
rows = []; p = start
while ok(p):
    rows.append((p, cstr(u32(p)), u32(p + 4))); p += 8
with open(sys.argv[2], 'w', encoding='utf-8') as out:
    out.write(f'# Z50 C2.60 OpenVG/EGL name->function table, image 0x{start:08x}..0x{p:08x}\n')
    out.write(f'# runtime (.data copy) 0x{start-DATA_SRC+DATA_DST:08x}; func bit0=1 -> Thumb\n')
    for a, n, f in rows:
        out.write(f'0x{a:08x}  0x{f:08x}  {n}\n')
print(len(rows), hex(start), hex(p))
