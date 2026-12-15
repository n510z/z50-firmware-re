"""Read-only: the ISP register block 0x20068000..0x2006A000 in the current preview (ranges read before by S39/S70R dumps).
Purpose: compare with the M10V SDK SRO layout (SDC/DPC/AFPB = PDAF pixel handling, VRB/HRB = Bayer resizers)."""
import sys, json, time
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import livecore as lc

LO, HI = 0x20068000, 0x2006A000
with lc.WpdCamera() as cam:
    c = lc.Cam(cam)
    ident = c.identity()
    words = c.words(LO, (HI - LO) // 4)
    rows = c.word(0x2006123C)
out = HERE / 'reports' / f'scout-sro-{time.strftime("%H%M%S")}.json'
out.write_text(json.dumps(dict(base=LO, tg_rows=rows, identity=ident, words=[hex(w) for w in words])), encoding='utf8')
print(out, 'tg rows', rows, 'nonzero', sum(1 for w in words if w))
