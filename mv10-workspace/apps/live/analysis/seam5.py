"""PDAF-row signature over the whole frame, averaged over frames: per chroma row, U(left) - U(right) minus its local trend;
per luma row, the left/right antisymmetric row alternation. Prints the strongest rows and the last rows of the frame."""
import sys, av, numpy as np
for path in sys.argv[1:]:
    c = av.open(path); v = c.streams.video[0]
    acc = None; n = 0
    for f in c.decode(v):
        P = [np.frombuffer(p, np.uint8).reshape(p.height, p.line_size)[:, :p.width].astype(np.float32) for p in f.planes]
        acc = P if acc is None else [a + b for a, b in zip(acc, P)]
        n += 1
        if n >= 24: break
    Y, U, V = [a / n for a in acc]
    q = U.shape[1] // 6
    asym = U[:, :q].mean(axis=1) - U[:, -q:].mean(axis=1)
    d = asym - np.convolve(np.pad(asym, 8, mode='edge'), np.ones(17) / 17, mode='valid')
    yq = Y.shape[1] // 6
    ya = Y[:, :yq].mean(axis=1) - Y[:, -yq:].mean(axis=1)
    alt = np.zeros_like(ya); alt[1:-1] = ya[1:-1] - (ya[:-2] + ya[2:]) / 2
    print(f'== {path[-12:]} {Y.shape[1]}x{Y.shape[0]} frames {n}; U asym sigma {np.std(d):.2f}, Y alt sigma {np.std(alt):.2f}')
    print('   U rows:', sorted((int(r), round(float(d[r]), 1)) for r in np.argsort(np.abs(d))[-12:]))
    print('   Y rows:', sorted((int(r), round(float(alt[r]), 1)) for r in np.argsort(np.abs(alt))[-14:]))
    print('   last 8 chroma rows U asym:', ' '.join(f'{x:+.1f}' for x in d[-8:]), '| last 12 luma rows Y alt:', ' '.join(f'{x:+.1f}' for x in alt[-12:]))
    print('   first 8 chroma rows U asym:', ' '.join(f'{x:+.1f}' for x in d[:8]), '| first 12 luma rows Y alt:', ' '.join(f'{x:+.1f}' for x in alt[:12]))
