#!/usr/bin/env python
"""Generate ikon FIOS.app (fios.icns) secara lokal.

Pemakaian:
    .venv/bin/python scripts/make_fios_icon.py

Output:
    FIOS.app/Contents/Resources/fios.icns
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
RESOURCES = ROOT / "FIOS.app" / "Contents" / "Resources"
ICNS_PATH = RESOURCES / "fios.icns"

BASE = 1024
SCALE = 4
SIZE = BASE * SCALE

BG_TOP = (10, 18, 32)
BG_BOTTOM = (17, 28, 46)
EMERALD = (16, 185, 129)
EMERALD_DIM = (6, 95, 70)
LIME = (163, 230, 53)
GRID = (255, 255, 255, 18)


def _rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return mask


def _vertical_gradient(size: int) -> Image.Image:
    grad = Image.new("RGB", (1, size))
    for y in range(size):
        t = y / max(size - 1, 1)
        grad.putpixel(
            (0, y),
            tuple(round(BG_TOP[i] + (BG_BOTTOM[i] - BG_TOP[i]) * t) for i in range(3)),
        )
    return grad.resize((size, size))


def build_icon() -> Image.Image:
    canvas = _vertical_gradient(SIZE)
    draw = ImageDraw.Draw(canvas, "RGBA")

    # Grid halus (nuansa terminal market)
    step = SIZE // 8
    for i in range(1, 8):
        draw.line((i * step, 0, i * step, SIZE), fill=GRID, width=2 * SCALE)
        draw.line((0, i * step, SIZE, i * step), fill=GRID, width=2 * SCALE)

    # Candlestick naik (4 bar)
    bars = [
        (0.20, 0.62, 0.40, 0.78),
        (0.38, 0.50, 0.58, 0.72),
        (0.56, 0.38, 0.76, 0.60),
        (0.74, 0.24, 0.94, 0.50),
    ]
    body_w = int(SIZE * 0.085)
    for left, top, right, bottom in bars:
        cx = int((left + right) / 2 * SIZE)
        top_y, bottom_y = int(top * SIZE), int(bottom * SIZE)
        color = EMERALD if bottom < 0.6 else EMERALD_DIM
        # Wick
        draw.line((cx, top_y - int(SIZE * 0.05), cx, bottom_y + int(SIZE * 0.05)),
                  fill=color, width=int(SIZE * 0.012))
        # Body
        draw.rounded_rectangle(
            (cx - body_w // 2, top_y, cx + body_w // 2, bottom_y),
            radius=int(SIZE * 0.018),
            fill=color,
        )

    # Garis tren + glow
    trend = [(int(x * SIZE), int(y * SIZE)) for x, y in
             ((0.18, 0.72), (0.40, 0.60), (0.60, 0.44), (0.82, 0.26))]
    glow = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    ImageDraw.Draw(glow).line(trend, fill=LIME + (120,), width=int(SIZE * 0.022), joint="curve")
    glow = glow.filter(ImageFilter.GaussianBlur(SIZE * 0.012))
    canvas = Image.alpha_composite(canvas.convert("RGBA"), glow)
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.line(trend, fill=LIME + (255,), width=int(SIZE * 0.011), joint="curve")
    end_x, end_y = trend[-1]
    r = int(SIZE * 0.026)
    draw.ellipse((end_x - r, end_y - r, end_x + r, end_y + r), fill=LIME + (255,))

    # Mask sudut membulat ala ikon macOS
    canvas.putalpha(_rounded_mask(SIZE, int(SIZE * 0.2237)))
    return canvas.resize((BASE, BASE), Image.LANCZOS)


def write_icns(icon: Image.Image) -> Path:
    RESOURCES.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "fios.iconset"
        iconset.mkdir()
        specs = [
            (16, "icon_16x16.png"),
            (32, "icon_16x16@2x.png"),
            (32, "icon_32x32.png"),
            (64, "icon_32x32@2x.png"),
            (128, "icon_128x128.png"),
            (256, "icon_128x128@2x.png"),
            (256, "icon_256x256.png"),
            (512, "icon_256x256@2x.png"),
            (512, "icon_512x512.png"),
            (1024, "icon_512x512@2x.png"),
        ]
        for px, name in specs:
            icon.resize((px, px), Image.LANCZOS).save(iconset / name)

        iconutil = shutil.which("iconutil")
        if not iconutil:
            raise SystemExit("iconutil tidak ditemukan (butuh macOS).")
        subprocess.run(
            [iconutil, "-c", "icns", str(iconset), "-o", str(ICNS_PATH)],
            check=True,
        )
    return ICNS_PATH


def main() -> None:
    icon = build_icon()
    (RESOURCES / "fios.png").parent.mkdir(parents=True, exist_ok=True)
    icon.save(RESOURCES / "fios.png")
    path = write_icns(icon)
    print(f"Ikon dibuat: {path}")


if __name__ == "__main__":
    main()