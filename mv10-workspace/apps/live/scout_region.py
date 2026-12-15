"""Read-only: region manager (0x1019083E create / 0x1019091E delete; table 0xC1F20934 + id*56: [0] parent desc, [4..0x28]
10 region ptrs, [0x2C] count, [0x30] free start, [0x34] free bytes; region = {handle 0x01PPiiii, base, size, slot, count,
refs}) for pool 0x2D, and the frame views (0x1019098A; 50 ptrs at table + 0x15E0, live count at 0xC1F21934 + 0x6A8;
view = {handle 0x02xxxxxx, {region handle, offset} * n, n at +0xF4, +0xF8}). Preview, N fast samples in a take, after.
Writes reports/scout-region-<t>.json."""
import json, sys, time
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import livecore as lc

T, VIEWS, NVIEW = 0xC1F20934, 0xC1F20934 + 0x15E0, 0xC1F21934 + 0x6A8
PID = int(sys.argv[1], 16) if len(sys.argv) > 1 else 0x2D
N = int(sys.argv[2]) if len(sys.argv) > 2 else 14
ok = lambda a: 0x80000000 <= a < 0xD1000000


def snap(c, full=False):
    e = c.words(T + PID * 56, 14)
    regs = [[hex(x) for x in c.words(p, 6)] for p in e[1:11] if ok(p)]
    out = dict(t=round(time.time() - T0, 2), entry=[hex(x) for x in e], regions=regs, nviews=c.word(NVIEW))
    views = []
    for p in c.words(VIEWS, 52)[:50]:
        if ok(p):
            w = c.words(p, 8)
            tail = c.words(p + 0xF0, 3)
            views.append(dict(h=hex(w[0]), parts=[hex(x) for x in w[1:8]], tail=[hex(x) for x in tail]))
    out['views'] = views
    return out


with lc.WpdCamera() as cam:
    c = lc.Cam(cam)
    c.identity()
    T0 = time.time()
    rep = dict(preview=snap(c))
    c.set_prop(0xD1F0, 1)
    time.sleep(0.5)
    code = cam.send(0x920A)[0]
    print('start', hex(code), flush=True)
    if code != 0x2001:
        sys.exit('StartMovieRecord refused (app open? exit to the normal screen)')
    try:
        rep['rec'] = [snap(c) for _ in range(N)]
    finally:
        print('stop', hex(cam.send(0x920B)[0]), flush=True)
    time.sleep(1.5)
    rep['after'] = snap(c)
p = HERE / 'reports' / f'scout-region-{time.strftime("%H%M%S")}.json'
p.write_text(json.dumps(rep, indent=1))
for s in [rep['preview']] + rep['rec'] + [rep['after']]:
    print(f"t {s['t']:6.2f} regions {s['entry'][11]} free {s['entry'][12]} {s['entry'][13]} | "
          + ' ; '.join(' '.join(r) for r in s['regions']) + f" | views {s['nviews']}")
    for v in s['views'][:60]:
        print('     ', v['h'], ' '.join(v['parts']), '|', ' '.join(v['tail']))
print(p)
