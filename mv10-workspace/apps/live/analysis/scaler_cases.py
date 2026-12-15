"""Native final-scaler coefficients (0x10127c8e, Unicorn) for the live C2 sizes: is the origin still inside the source?"""
import sys, struct
from pathlib import Path
sys.path.insert(0, r'Z:\proshivka\emulator\tools')
import s125_scaler_probe as sp
from z50_native import RAM

image = Path(sys.argv[1]).read_bytes()
CASES = [((3976, 2236), (3840, 2160), 'stock 4K'),
         ((3976, 2652), (3840, 2560), 'works on camera (DSC_0260/0261)'),
         ((3976, 2660), (3968, 2656), 'FAILED on camera (all 3968 runs)'),
         ((3976, 2664), (3968, 2656), 'candidate ch 2664'),
         ((3976, 2668), (3968, 2656), 'candidate ch 2668'),
         ((3976, 2652), (3968, 2640), 'candidate h 2640'),
         ((3976, 2668), (3952, 2640), 'candidate 3952x2640'),
         ((3976, 2652), (3968, 2560), 'width only')]
for (sw, sh), (dw, dh), note in CASES:
    for aspect in (1, 0):
        for x0, y0 in ((12, 16), (0, 0)):
            c, ev = sp.base_context(image)
            args = (sw, sh, sw, sh, x0, y0, dw, dh, dw, dh, aspect, RAM)
            try:
                c.call(sp.GENERIC, args)
                w = struct.unpack('<8I', c.u.mem_read(RAM, 32))
                ox, oy = w[0], w[1]
                sx, sy = (w[2] & 0xffffff) / 65536, (w[5] & 0xffffff) / 65536
                bad = oy >= 0x40000000 or ox >= 0x40000000
                last = oy / 65536 + sy * dh if not bad else float('nan')
                print(f'{sw}x{sh} -> {dw}x{dh} aspect {aspect} origin ({x0},{y0}): w0 {ox:#010x} w1 {oy:#010x} step {sx:.5f}/{sy:.5f} '
                      f'last src row {last:8.2f} of {y0 + sh}  {"ORIGIN WRAPPED" if bad else ("READS PAST SOURCE" if last > y0 + sh + 0.01 else "ok")}  [{note}]')
            except Exception as e:
                print(sw, sh, dw, dh, aspect, 'error', e)
