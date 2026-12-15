import sys, av, numpy as np
from PIL import Image
c = av.open(sys.argv[1]); v = c.streams.video[0]
f = next(c.decode(v))
Y, U, V = [np.frombuffer(p, np.uint8).reshape(p.height, p.line_size)[:, :p.width].astype(float) for p in f.planes]
q = U.shape[1] // 8
lo, hi = int(sys.argv[2]), int(sys.argv[3])
for r in range(lo, hi):
    print(r, 'U L %.1f M %.1f R %.1f | V L %.1f R %.1f | Y(2r) L %.1f M %.1f R %.1f  Y(2r+1) L %.1f R %.1f' % (
        U[r, :q].mean(), U[r, 3*q:5*q].mean(), U[r, -q:].mean(), V[r, :q].mean(), V[r, -q:].mean(),
        Y[2*r, :2*q].mean(), Y[2*r, 6*q:10*q].mean(), Y[2*r, -2*q:].mean(), Y[2*r+1, :2*q].mean(), Y[2*r+1, -2*q:].mean()))
f.to_image().resize((804, 540)).save(sys.argv[4])
