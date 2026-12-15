"""Read-only during a plain take (no live patches): the ISP block 0x20068000..0x2006A000, to diff stock 4K against
Open Gate and find the vertical range of the PDAF pixel correction. Usage: scout_sro_rec.py <label>"""
import sys, json, time
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import livecore as lc

label = sys.argv[1]
LO, HI = 0x20068000, 0x2006A000
rep = dict(label=label, base=LO)
with lc.WpdCamera() as cam:
    c = lc.Cam(cam)
    rep['identity'] = c.identity()
    rep['act'] = hex(c.word(0xD0395EC4))
    rep['d0a0'] = c.prop(0xD0A0)
    c.set_prop(0xD1F0, 1)
    rep['start'] = hex(c.cam.send(0x920A)[0])
    try:
        if rep['start'] == '0x2001':
            time.sleep(1.0)
            t = time.time()
            rep['tg_rows'] = c.word(0x2006123C)
            rep['words'] = [hex(w) for w in c.words(LO, (HI - LO) // 4)]
            rep['read_seconds'] = round(time.time() - t, 2)
    finally:
        rep['stop'] = hex(c.cam.send(0x920B)[0])
out = HERE / 'reports' / f'scout-sro-rec-{label}-{time.strftime("%H%M%S")}.json'
out.write_text(json.dumps(rep), encoding='utf8')
print(out.name, {k: v for k, v in rep.items() if k != 'words'}, 'nonzero', sum(1 for w in rep.get('words', []) if w != '0x0'))
