"""Vertical registration of a stock 4K take against an Open Gate take of the same scene (row profiles of the central
columns): which OG file rows does the stock frame cover?"""
import sys, av, numpy as np
def prof(path):
    c = av.open(path); v = c.streams.video[0]
    f = next(c.decode(v))
    Y = f.to_ndarray(format='gray').astype(np.float32)
    w = Y.shape[1]
    return [Y[:, int(w * a):int(w * b)].mean(axis=1) for a, b in ((0.30, 0.40), (0.45, 0.55), (0.60, 0.70))], Y.shape
ps, ss = prof(sys.argv[1]); po, so = prof(sys.argv[2])
print('stock', ss, 'og', so)
best = None
rows_s = np.arange(ss[0])
for k in np.arange(0.80, 0.90, 0.0005):                 # og rows per stock row
    for a in np.arange(100, 260, 0.5):                  # og row of stock row 0
        r = a + rows_s * k
        if r[-1] > so[0] - 1: continue
        score = 0
        for x, y in zip(ps, po):
            yi = np.interp(r, np.arange(so[0]), y)
            gx, gy = np.diff(x), np.diff(yi)
            score += np.corrcoef(gx, gy)[0, 1]
        if best is None or score > best[0]:
            best = (score, k, a)
score, k, a = best
print(f'best corr {score/3:.3f}: og_row = {a:.1f} + {k:.4f} * stock_row; stock rows 0..{ss[0]-1} = og rows {a:.1f}..{a + k*(ss[0]-1):.1f}')
for r in (1984, 1985, 1986, 1991, 1992, 1993):
    print(f'  og row {r} -> stock row {(r - a)/k:.1f}')
