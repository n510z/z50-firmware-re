"""Row-wise noise (temporal std over frames, static scene) of Y/U/V in 20-row bands: does anything change near the pyramid end?"""
import sys, av, numpy as np
c = av.open(sys.argv[1]); v = c.streams.video[0]
S = [None] * 3; Q = [None] * 3; n = 0
for f in c.decode(v):
    P = [np.frombuffer(p, np.uint8).reshape(p.height, p.line_size)[:, :p.width].astype(np.float32) for p in f.planes]
    for k in range(3):
        S[k] = P[k] if S[k] is None else S[k] + P[k]
        Q[k] = P[k] ** 2 if Q[k] is None else Q[k] + P[k] ** 2
    n += 1
    if n >= 40: break
out = []
for k, name in enumerate('YUV'):
    var = np.maximum(Q[k] / n - (S[k] / n) ** 2, 0)
    step = 40 if k == 0 else 20
    rows = var.shape[0]
    band = [float(np.sqrt(var[r:r + step].mean())) for r in range(0, rows, step)]
    hf = np.abs(np.diff(S[k] / n, axis=1)).mean(axis=1)
    hfb = [float(hf[r:r + step].mean()) for r in range(0, rows, step)]
    print(name, 'temporal std per band (band = %d rows):' % step)
    print('  ', ' '.join(f'{b:.2f}' for b in band))
    print(name, 'spatial |dx| of the mean frame:')
    print('  ', ' '.join(f'{b:.2f}' for b in hfb))
