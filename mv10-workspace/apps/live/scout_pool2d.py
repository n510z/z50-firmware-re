"""Read-only: chunks taken from the variable-size pool 0x2D (Nikon allocator 0x101ABDD8, objects 0xC1D8A96C + idx*32128;
+0x0C unit bytes, +0x14 units; used chunks in list +0x7D5C {first, last, count}, node {next, prev, value}, value = chunk
{?, bytes +4, base +8, units +0xC}). Preview, 4 times during a take, after the stop. Writes reports/scout-pool2d-<t>.json."""
import json, sys, time
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import livecore as lc

RUNTIME, VTAB, VSZ, USED = 0xC1F1DBE4, 0xC1D8A96C, 32128, 0x7D5C
PID = int(sys.argv[1], 16) if len(sys.argv) > 1 else 0x2D


def chunks(c, obj):
    first, last, count = c.words(obj + USED, 3)
    out, n = [], first
    for _ in range(min(count, 80)):
        if not (0x80000000 <= n < 0xD1000000):
            break
        nxt, prev, val = c.words(n, 3)
        if 0x80000000 <= val < 0xD1000000:
            d = c.words(val, 4)
            out.append(dict(bytes=d[1], base=d[2], units=d[3]))
        n = nxt
    return count, out


def snap(c, obj):
    head = c.words(obj, 0x40 // 4)
    count, ch = chunks(c, obj)
    return dict(head=[hex(x) for x in head], used_count=count,
                used=[dict(base=hex(x['base']), mb=round(x['bytes'] / 1048576, 2), units=x['units']) for x in ch],
                used_mb=round(sum(x['bytes'] for x in ch) / 1048576, 1))


with lc.WpdCamera() as cam:
    c = lc.Cam(cam)
    c.identity()
    h = c.word(RUNTIME + PID * 0x68)
    obj = VTAB + (h & 0x3F) * VSZ
    rep = dict(pool=hex(PID), handle=hex(h), obj=hex(obj), preview=snap(c, obj))
    c.set_prop(0xD1F0, 1)
    print('start', hex(cam.send(0x920A)[0]), flush=True)
    try:
        for k in range(4):
            time.sleep(1.0)
            rep[f'rec{k}'] = snap(c, obj)
    finally:
        print('stop', hex(cam.send(0x920B)[0]), flush=True)
    time.sleep(1.5)
    rep['after'] = snap(c, obj)
p = HERE / 'reports' / f'scout-pool2d-{time.strftime("%H%M%S")}.json'
p.write_text(json.dumps(rep, indent=1))
print('handle', rep['handle'], 'obj', rep['obj'], 'head', ' '.join(rep['preview']['head'][:8]))
for st in ('preview', 'rec0', 'rec1', 'rec2', 'rec3', 'after'):
    s = rep[st]
    print(f"{st:8s} used chunks {s['used_count']:3d}  {s['used_mb']:7.1f} MB  " +
          ' '.join(f"{u['mb']}MB@{u['base']}" for u in s['used'][:12]))
print(p)
