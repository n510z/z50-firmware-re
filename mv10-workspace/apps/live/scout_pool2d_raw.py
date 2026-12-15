"""Read-only: raw state of the variable-size pool 0x2D object (0xC1D8A96C + idx*32128): header, the 31 free size-class
lists (+0x3C + n*32, 8 words each) and the used list (+0x7D5C, 8 words), plus the runtime entry 0xC1F1DBE4 + id*0x68.
Handle is re-read at every stage. Preview, 4 times during a take, after the stop. Writes reports/scout-pool2d-raw-<t>.json."""
import json, sys, time
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import livecore as lc

RUNTIME, VTAB, VSZ, USED = 0xC1F1DBE4, 0xC1D8A96C, 32128, 0x7D5C
PID = int(sys.argv[1], 16) if len(sys.argv) > 1 else 0x2D
ok = lambda a: 0x80000000 <= a < 0xD1000000


def snap(c):
    entry = c.words(RUNTIME + PID * 0x68, 0x68 // 4)
    obj = VTAB + (entry[0] & 0x3F) * VSZ
    head = c.words(obj, 15)
    free = {}
    for n in range(head[5] + 1):
        w = c.words(obj + 0x3C + n * 32, 8)
        if any(w):
            free[n] = [hex(x) for x in w]
    used = c.words(obj + USED, 8)
    nodes = {}
    for p in set(x for lst in ([int(v, 16) for v in f] for f in free.values()) for x in lst) | set(used):
        if ok(p) and not (obj <= p < obj + VSZ):
            nodes[hex(p)] = [hex(x) for x in c.words(p, 8)]
    # private frame pool made by 0x101272AA over base[0x2D]/base[0x50]: handle at 0xC261EF24 + 0x44
    g = c.words(0xC261EF24, 0x14)
    fp = dict(glob=[hex(x) for x in g])
    if g[0x11]:
        h = g[0x11]
        var = h >> 29
        o = (VTAB + (h & 0x3F) * VSZ) if var else (0xC1D89768 + (h & 0x3F) * 0x5C)
        fp.update(handle=hex(h), obj=hex(o), head=[hex(x) for x in c.words(o, 0x5C // 4)])
        if var:
            fp['used'] = [hex(x) for x in c.words(o + USED, 8)]
    return dict(entry=[hex(x) for x in entry], obj=hex(obj), head=[hex(x) for x in head], free=free, framepool=fp,
                used=[hex(x) for x in used], nodes=nodes)


def table(c):
    """every live pool: runtime entry word 0 = handle -> manager object header (simple 0xC1D89768 + idx*0x5C)."""
    out = dict(bases=[hex(x) for x in c.words(0xC261EDBC, 0x54)])
    for pid in range(0x51):
        e = c.words(RUNTIME + pid * 0x68, 8)
        if not e[0]:
            continue
        var = e[0] >> 29
        obj = (VTAB + (e[0] & 0x3F) * VSZ) if var else (0xC1D89768 + (e[0] & 0x3F) * 0x5C)
        out[hex(pid)] = dict(entry=[hex(x) for x in e], obj=hex(obj), head=[hex(x) for x in c.words(obj, 16)],
                             used=[hex(x) for x in c.words(obj + (USED if var else 0x38), 4)])
    return out


with lc.WpdCamera() as cam:
    c = lc.Cam(cam)
    c.identity()
    rep = dict(preview=snap(c))
    tables = dict(preview=table(c))
    c.set_prop(0xD1F0, 1)
    time.sleep(0.5)
    code = cam.send(0x920A)[0]
    print('start', hex(code), flush=True)
    if code != 0x2001:
        sys.exit('StartMovieRecord refused (app open? exit to the normal screen)')
    try:
        for k in range(4):
            time.sleep(1.0)
            rep[f'rec{k}'] = snap(c)
        tables['rec'] = table(c)
    finally:
        print('stop', hex(cam.send(0x920B)[0]), flush=True)
    time.sleep(1.5)
    rep['after'] = snap(c)
p = HERE / 'reports' / f'scout-pool2d-raw-{time.strftime("%H%M%S")}.json'
p.write_text(json.dumps(dict(stages=rep, tables=tables), indent=1))
for st, t in tables.items():
    print(st, 'base[0x2d]', t['bases'][0x2D], 'base[0x50]', t['bases'][0x50])
    for pid, d in t.items():
        if pid == 'bases':
            continue
        print(st, 'pool', pid, 'handle', d['entry'][0], 'head', ' '.join(d['head'][:7]), 'used', ' '.join(d['used'][:3]))
for st, s in rep.items():
    print(st, 'obj', s['obj'], 'entry0..3', s['entry'][:4], 'used', s['used'][:4])
    f = s['framepool']
    print('   framepool', f.get('handle'), f.get('obj'), ' '.join(f.get('head', [])), '| used', f.get('used'))
    for n, w in s['free'].items():
        print('   free class', n, w[:4])
print(p)
