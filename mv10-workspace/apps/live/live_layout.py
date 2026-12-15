"""Live trial of the S149 memory layout WITHOUT flashing (lost at power-off). The pool records are in flash, but their
readers are code in RAM: every code literal 0x1136A118 (mode-3 pool pointer table) is redirected to a RAM copy of
the table whose entries 0x1B / 0x2D point at RAM copies of the records with the S149 values; the literal
0x1136A0E8 (slot reader 0x10126500) goes to the RAM 0x1B record; the ring literal 0x100AE42E becomes RING.
Then the movie size is toggled (D0A0) so the firmware rebuilds the mode pools, and a normal take is made.
Usage: live_layout.py [seconds=6] [--no-take]"""
import struct, sys, time
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'fwpatch'))
import livecore as lc
import build_s149 as s

IMG = s.SOURCE.read_bytes()
SCRATCH, RUNTIME, T = 0xD038E000, 0xC1F1DBE4, 0xC1F20934
TAB, R1B, R2D = SCRATCH, SCRATCH + 0x150, SCRATCH + 0x170
RING_SITE, RING_STOCK = 0x100AE42C, 0x213CB929
args = [a for a in sys.argv[1:] if not a.startswith('--')]
SEC = float(args[0]) if args else 6.0
ok = lambda a: 0x80000000 <= a < 0xD1000000


def literals(value):
    p, o, out = struct.pack('<I', value), -1, []
    while (o := IMG.find(p, o + 1)) >= 0:
        if o % 4 == 0 and s.BASE + o < lc.CODE_HI:
            out.append(s.BASE + o)
    return out


def regions(c, pid):
    e = c.words(T + pid * 56, 14)
    return [[hex(x) for x in c.words(p, 6)] for p in e[1:11] if ok(p)]


def pool(c, pid):
    return c.words(RUNTIME + pid * 0x68, 4)


table = list(struct.unpack_from('<81I', IMG, s.MODE3_TABLE - s.BASE))
table[0x1B], table[0x2D] = R1B, R2D
blob = struct.pack('<81I', *table).ljust(0x150, b'\0') + struct.pack('<6I', *s.NEW_1B).ljust(0x20, b'\0') \
    + struct.pack('<6I', *s.NEW_2D)
sites = [(a, s.MODE3_TABLE, TAB) for a in literals(s.MODE3_TABLE)] + [(a, s.REC_1B, R1B) for a in literals(s.REC_1B)]
print('literal sites:', [(hex(a), hex(new)) for a, _, new in sites])

with lc.WpdCamera() as cam:
    c = lc.Cam(cam)
    c.identity()
    cur = c.words(SCRATCH, len(blob) // 4 + 1)
    # never-written RAM here reads as the power-up pattern 0x55 with a few flipped bits
    if sum(bin(x ^ 0x55555555).count('1') for x in cur) > 10 * len(cur) and bytes(c.read(SCRATCH, len(blob))) != blob:
        sys.exit(f'scratch {SCRATCH:#x} is in use: {[hex(x) for x in cur[:6]]}')
    for a, old, _ in sites:
        got = c.word(lc.alias(a))
        if got not in (old, TAB, R1B, 0xD038CD00, 0xD038CE50):       # the last two: first trial's scratch (PRM1 page)
            sys.exit(f'unexpected literal at {a:#x}: {got:#x}')
    if c.word(lc.alias(RING_SITE)) not in (RING_STOCK, (RING_STOCK & ~0xFF0000) | (s.RING << 16)):
        sys.exit('unexpected ring word')
    size0 = c.prop(0xD0A0)
    print('before: 0x1B', [hex(x) for x in pool(c, 0x1B)], '0x2D', [hex(x) for x in pool(c, 0x2D)], 'D0A0', size0)

    c.write(SCRATCH, blob)
    c.write(lc.alias(RING_SITE), struct.pack('<I', (RING_STOCK & ~0xFF0000) | (s.RING << 16)))
    for a, _, new in sites:
        c.write(lc.alias(a), struct.pack('<I', new))
    for _ in range(3):                                # push the patched code line out of the D-cache
        for k in range(1, 25):
            c.words(lc.alias(RING_SITE) + k * 0x2000, 4)
    if '--move' in sys.argv:
        sys.exit('tables moved; pools untouched')
    print('armed; toggling movie size to rebuild the pools', flush=True)
    c.set_prop(0xD1F0, 1)
    c.set_prop(0xD0A0, 7 if size0 != 7 else 1)
    time.sleep(3.0)
    print('other size: 0x1B', [hex(x) for x in pool(c, 0x1B)], '0x2D', [hex(x) for x in pool(c, 0x2D)], flush=True)
    c.set_prop(0xD0A0, size0)
    time.sleep(3.0)
    b1, d2 = pool(c, 0x1B), pool(c, 0x2D)
    print('after : 0x1B', [hex(x) for x in b1], '0x2D', [hex(x) for x in d2], 'D0A0', c.prop(0xD0A0), flush=True)
    moved = tuple(b1[1:4]) == (s.NEW_1B[4], s.NEW_1B[1], s.NEW_1B[2]) and d2[2] == s.NEW_2D[1]
    print('NEW LAYOUT ACTIVE' if moved else 'layout NOT rebuilt by the size toggle', flush=True)
    print('preview regions 0x1B:', regions(c, 0x1B), flush=True)
    if moved and '--no-take' not in sys.argv:
        code = cam.send(0x920A)[0]
        print('start', hex(code), flush=True)
        if code == 0x2001:
            try:
                time.sleep(1.0)
                print('take regions 0x2D:', regions(c, 0x2D))
                print('take regions 0x1B:', regions(c, 0x1B), flush=True)
                time.sleep(max(0.0, SEC - 1.0))
            finally:
                print('stop', hex(cam.send(0x920B)[0]), flush=True)
