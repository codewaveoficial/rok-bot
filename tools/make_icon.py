"""Gera src/assets/icon.ico e icon.png (ícone do app)."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "assets"

SIZE = 256
img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))

# máscara arredondada
mask = Image.new("L", (SIZE, SIZE), 0)
ImageDraw.Draw(mask).rounded_rectangle([8, 8, SIZE - 8, SIZE - 8], radius=58, fill=255)

# gradiente diagonal índigo -> violeta
grad = Image.new("RGBA", (SIZE, SIZE))
px = grad.load()
for y in range(SIZE):
    for x in range(SIZE):
        t = (x + y) / (2.0 * SIZE)
        r = int(0x5A + (0x8B - 0x5A) * t)
        g = int(0x6B + (0x5C - 0x6B) * t)
        b = int(0xFF + (0xF6 - 0xFF) * t)
        px[x, y] = (r, g, b, 255)
img.paste(grad, (0, 0), mask)

d = ImageDraw.Draw(img)
font_path = None
for cand in (r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arialbd.ttf"):
    if Path(cand).exists():
        font_path = cand
        break
if font_path:
    font = ImageFont.truetype(font_path, 150)
    bbox = d.textbbox((0, 0), "R", font=font)
    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    d.text(((SIZE - w) / 2 - bbox[0], (SIZE - h) / 2 - bbox[1] - 8), "R", font=font, fill=(255, 255, 255, 255))

# ponto dourado (marca RoK)
d.ellipse([SIZE - 86, 42, SIZE - 44, 84], fill=(0xF5, 0xC4, 0x5B, 255))
# anel sutil
d.rounded_rectangle([10, 10, SIZE - 10, SIZE - 10], radius=56, outline=(255, 255, 255, 46), width=4)

img.save(OUT / "icon.png")
sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
img.save(OUT / "icon.ico", sizes=sizes)
print("icon salvo em", OUT)
