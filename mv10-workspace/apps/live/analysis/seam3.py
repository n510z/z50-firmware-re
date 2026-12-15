"""Column profile of the seam error: signed deviation of rows vs clean neighbours, in 64-column bins, plus fine structure."""
import sys, av, numpy as np
c = av.open(sys.argv[1]); v = c.streams.video[0]
acc = None; n = 0
for f in c.decode(v):
    P = [np.frombuffer(p, np.uint8).reshape(p.height, p.line_size)[:, :p.width].astype(np.float32) for p in f.planes]
    cur = [P[0][2340:2400].copy(), P[1][1170:1200].copy(), P[2][1170:1200].copy()]
    acc = cur if acc is None else [a + b for a, b in zip(acc, cur)]
    n += 1
    if n >= 48: break
Y, U, V = [a / n for a in acc]
def prof(p, r, r0, clean, bins):
    ref = p[[x - r0 for x in clean]].mean(axis=0)
    d = p[r - r0] - ref
    return d.reshape(bins, -1).mean(axis=1), d
print('frames averaged', n)
for r in (1181, 1182, 1183, 1184, 1185, 1186, 1187, 1188):
    b, d = prof(U, r, 1170, (1176, 1177, 1178, 1192, 1193, 1194), 30)
    print(f'U {r}:', ' '.join(f'{x:+.0f}' for x in b))
for r in (1182, 1187):
    b, d = prof(V, r, 1170, (1176, 1177, 1178, 1192, 1193, 1194), 30)
    print(f'V {r}:', ' '.join(f'{x:+.0f}' for x in b))
for r in range(2362, 2378):
    b, d = prof(Y, r, 2340, (2352, 2353, 2354, 2355, 2384, 2385, 2386, 2387), 30)
    print(f'Y {r}:', ' '.join(f'{x:+.0f}' for x in b))
b, d = prof(U, 1182, 1170, (1176, 1177, 1178, 1192, 1193, 1194), 30)
print('U 1182 fine, cols 0..47   :', ' '.join(f'{x:+.0f}' for x in d[:48]))
print('U 1182 fine, cols 930..990:', ' '.join(f'{x:+.0f}' for x in d[930:990]))
print('U 1182 fine, last 48      :', ' '.join(f'{x:+.0f}' for x in d[-48:]))
b, d = prof(Y, 2364, 2340, (2352, 2353, 2354, 2355, 2384, 2385, 2386, 2387), 30)
print('Y 2364 fine, cols 0..47   :', ' '.join(f'{x:+.0f}' for x in d[:48]))
print('Y 2364 fine, last 48      :', ' '.join(f'{x:+.0f}' for x in d[-48:]))
