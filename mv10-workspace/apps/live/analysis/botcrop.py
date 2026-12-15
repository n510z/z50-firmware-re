"""Bottom strip of the first frame (3 x 400-column pieces, nearest-neighbour x3) + row means of the last rows."""
import sys, av, numpy as np
from PIL import Image
path, out, rows = sys.argv[1], sys.argv[2], int(sys.argv[3])
c = av.open(path); v = c.streams.video[0]
f = next(c.decode(v)); im = f.to_image(); W, H = im.size
parts = [im.crop((x, H - rows, x + 400, H)).resize((1200, rows * 3), Image.NEAREST) for x in (0, W // 2 - 200, W - 400)]
canvas = Image.new('RGB', (1200, rows * 9 + 8))
for k, p in enumerate(parts): canvas.paste(p, (0, k * (rows * 3 + 4)))
canvas.save(out)
Y = f.to_ndarray(format='gray').astype(float)
m = Y.mean(axis=1)
print('row means, last', rows, ':', ' '.join(f'{x:.0f}' for x in m[-rows:]))
