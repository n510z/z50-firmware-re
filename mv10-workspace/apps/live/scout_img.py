"""Read-only: which parts of the image region (pool 0x2D 30 x 26 MB, 0x2E, 0x26) does movie mode write?
One 4-word FEE2 sample per MiB of 0x8AF00000..0xBBD21000, in preview twice and during a take twice; prints, per pool
0x2D slot, how many samples changed. Writes reports/scout-img-<time>.json."""
import json, sys, time
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import livecore as lc

LO, HI, STEP = 0x8AF00000, 0xBBD21000, 1 << 20
SLOT, NSLOT = 0x018D9800, 30


def sample(c):
    return [tuple(c.words(a, 4)) for a in range(LO, HI, STEP)]


def per_slot(a, b):
    out = {}
    for k, (x, y) in enumerate(zip(a, b)):
        addr = LO + k * STEP
        slot = (addr - LO) // SLOT if addr < LO + SLOT * NSLOT else f'tail@{addr:#x}'
        key = f's{slot:02d}' if isinstance(slot, int) else 'after 0x2D (0x2E/0x26)'
        n, ch = out.get(key, (0, 0))
        out[key] = (n + 1, ch + (x != y))
    return out


with lc.WpdCamera() as cam:
    c = lc.Cam(cam)
    c.identity()
    act = c.word(0xD0395EC4)
    c.set_prop(0xD1F0, 1)
    t = time.time()
    p0 = sample(c)
    print(f'one pass: {time.time() - t:.1f} s, {len(p0)} samples; open gate {act == 0x3154474F}', flush=True)
    p1 = sample(c)
    print('start', hex(cam.send(0x920A)[0]), flush=True)
    try:
        r0 = sample(c)
        r1 = sample(c)
    finally:
        print('stop', hex(cam.send(0x920B)[0]), flush=True)
rep = dict(preview=per_slot(p0, p1), preview_to_record=per_slot(p1, r0), record=per_slot(r0, r1))
print(f"{'slot':24s} preview  ->rec   rec")
for key in rep['record']:
    print(f"{key:24s} {rep['preview'][key][1]:3d}/{rep['preview'][key][0]:<3d} {rep['preview_to_record'][key][1]:3d}   "
          f"{rep['record'][key][1]:3d}")
(HERE / 'reports' / f'scout-img-{time.strftime("%H%M%S")}.json').write_text(json.dumps(dict(rep=rep, open_gate=act == 0x3154474F)))
