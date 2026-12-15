"""Live test: shorter encoder input ring. The take reserves pool 0x2D as one region of N frames, N = immediate of
`movs r1,#0x3c` at 0x100AE42E (word 0x100AE42C = 0x213CB929). Patches the RAM code copy through the physical alias,
pushes the line out of the D-cache, records, samples the region (table 0xC1F20934 + 0x2D*56), restores the word.
Usage: ring_test.py [frames=40] [seconds=8]"""
import json, struct, sys, time
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import livecore as lc

SITE, STOCK, T = 0x100AE42C, 0x213CB929, 0xC1F20934
N = int(sys.argv[1]) if len(sys.argv) > 1 else 40
SEC = float(sys.argv[2]) if len(sys.argv) > 2 else 8.0
assert 8 <= N <= 60
ok = lambda a: 0x80000000 <= a < 0xD1000000


def region(c):
    e = c.words(T + 0x2D * 56, 14)
    return dict(count=e[11], regs=[[hex(x) for x in c.words(p, 6)] for p in e[1:11] if ok(p)])


def evict(c, addr):
    """same L1 set (8 KB per way), other pages: several rounds so the patched line is written back to RAM."""
    for _ in range(3):
        for k in range(1, 25):
            c.words(((addr & ~0x3F) ^ 0) + k * 0x2000 if addr + k * 0x2000 < 0xD0FF0000 else addr - k * 0x2000, 4)


with lc.WpdCamera() as cam:
    c = lc.Cam(cam)
    c.identity()
    a = lc.alias(SITE)
    cur = c.word(a)
    print('site', hex(a), hex(cur), flush=True)
    if cur != STOCK:
        sys.exit('unexpected word at the site, nothing written')
    rep = dict(frames=N, samples=[])
    c.write(a, struct.pack('<I', (STOCK & ~0x00FF0000) | (N << 16)))
    try:
        evict(c, a)
        print('patched', hex(c.word(a)), flush=True)
        c.set_prop(0xD1F0, 1)
        time.sleep(0.5)
        code = cam.send(0x920A)[0]
        print('start', hex(code), flush=True)
        if code != 0x2001:
            sys.exit('StartMovieRecord refused (app open? exit to the normal screen)')
        t0 = time.time()
        try:
            while time.time() - t0 < SEC:
                r = region(c)
                r['t'] = round(time.time() - t0, 2)
                rep['samples'].append(r)
                time.sleep(0.5)
        finally:
            rep['stop'] = hex(cam.send(0x920B)[0])
            print('stop', rep['stop'], flush=True)
    finally:
        c.write(a, struct.pack('<I', STOCK))
        evict(c, a)
        print('restored', hex(c.word(a)), flush=True)
    time.sleep(1.5)
    rep['after'] = region(c)
p = HERE / 'reports' / f'ring-{N}-{time.strftime("%H%M%S")}.json'
p.write_text(json.dumps(rep, indent=1))
for s in rep['samples'][:3] + rep['samples'][-1:]:
    print(s['t'], s['count'], s['regs'])
print('after', rep['after'])
print(p)
