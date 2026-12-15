"""Read-only: are pool 0x30 (0xF4575C00, 4 MiB) and movie cfg+0x08 (0xF4975C00, 0xBDD800) used during a 4K take?
Samples 4 words at 48 offsets in each area (pool 0x1b = positive control) before, during and after a take, through the
probe copy routine (0xF... is outside the FEE2 window). Needs `z50_live.py setup` this boot."""
import json, sys, time
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import livecore as lc
import z50_live as zl

AREAS = {'pool1b': (0xF236AC00, 0x220B000), 'pool30': (0xF4575C00, 0x400000), 'cfg08': (0xF4975C00, 0xBDD800)}


def sample(c, ps):
    out = {}
    for name, (base, size) in AREAS.items():
        step = (size // 48) & ~0xF
        out[name] = [lc.far_words(c, ps, base + i * step, 4) for i in range(48)]
    return out


def changed(a, b):
    return {n: sum(1 for x, y in zip(a[n], b[n]) if x != y) for n in a}


ps = zl.probe_state()
with lc.WpdCamera() as cam:
    c = lc.Cam(cam)
    c.identity()
    c.set_prop(0xD1F0, 1)
    s0 = sample(c, ps)
    time.sleep(1.0)
    s0b = sample(c, ps)
    cam.send(0x920A)
    try:
        time.sleep(0.5)
        s1 = sample(c, ps)
        s2 = sample(c, ps)
    finally:
        print('stop', hex(cam.send(0x920B)[0]))
    time.sleep(1.5)
    s3 = sample(c, ps)
print('preview vs preview (1 s):', changed(s0, s0b))
print('preview -> record      :', changed(s0b, s1))
print('record  -> record      :', changed(s1, s2))
print('record  -> after stop  :', changed(s2, s3))
for n in AREAS:
    print(n, 'samples:', [hex(w) for w in s1[n][0]], [hex(w) for w in s1[n][24]])
(HERE / 'reports' / f'scout-mem-{time.strftime("%H%M%S")}.json').write_text(json.dumps(dict(s0=s0, s0b=s0b, s1=s1, s2=s2, s3=s3)))
