# A4: статический зонд L1-таблицы стока (TTBR0 = 0x10030000 = offset 0x10000 образа EG).
# Только чтение. python -I -B l1table_probe.py <z50-eg-stock.bin> [live-table.bin]
import struct, sys
img = sys.argv[1]
want = [0x000, 0x040, 0x042, 0x043, 0x07f, 0x100, 0x101, 0x11d, 0x11e,
        0x200, 0x201, 0x2a1, 0x2b0, 0x2c0, 0x800, 0x9ff, 0xa00, 0xa00 + 0x20, 0xa00 + 0x80, 0xa00 + 0x81,
        0xc00, 0xc18, 0xc29, 0xd03, 0xdfb, 0xdfc, 0xe00, 0xfff]
with open(img, 'rb') as f:
    f.seek(0x10000)
    t = f.read(0x4000)
d = struct.unpack('<4096I', t)
def kind(v):
    t_ = v & 3
    if t_ == 0: return 'FAULT'
    if t_ == 1: return 'PAGE TABLE'
    if t_ == 2: return 'SECTION' + (' (SUPER)' if v & (1 << 18) else '')
    return 'FINE'
def attrs(v):
    if (v & 3) != 2: return ''
    ap = (v >> 10) & 3; apx = (v >> 15) & 1
    apf = {(0, 0): 'no access', (1, 0): 'S RW', (2, 0): 'S RW/U RO', (3, 0): 'S RW/U RW', (1, 1): 'S RO', (3, 1): 'S RO/U RO'}.get((ap, apx), '?')
    tex = (v >> 12) & 7; c = (v >> 14) & 1; b = v & 4; s = (v >> 16) & 1; xn = (v >> 17) & 1
    dom = (v >> 5) & 15
    return f' pa={v & 0xfff00000:#010x} dom={dom} TEX={tex} C={c} B={b} S={s} AP={apf} XN={xn} ng={((v >> 17) >> 0) & 0}'
print('section  desc        kind             attrs')
for s in want:
    v = d[s]
    print(f'{s << 20:#010x} {v:#010x}  {kind(v):16s} {attrs(v)}')
# summary: mapped section ranges
ranges = []; start = None
for s in range(4096):
    m = (d[s] & 3) == 2
    if m and start is None: start = s
    if not m and start is not None: ranges.append((start, s)); start = None
if start is not None: ranges.append((start, 4096))
print('mapped section ranges:', ' '.join(f'{a << 20:#x}-{(b << 20) - 1:#x}' for a, b in ranges))
# identity check: PA == VA for mapped sections
nonid = [s for s in range(4096) if (d[s] & 3) == 2 and (d[s] & 0xfff00000) != (s << 20)]
print('non-identity sections:', len(nonid), [f'{s << 20:#x}->{d[s] & 0xfff00000:#x}' for s in nonid[:40]])
# distinct attribute tuples
from collections import Counter
cnt = Counter()
for s in range(4096):
    v = d[s]
    if (v & 3) == 2:
        cnt[((v >> 12) & 7, (v >> 14) & 1, v & 4, (v >> 16) & 1, (v >> 10) & 3, (v >> 15) & 1, (v >> 17) & 1, (v >> 5) & 15)] += 1
print('attribute tuples (TEX,C,B,S,AP,APX,XN,DOM) -> count:')
for k, n in cnt.most_common():
    print('  ', k, n)
