import sys, av, numpy as np
from PIL import Image
out = sys.argv[2]
c = av.open(sys.argv[1]); v = c.streams.video[0]
f = next(c.decode(v))
im = f.to_image()
im.resize((960, 640)).save(out + '-full.jpg', quality=80)
parts = [im.crop((x, 2330, x + 400, 2400)).resize((1200, 210), Image.NEAREST) for x in (0, 1720, 3440)]
canvas = Image.new('RGB', (1200, 640))
for k, p in enumerate(parts): canvas.paste(p, (0, k * 213))
canvas.save(out + '-seam.png')
Y, U, V = [np.frombuffer(p, np.uint8).reshape(p.height, p.line_size)[:, :p.width].astype(float) for p in f.planes]
for r in range(1176, 1192):
    print(r, 'U left %.1f mid %.1f right %.1f | V %.1f %.1f %.1f | Y(2r) %.1f %.1f %.1f  Y(2r+1) %.1f %.1f %.1f' % (
        U[r, :200].mean(), U[r, 860:1060].mean(), U[r, -200:].mean(), V[r, :200].mean(), V[r, 860:1060].mean(), V[r, -200:].mean(),
        Y[2*r, :400].mean(), Y[2*r, 1720:2120].mean(), Y[2*r, -400:].mean(), Y[2*r+1, :400].mean(), Y[2*r+1, 1720:2120].mean(), Y[2*r+1, -400:].mean()))
