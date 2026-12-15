"""Camera check of S149-MEM (apps/fwpatch/build_s149.py), read-only except one normal take.
  1  the S149 bytes are in the RAM image copy (hook, both pool records, RING word)
  2  live pools: 0x1B at the new base with the 2688-row slot, 0x2D = 24 units
  3  a take: region over pool 0x2D = RING frames, region over pool 0x1B at the new base; start/stop codes
Run from the normal shooting screen (no app open), movie mode. Usage: s149_check.py [seconds=6]"""
import json, struct, sys, time
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'fwpatch'))
import livecore as lc
import build_s149 as s

RUNTIME, T = 0xC1F1DBE4, 0xC1F20934
SEC = float(sys.argv[1]) if len(sys.argv) > 1 else 6.0
REPORT = json.loads((HERE.parent / 'out' / 's149' / 'EG1630WJ.json').read_text())
ok = lambda a: 0x80000000 <= a < 0xD1000000
fails = []


def check(name, good, detail=''):
    print(('ok   ' if good else 'FAIL ') + name + (f'  {detail}' if detail else ''), flush=True)
    if not good:
        fails.append(name)


def regions(c, pid):
    e = c.words(T + pid * 56, 14)
    return [c.words(p, 6) for p in e[1:11] if ok(p)]


with lc.WpdCamera() as cam:
    c = lc.Cam(cam)
    c.identity()
    for e in REPORT['edits']:
        a, new = int(e['address'], 16), bytes.fromhex(e['new'])
        got = c.read(lc.alias(a), len(new))
        check(f"1 bytes at {e['address']} ({e['note']})", got == new, got.hex() if got != new else '')
    ring_at = int(REPORT['layout']['ring_word'], 16)
    ring = c.word(lc.alias(ring_at))
    check('1 RING word', ring == s.RING, str(ring))
    b1, d2 = c.words(RUNTIME + 0x1B * 0x68, 4), c.words(RUNTIME + 0x2D * 0x68, 4)
    check('2 pool 0x1B base/bytes/slot', tuple(b1[1:4]) == (s.NEW_1B[4], s.NEW_1B[1], s.NEW_1B[2]),
          ' '.join(hex(x) for x in b1))
    check('2 pool 0x2D base/bytes/unit', tuple(d2[1:4]) == (s.NEW_2D[4], s.NEW_2D[1], s.NEW_2D[2]),
          ' '.join(hex(x) for x in d2))
    if fails:
        sys.exit('S149 is not what runs on the camera; no take made')
    print('preview regions 0x1B:', [[hex(x) for x in r] for r in regions(c, 0x1B)], flush=True)
    c.set_prop(0xD1F0, 1)
    time.sleep(0.5)
    code = cam.send(0x920A)[0]
    check('3 StartMovieRecord', code == 0x2001, hex(code))
    if code == 0x2001:
        try:
            time.sleep(1.0)
            r2d, r1b = regions(c, 0x2D), regions(c, 0x1B)
            print('take regions 0x2D:', [[hex(x) for x in r] for r in r2d])
            print('take regions 0x1B:', [[hex(x) for x in r] for r in r1b], flush=True)
            check('3 frame ring', len(r2d) == 1 and r2d[0][1] == s.NEW_2D[4] and r2d[0][4] == ring)
            check('3 IMP output region at the new base', any(r[1] == s.NEW_1B[4] for r in r1b))
            time.sleep(max(0.0, SEC - 1.0))
        finally:
            stop = cam.send(0x920B)[0]
        check('3 EndMovieRecord', stop == 0x2001, hex(stop))
print('S149 on camera: ' + ('all checks passed' if not fails else f'FAILED: {fails}'))
