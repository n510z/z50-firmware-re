"""Locate the chroma seam: per-row vertical discontinuity in Y/U/V near the bottom, and its x extent, over frames."""
import sys, av, numpy as np
path = sys.argv[1]
c = av.open(path); v = c.streams.video[0]
for n, f in enumerate(c.decode(v)):
    if n not in (0, 1, 2, 40, 120, 200):
        continue
    planes = [np.frombuffer(p, np.uint8).reshape(p.height, p.line_size)[:, :p.width].astype(np.int16) for p in f.planes]
    print(f'frame {n} fmt {f.format.name} sizes', [p.shape for p in planes])
    for name, p in zip('YUV', planes):
        d = np.abs(np.diff(p, axis=0)).mean(axis=1)            # row r vs r+1
        med = np.median(d)
        top = np.argsort(d)[-6:][::-1]
        print(f'  {name}: median rowdiff {med:.2f}; top rows', [(int(r), round(float(d[r]), 2)) for r in top])
    # x extent of the seam in U: columns where rows 1181..1183 differ strongly from neighbours 1179/1186
    U, V = planes[1], planes[2]
    for name, p in (('U', U), ('V', V)):
        for r in range(1178, 1187):
            ref = (p[1176].astype(float) + p[1188]) / 2
            dev = p[r] - ref
            a = np.abs(dev)
            seg = a.reshape(-1, 96).mean(axis=1)                # 20 segments of 96 columns
            print(f'   {name} row {r}: mean dev {dev.mean():+.2f} |dev| {a.mean():.2f} seg', ' '.join(f'{s:.0f}' for s in seg))
    if n >= 200: break
