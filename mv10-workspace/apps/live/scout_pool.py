"""Read-only: Nikon pool objects (table 0xC1D89768, 0x5C bytes each, +0x18 free list, +0x38 used list) for given pool
ids; handle = word 0 of the runtime pool entry 0xC1F1DBE4 + id*0x68. Dumps objects and walks both lists (node layout is
probed: first word = next). Usage: scout_pool.py [record] [ids...]"""
import json, sys, time
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import livecore as lc

RUNTIME, OBJTAB, OBJSZ = 0xC1F1DBE4, 0xC1D89768, 0x5C
args = sys.argv[1:]
record = bool(args and args[0] == 'record')
ids = [int(x, 16) for x in (args[1:] if record else args)] or [0x2D, 0x1B]


def obj_of(c, pid):
    h = c.word(RUNTIME + pid * 0x68)
    return h, OBJTAB + (h & 0x3F) * OBJSZ


def walk(c, head_addr, limit=64):
    """list head at head_addr: [first, last?]; node = {next, prev?, value?}; returns node words."""
    nodes, n = [], c.word(head_addr)
    while n and len(nodes) < limit and 0x80000000 <= n < 0xD1000000:
        w = c.words(n, 4)
        nodes.append([hex(x) for x in w])
        n = w[0]
        if n == head_addr:
            break
    return nodes


def snap(c):
    out = {}
    for pid in ids:
        h, o = obj_of(c, pid)
        ow = c.words(o, OBJSZ // 4)
        out[hex(pid)] = dict(handle=hex(h), obj=hex(o), words=[hex(x) for x in ow],
                             free=walk(c, o + 0x18), used=walk(c, o + 0x38))
    return out


with lc.WpdCamera() as cam:
    c = lc.Cam(cam)
    c.identity()
    rep = dict(preview=snap(c))
    if record:
        c.set_prop(0xD1F0, 1)
        print('start', hex(cam.send(0x920A)[0]), flush=True)
        try:
            for k in range(4):
                time.sleep(0.8)
                rep[f'rec{k}'] = snap(c)
        finally:
            print('stop', hex(cam.send(0x920B)[0]), flush=True)
        time.sleep(1.5)
        rep['after'] = snap(c)
p = HERE / 'reports' / f'scout-pool-{time.strftime("%H%M%S")}.json'
p.write_text(json.dumps(rep, indent=1))
for stage, s in rep.items():
    for pid, d in s.items():
        print(f"{stage:8s} pool {pid}: handle {d['handle']} obj {d['obj']} free {len(d['free'])} used {len(d['used'])}")
print('preview objects:')
for pid, d in rep['preview'].items():
    print(pid, ' '.join(d['words']))
    print('   first free node', d['free'][:2], ' first used node', d['used'][:2])
print(p)
