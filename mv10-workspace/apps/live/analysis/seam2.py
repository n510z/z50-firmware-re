"""Seam finder: rows whose left-vs-right U imbalance stands out (the seam is antisymmetric in x, zero in the centre)."""
import sys, av, numpy as np
for path in sys.argv[1:]:
    c = av.open(path); v = c.streams.video[0]
    f = next(c.decode(v))
    Y, U, V = [np.frombuffer(p, np.uint8).reshape(p.height, p.line_size)[:, :p.width].astype(float) for p in f.planes]
    q = U.shape[1] // 8
    asym = U[:, :q].mean(axis=1) - U[:, -q:].mean(axis=1)
    base = np.convolve(asym, np.ones(31) / 31, mode='same')
    d = asym - base
    rows = np.argsort(np.abs(d))[-10:][::-1]
    print(path[-12:], Y.shape, 'U L-R outlier rows (chroma row, value):', sorted((int(r), round(float(d[r]), 1)) for r in rows))
    alt = (Y[1:-1, :400].mean(axis=1) * 2 - Y[:-2, :400].mean(axis=1) - Y[2:, :400].mean(axis=1))
    rows = np.argsort(np.abs(alt))[-10:][::-1] + 1
    print('   Y left alternation rows:', sorted((int(r), round(float(alt[r - 1]), 1)) for r in rows))
