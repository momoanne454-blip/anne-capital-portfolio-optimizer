"""Génère l'icône d'ACPO (PNG 512 px et ICO multi-tailles) — dessin original.

Carré bleu nuit arrondi, courbe de performance verte montante sur une grille discrète,
monogramme « AC ». Usage : python packaging/make_icon.py
"""

from __future__ import annotations

import os
from pathlib import Path

import matplotlib
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parents[1] / "src" / "acpo" / "resources" / "branding"
NAVY, NAVY2, GREEN, BLUE, WHITE = "#0B1F3A", "#13325C", "#22C55E", "#3B82F6", "#FFFFFF"


def draw(size: int = 1024) -> Image.Image:
    s = size
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = int(s * 0.2)
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=r, fill=NAVY)
    d.rounded_rectangle((int(s * .04), int(s * .04), s - int(s * .04), s - int(s * .04)),
                        radius=int(r * .85), outline=NAVY2, width=max(2, s // 90))
    for k in range(1, 4):                       # grille discrète
        y = int(s * (0.40 + 0.13 * k))
        d.line((int(s * .14), y, int(s * .86), y), fill=NAVY2, width=max(1, s // 160))
    pts = [(.14, .80), (.30, .70), (.42, .74), (.56, .58), (.68, .62), (.86, .40)]
    xy = [(int(x * s), int(y * s)) for x, y in pts]
    d.line(xy, fill=GREEN, width=max(3, s // 26), joint="curve")
    cx, cy = xy[-1]
    rr = s // 28
    d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=GREEN)
    font_path = os.path.join(matplotlib.get_data_path(), "fonts", "ttf", "DejaVuSans-Bold.ttf")
    font = ImageFont.truetype(font_path, int(s * 0.30))
    d.text((int(s * .14), int(s * .08)), "A", font=font, fill=WHITE)
    d.text((int(s * .14) + int(s * .21), int(s * .08)), "C", font=font, fill=BLUE)
    return img


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    big = draw(1024)
    big.resize((512, 512), Image.LANCZOS).save(OUT / "acpo.png")
    big.save(OUT / "acpo.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                                      (128, 128), (256, 256)])
    print(f"Icônes écrites dans {OUT}")


if __name__ == "__main__":
    main()
