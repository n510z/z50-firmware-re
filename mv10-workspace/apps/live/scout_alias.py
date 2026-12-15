"""Read-only: find the writable RAM alias of the appended stub page 0x11e13xxx (1 MiB sections keep the low 20 bits)."""
import sys
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import livecore as lc

VA = 0x11E139C0
with lc.WpdCamera() as cam:
    c = lc.Cam(cam)
    c.identity()
    want = c.words(VA, 4)
    print('want', [hex(w) for w in want])
    hits = []
    for sec in range(0x800, 0xD10):
        a = sec << 20 | VA & 0xFFFFF
        try:
            if c.words(a, 1)[0] == want[0] and c.words(a, 4) == want:
                hits.append(a); print('hit', hex(a), flush=True)
        except Exception as e:
            print('stop at', hex(a), e); break
    print('hits', [hex(h) for h in hits])
