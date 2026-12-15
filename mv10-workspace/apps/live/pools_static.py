"""Static pool table of the S144 image: records {bytes, slot, ?, base, attr, desc} of 24 bytes; join with the live runtime table."""
import json, struct, sys, glob
B = 0x10020000
I = open(r'Z:\proshivka\emulator\output\open-gate-s144\EG1630WE.BIN', 'rb').read()
T = open(r'Z:\proshivka\emulator\firmware\extracted\z50-eg-stock.bin', 'rb').read()
start = int(sys.argv[1], 16) if len(sys.argv) > 1 else 0x1136A51C
live = {}
f = sorted(glob.glob(r'Z:\proshivka\mv10\apps\live\reports\scout-c2-*.json'))
if f:
    w = [int(x, 16) for x in json.load(open(f[-1]))['pools']]
    for i in range(len(w) // 26):
        r = w[i * 26:(i + 1) * 26]
        live[i] = (r[1], r[2], r[3], r[5])
rows = []
for k in range(0, 64):
    a = start + 24 * k
    size, slot, z, base, attr, desc = struct.unpack_from('<6I', I, a - B)
    if attr & 0xFFFFF000 or not (attr & 0x700):
        print(f'stop at {a:#x}: {[hex(x) for x in (size, slot, z, base, attr, desc)]}')
        break
    st = struct.unpack_from('<6I', T, a - B) != (size, slot, z, base, attr, desc)
    n = size // slot if slot else 0
    lv = live.get(k)
    match = '' if lv is None else ('live=' if lv[0] == base and lv[1] == size and lv[2] == slot else f'LIVE {lv[0]:#x}/{lv[1]:#x}/{lv[2]:#x}')
    rows.append(dict(id=k, addr=hex(a), base=base, size=size, slot=slot, n=n, attr=attr, desc=desc, z=z, differs=st))
    print(f'{k:#04x} @{a:#x} base {base:#010x} size {size:#010x} slot {slot:#010x} n {n:3d} attr {attr:#05x} desc {desc:#x} z {z:#x} '
          f'end {base + size:#010x} {"S144!=stock " if st else ""}{match}')
json.dump(rows, open(sys.argv[2], 'w'), indent=1) if len(sys.argv) > 2 else None
