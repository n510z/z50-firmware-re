"""Read-only scout for cascade c2: one plain take in the current mode; during it read the encoder context, both
input frame descriptors (ctx[3], ctx[5]), the ref/work config, the runtime pool table and the IMP output words."""
import json, struct, sys, time
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import livecore as lc

out = {}
with lc.WpdCamera() as cam:
    c = lc.Cam(cam)
    out['identity'] = c.identity()
    out['act'] = hex(c.word(0xD0395EC4))
    c.set_prop(0xD1F0, 1)
    time.sleep(0.5)
    out['start'] = hex(cam.send(0x920A)[0])
    try:
        time.sleep(1.2)
        ctx = c.word(lc.ENC_CTX_PTR) if hasattr(lc, 'ENC_CTX_PTR') else c.word(0xC180A7F0)
        out['ctx'] = hex(ctx)
        cw = c.words(ctx, 20)
        out['ctx_words'] = [hex(w) for w in cw]
        for i in (2, 3, 5):
            if 0x80000000 <= cw[i] < 0xD1000000:
                out[f'ctx{i}'] = [hex(w) for w in c.words(cw[i], 0x58 // 4)]
        out['params'] = [hex(w) for w in c.words(c.word(0xC180A7E8), 0x30)]
        out['movie_cfg'] = [hex(w) for w in c.words(0xC1D7722C, 12)]
        out['pools'] = [hex(w) for w in c.words(0xC1F1DBE4, 0x1450 // 4)]
        out['imp0_out'] = [hex(w) for w in c.words(0x20380400, 16)]
        out['imp0_head'] = [hex(w) for w in c.words(0x20380000, 0x100 // 4)]
        out['row5'] = [hex(w) for w in c.words(0xC18FA850, 8)]
    finally:
        out['stop'] = hex(cam.send(0x920B)[0])
p = HERE / 'reports' / f'scout-c2-{time.strftime("%H%M%S")}.json'
p.write_text(json.dumps(out, indent=1))
print(p)
for k in ('act', 'start', 'stop', 'ctx', 'ctx_words', 'ctx2', 'ctx3', 'ctx5', 'params', 'movie_cfg', 'imp0_out', 'row5'):
    print(k, out.get(k))
