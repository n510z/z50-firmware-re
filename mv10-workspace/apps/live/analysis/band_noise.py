"""Temporal luma noise per row band and bright-speck count (static scene): python band_noise.py A.MOV [B.MOV ...]
Used for the Open Gate bottom-band noise check (docs/25 par. 7). Prints std over frames, averaged per 40-row band."""
import sys, av, numpy as np

def uniform_filter(x, k):
    pad = k // 2; p = np.pad(x, pad, mode='edge'); s = p.cumsum(0).cumsum(1)
    s = np.pad(s, ((1, 0), (1, 0)))
    return (s[k:, k:] - s[:-k, k:] - s[k:, :-k] + s[:-k, :-k]) / (k * k)
def stats(path, n=48, band=40):
    c = av.open(path); fr = []
    for i, f in enumerate(c.decode(video=0)):
        if i >= n: break
        fr.append(f.to_ndarray(format='gray').astype(np.float32))
    a = np.stack(fr); sd = a.std(axis=0)                      # temporal noise per pixel
    m = a.mean(axis=0); hp = a[0] - uniform_filter(a[0], 7)  # specks: pixels far above their 7x7 neighbourhood
    H = a.shape[1]
    rows = []
    for y in range(0, H - band + 1, band):
        rows.append((y, float(np.median(sd[y:y+band])), int((hp[y:y+band] > 12).sum())))
    return rows
res = [stats(p) for p in sys.argv[1:]]
print('rows      ' + ' | '.join(f'{p.split("/")[-1][:12]:>18}' for p in sys.argv[1:]))
for k in range(len(res[0])):
    print(f'{res[0][k][0]:5d}-{res[0][k][0]+39:<4d}' + ' | '.join(f'sd {r[k][1]:4.2f} specks {r[k][2]:5d}' for r in res))
