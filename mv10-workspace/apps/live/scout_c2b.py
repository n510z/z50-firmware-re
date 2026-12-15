"""Scout 2 for c2: a c1 take (2688 rows) reading the full IMP0 block, IMP1 head, unit 0x2020 and resizer channel 2."""
import sys
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import livecore as lc
import profiles as pf

lc.GROUPS['imp_full'] = [('imp0_full', 0x20380000, 0x440), ('imp1_head', 0x203c0000, 0x100), ('imp1_out', 0x203c0200, 0x240)]
lc.GROUPS['unit2020'] = [('u2020_a', 0x20202000, 0x100), ('u2020_b', 0x20203000, 0x40)]
lc.GROUPS['channel2'] = [('channel2', 0x20069300, 0x80)]
with lc.WpdCamera() as cam:
    c = lc.Cam(cam)
    rep = lc.record(c, pf.c1(int(sys.argv[1]) if len(sys.argv) > 1 else 2688), 3.0, (1.0,),
                    ('resizer', 'imp', 'imp_full', 'unit2020', 'channel2', 'prm'), label='scout-c2b')
print(rep['file'], rep['steps'])
