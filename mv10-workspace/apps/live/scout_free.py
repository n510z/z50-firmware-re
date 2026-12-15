"""Read-only: find RAM never written since boot (0x55 fill with rare decayed bits) in gaps of the pool table.
One 4-word sample per MiB through the probe copy routine; prints contiguous untouched runs."""
import sys, time
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import livecore as lc
import z50_live as zl

GAPS = [(0xE55E8000, 0xEDE3B000), (0xBD26BE00, 0xBFB00000), (0xD045F200, 0xD48CB400)]
STEP = 1 << 20


def fill(words):
    return sum(1 for w in words if bin(w ^ 0x55555555).count('1') <= 3) >= 3


ps = zl.probe_state()
with lc.WpdCamera() as cam:
    c = lc.Cam(cam)
    for lo, hi in GAPS:
        a = (lo + STEP - 1) & ~(STEP - 1)
        marks = []
        while a + 16 <= hi:
            marks.append((a, fill(lc.far_words(c, ps, a, 4))))
            a += STEP
        runs, start = [], None
        for addr, f in marks + [(None, False)]:
            if f and start is None:
                start = addr
            if not f and start is not None:
                runs.append((start, addr if addr else marks[-1][0] + STEP))
                start = None
        print(f'gap {lo:#x}..{hi:#x}: {sum(f for _, f in marks)}/{len(marks)} MiB untouched; runs:',
              [(hex(s), f'{(e - s) >> 20} MiB') for s, e in runs if e - s >= 8 * STEP])
