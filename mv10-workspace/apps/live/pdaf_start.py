"""Live test of the PDAF-row law: move the Open Gate sensor window start and record a plain take.

Mechanism: the S96 sensor patch table of the firmware (ch8 hook stage 1, 0x11e15778): with PRM1 armed and a count in
P+0x900, a sensor setup frame whose register matches an entry {u16 register, u16 halfword index, u16 value, u16 0} at
P+0x904 is sent from a patched RAM copy and the built-in window rewrite (start 2, 3780 rows) is skipped (hits P+0x8fc).
Register 0x0000 frame: halfwords 13/14 = window start lo/hi, 15/16 = rows lo/hi.

Law under test (docs/12 par. 12.11): the ISP corrects PDAF rows only in window rows < 3456 (= 288 x 12). START must keep the
row law (START + 190 + 285) % 12 == 9: 2, 14, 26, 38.   The script arms PRM1 itself with flags 0.

Usage: pdaf_start.py START [--rows 3780] [--seconds 3] [--no-record]      /      pdaf_start.py off"""
import sys, json, time, struct, argparse
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import livecore as lc

COUNT, TABLE, HITS = lc.P + 0x900, lc.P + 0x904, lc.P + 0x8FC
ap = argparse.ArgumentParser()
ap.add_argument('start')
ap.add_argument('--rows', type=int, default=3780)
ap.add_argument('--seconds', type=float, default=3.0)
ap.add_argument('--no-record', action='store_true')
a = ap.parse_args()
off = a.start == 'off'
start = 0 if off else int(a.start)
if not off and (start % 2 or not 0 <= start <= 38 or (start + 190 + 285) % 12 != 9):
    sys.exit('START: even, 0..38, (START + 475) % 12 == 9  ->  2, 14, 26, 38')
entries = [(0, 13, start & 0xFF), (0, 14, start >> 8), (0, 15, a.rows & 0xFF), (0, 16, a.rows >> 8)]
table = b''.join(struct.pack('<4H', r, i, v, 0) for r, i, v in entries)

rep = dict(start=a.start, rows=a.rows)
with lc.WpdCamera() as cam:
    c = lc.Cam(cam)
    rep['identity'] = c.identity()
    act = c.word(0xD0395EC4)
    if act != 0x3154474F:
        sys.exit(f'ACT {act:#x}: select Open Gate in the frame size menu first')
    if lc.load_state().get('applied'):
        sys.exit('a live profile is applied: run c2.py restore first')
    c.write(lc.P, bytes(4))                                          # disarm, then a clean page: flags 0 = no other hook
    c.write(lc.P, bytes(lc.P_SIZE))
    if not off:
        c.write(TABLE, table)
        c.write(COUNT, struct.pack('<I', len(entries)))
        c.write(lc.P, struct.pack('<I', lc.P_MAGIC))                 # arm last
    rep['table'] = [hex(w) for w in c.words(HITS, 2 + 2 * len(entries))]
    d0 = c.prop(0xD0A0)
    other = 2 if d0 != 2 else 1
    c.set_prop(0xD0A0, other); time.sleep(1.5)                       # movie size toggle re-runs the sensor setup
    c.set_prop(0xD0A0, d0); time.sleep(1.5)
    rep['d0a0'], rep['tg_rows'], rep['hits'] = d0, c.word(0x2006123C), c.word(HITS)
    if not a.no_record:
        c.set_prop(0xD1F0, 1)
        rep['rec_start'] = hex(c.cam.send(0x920A)[0])
        try:
            time.sleep(a.seconds)
            rep['line_count'] = hex(c.word(0x20069548))
            rep['hits_rec'] = c.word(HITS)
        finally:
            # camera 2026-11-16: with the table still armed at the stop the preview restart hung the resizer
            # (pink garbage on the screen, power cycle). The window is sent at the record start only: disarm first.
            c.write(lc.P, bytes(4))
            rep['rec_stop'] = hex(c.cam.send(0x920B)[0])
    c.write(lc.P, bytes(4))
    time.sleep(1.5)
    c.set_prop(0xD0A0, other); time.sleep(1.5)                       # sensor setup again, now with the built-in window
    c.set_prop(0xD0A0, d0); time.sleep(1.5)
    rep['lines_after'] = [hex(c.word(0x20069548)) for _ in range(3)]
    rep['preview_alive'] = len(set(rep['lines_after'])) > 1 or rep['lines_after'][0] != '0x0'
out = HERE / 'reports' / f'pdaf-start-{a.start}-{time.strftime("%H%M%S")}.json'
out.write_text(json.dumps(rep, indent=1), encoding='utf8')
print(rep)
