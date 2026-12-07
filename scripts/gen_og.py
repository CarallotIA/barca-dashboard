"""Genera les caràtules de previsualització (1200x630) dels enllaços de jugador a partir de fotos/<dorsal>.webp.
Ús: python scripts/gen_og.py   (només cal repetir-ho si canvien les fotos)"""
import os, glob
from PIL import Image, ImageDraw, ImageFont, ImageFilter
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
W, H = 1200, 630
def font(sz):
    for f in ('C:/Windows/Fonts/ariblk.ttf', 'C:/Windows/Fonts/arialbd.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'):
        if os.path.exists(f): return ImageFont.truetype(f, sz)
    return ImageFont.load_default()
def bg():
    im = Image.new('RGB', (W, H)); px = im.load()
    a, b = (0, 77, 152), (165, 0, 68)
    for y in range(H):
        for x in range(W):
            t = min(1, max(0, (x / W) * 0.8 + (y / H) * 0.2))
            px[x, y] = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
    return im
base = bg()
for f in glob.glob(os.path.join(ROOT, 'fotos', '*.webp')):
    n = os.path.basename(f)[:-5]
    if not n.isdigit(): continue
    im = base.copy()
    d = ImageDraw.Draw(im)
    d.text((70, 150), n, font=font(330), fill=(255, 255, 255))
    d.text((78, 90), 'FC BARCELONA', font=font(34), fill=(237, 187, 0))
    p = Image.open(f).convert('RGBA'); k = (H - 20) / p.height
    p = p.resize((int(p.width * k), int(p.height * k)), Image.LANCZOS)
    sh = Image.new('RGBA', im.size, (0, 0, 0, 0)); sh.paste((0, 0, 0, 120), (0, 0, im.size[0], im.size[1]), None)
    x = W - p.width - 90
    im.paste(p, (x, H - p.height), p)
    os.makedirs(os.path.join(ROOT, 'fotos', 'og'), exist_ok=True)
    im.save(os.path.join(ROOT, 'fotos', 'og', n + '.jpg'), quality=84, optimize=True)
    print('ok', n)
