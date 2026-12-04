"""Draws the synthetic demo product photo (a tumbler on a light grey studio background).
Run from the repository root: python backend/demo_data/make_demo_photo.py"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W = H = 900
img = Image.new("RGB", (W, H), (234, 234, 230))
d = ImageDraw.Draw(img)
# handle
d.rounded_rectangle([560, 330, 680, 620], radius=60, outline=(120, 140, 105), width=34)
# body: tapered cylinder with horizontal shading
body = Image.new("RGB", (W, H))
mask = Image.new("L", (W, H), 0)
ImageDraw.Draw(mask).polygon([(300, 260), (600, 260), (570, 760), (330, 760)], fill=255)
x = np.linspace(0, 1, W)
shade = 0.75 + 0.35 * np.sin(np.pi * np.clip((x - 0.3) / 0.4, 0, 1))
base = np.array([150, 172, 132])
body_arr = np.clip(base[None, None, :] * shade[None, :, None] * np.ones((H, 1, 1)), 0, 255).astype(np.uint8)
img.paste(Image.fromarray(body_arr), (0, 0), mask)
# lid and straw
d.rounded_rectangle([288, 220, 612, 272], radius=14, fill=(70, 74, 70))
d.rectangle([470, 90, 488, 230], fill=(200, 205, 200))
d.text((385, 470), "DemoBrand", fill=(235, 240, 230))
img = img.filter(ImageFilter.GaussianBlur(0.6))
out = Path(__file__).parent / "demo_product.jpg"
img.save(out, quality=92)
print("saved", out)
