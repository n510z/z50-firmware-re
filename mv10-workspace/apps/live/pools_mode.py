"""Pool layout of one camera mode, exactly as 0x1012177A builds the base array: common pointer table 0x11369B48, then the
mode table (0: 0x11369CBC, 1: 0x11369E30, 2: 0x11369FA4, 3: 0x1136A118) overrides; record = {desc, bytes, slot, count,
base (+0x10), attr}. Prints pools sorted by base and the free gaps inside a region."""
import json, struct, sys
B = 0x10020000
I = open(r'Z:\proshivka\emulator\output\open-gate-s144\EG1630WE.BIN', 'rb').read()
w = lambda a: struct.unpack_from('<I', I, a - B)[0]
MODE_TABLES = {0: 0x11369CBC, 1: 0x11369E30, 2: 0x11369FA4, 3: 0x1136A118}
mode = int(sys.argv[1]) if len(sys.argv) > 1 else 3
lo, hi = (int(x, 16) for x in sys.argv[2:4]) if len(sys.argv) > 3 else (0x8AF00000, 0xBAE37C00)
pools = {}
for table, tag in ((0x11369B48, 'common'), (MODE_TABLES[mode], f'mode{mode}')):
    for i in range(0x51):
        p = w(table + 4 * i)
        if p:
            desc, size, slot, count, base, attr = struct.unpack_from('<6I', I, p - B)
            pools[i] = dict(id=i, rec=p, desc=desc, size=size, slot=slot, count=count, base=base, attr=attr, src=tag)
rows = sorted(pools.values(), key=lambda r: r['base'])
for r in rows:
    print(f"id {r['id']:#04x} rec {r['rec']:#x} base {r['base']:#010x} size {r['size']:#010x} slot {r['slot']:#010x} "
          f"end {r['base'] + r['size']:#010x} attr {r['attr']:#x} {r['src']}")
cover = sorted((max(lo, r['base']), min(hi, r['base'] + r['size'])) for r in rows if r['base'] < hi and r['base'] + r['size'] > lo)
gaps, cur = [], lo
for a, b in cover:
    if a > cur:
        gaps.append((cur, a))
    cur = max(cur, b)
if cur < hi:
    gaps.append((cur, hi))
print(f'free gaps in {lo:#x}..{hi:#x} for mode {mode}:', [(hex(a), hex(b), f'{(b - a) / 1048576:.1f} MiB') for a, b in gaps])
json.dump(dict(mode=mode, pools=rows, gaps=gaps), open(sys.argv[4] if len(sys.argv) > 4 else 'mode-pools.json', 'w'), indent=1)
