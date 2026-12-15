"""Offline geometry calculator for tall Open Gate recipes (no camera access, nothing is written to the camera).

Model (docs/25-OPEN-GATE-TALL-CLEAN-RU.md par. 1), all numbers in rows:
  sensor row r = window start s + window row w            (pdaf_start.py / c2.py --start, S96 table P+0x904)
  window row w = T2 output row y2 * k                      (T2 step k: 5/3 baked S131, 7/5 live c2)
  visible T2 rows y2 = [2*offY, 2*offY + CH)               (ISP row 5 crop, offY in half rows, stock 8)
  output H = CH * 3840 / 3976 (isotropic final scaler, width 3976 -> W; for W != 3840 the same crop is scaled)
Measured on the camera, fitted from two different chains (S131 5/3 3216x2160 and live 7/5 3840x2560 agree to 0.2 row):
  uncorrected PDAF rows at window rows 3451.5 and 3463.0 with start 2  -> sensor rows 3453.5 / 3465.0
  (RawTherapee NEF rows 3429 / 3441 = sensor - 24.4); the next row up (w 3439.5) IS corrected.
  start 26 corrects both (DSC_0268) -> correction limit L in window rows: 3439.5 + 12 - 24 = 3427.5 .. ok,
  so L is between 3439.5 (start 2, corrected) and 3451.5 (start 2, not corrected).
  sensor data: clean up to r 3753, one bright row ~3756, black from ~3758 (DSC_0268, S131 last row brighter).
Usage: python og_geometry.py            (prints the candidate table used in docs/25)
       python og_geometry.py --s 26 --k 7/5 --offy 4 --ch 2652 --w 3840 --h 2560 --fps 25"""
import argparse
from fractions import Fraction as F

PDAF_W_START2 = (3451.5, 3463.0)        # uncorrected rows, window coordinates at start 2
PDAF_PITCH = 12
L_LO, L_HI = 3439.5, 3451.5             # correction limit bounds (window rows)
CLEAN_MAX, BRIGHT = 3753, 3756
SUPPORT = 2                             # T2 filter reach, window rows (both ends)
RING_POOL, RING_N = 0x25464000, 40      # pool 0x2D, ring 40 slots (live_layout.py)
IMP_SLOT = 0x146D000                    # pool 0x1B slot of the live layout
STRIDE = 3984
MB_FRAME, MB_SEC_LEVEL, MB_SEC_HW = 36864, 983040, 1_280_000


def recipe(s, k, offy, ch, w, h, rh, fps):
    k = F(k)
    y0, y1 = 2 * offy, 2 * offy + ch
    r_top = s + float(y0 * k) - SUPPORT
    r_bot = s + float(y1 * k) + SUPPORT
    pd = [p + 2 for p in PDAF_W_START2]              # sensor rows of the two last PDAF rows (fixed on the chip)
    pdw = [p - s for p in pd]                        # their window rows for this start
    visible = [y0 <= (wr / float(k)) < y1 for wr in pdw]
    corr = []
    for wr in pdw:
        corr.append('yes' if wr <= L_LO else ('no' if wr >= L_HI else 'edge'))
    stripe = any(v and c != 'yes' for v, c in zip(visible, corr))
    stripe_s = 'none' if not stripe else ('EDGE' if all(c != 'no' for v, c in zip(visible, corr) if v) else 'YES')
    mbw, mbh = (w + 15) // 16, (h + 15) // 16
    mb = mbw * mbh
    plane = h + 16
    slot = (STRIDE * (plane + 4) * 3 // 2 + 0x3FF) & ~0x3FF
    return dict(s=s, k=str(k), offy=offy, ch=ch, size=f'{w}x{h}', rh=rh,
                rows=f'{r_top:.0f}..{r_bot:.0f}', cover=f'{min(100.0, (min(r_bot, CLEAN_MAX) - max(r_top, 0)) / 3728 * 100):.1f}%',
                pdaf_w='/'.join(f'{x:.1f}' for x in pdw), pdaf_corr='/'.join(corr), stripe=stripe_s,
                bottom='ok' if r_bot <= CLEAN_MAX else ('BRIGHT' if r_bot <= BRIGHT + 1 else 'BLACK'),
                t2_in=f'{float(rh * k):.0f}<=3780' if rh * k <= 3780 else f'{float(rh * k):.0f}>3780!',
                mb=mb, mb_frame='ok' if mb <= MB_FRAME else 'over L5.1',
                mb_s=f'{mb * fps / 1e6:.3f}M' + ('' if mb * fps <= MB_SEC_LEVEL else (' >L5.1' if mb * fps <= MB_SEC_HW else ' >HW!')),
                ring='ok' if RING_N * slot <= RING_POOL else 'NO', imp='ok' if STRIDE * (ch + 4) * 2 <= IMP_SLOT else 'NO',
                fps=fps)


CANDIDATES = [
    # label, s, k, offY, CH, W, H, RH, fps
    ('A live now', 2, '7/5', 8, 2652, 3840, 2560, 2688, 24),
    ('B start 14', 14, '7/5', 8, 2652, 3840, 2560, 2688, 24),
    ('C start 26', 26, '7/5', 8, 2652, 3840, 2560, 2688, 24),
    ('D 26 + offY 4', 26, '7/5', 4, 2652, 3840, 2560, 2688, 24),
    ('D3 26 + offY 3', 26, '7/5', 3, 2652, 3840, 2560, 2688, 24),
    ('E 26 + offY 5', 26, '7/5', 5, 2652, 3840, 2560, 2688, 24),
    ('F 26, 2496', 26, '7/5', 8, 2584, 3840, 2496, 2688, 25),
    ('G 14, 2496', 14, '7/5', 8, 2584, 3840, 2496, 2688, 25),
    ('H 2, 2352', 2, '7/5', 8, 2436, 3840, 2352, 2688, 25),
    ('I 2, 2400', 2, '7/5', 8, 2484, 3840, 2400, 2688, 25),
    ('J 3744x2496 = D', 26, '7/5', 4, 2652, 3744, 2496, 2688, 25),
    ('K baked 5/3 s26', 26, '5/3', 8, 2236, 3216, 2160, 2268, 25),
    ('L baked 5/3 s14 offY2', 14, '5/3', 2, 2236, 3216, 2160, 2268, 25),
    ('M D at 30p', 26, '7/5', 4, 2652, 3840, 2560, 2688, 30),
]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for n, d in (('s', None), ('offy', 8), ('ch', 2652), ('w', 3840), ('h', 2560), ('rh', 2688), ('fps', 25)):
        ap.add_argument(f'--{n}', type=int, default=d)
    ap.add_argument('--k', default='7/5')
    a = ap.parse_args()
    rows = [(lab, recipe(*c)) for lab, *c in CANDIDATES] if a.s is None else \
        [('custom', recipe(a.s, a.k, a.offy, a.ch, a.w, a.h, a.rh, a.fps))]
    keys = list(rows[0][1])
    print('label | ' + ' | '.join(keys))
    for lab, r in rows:
        print(lab + ' | ' + ' | '.join(str(r[k]) for k in keys))


if __name__ == '__main__':
    main()
