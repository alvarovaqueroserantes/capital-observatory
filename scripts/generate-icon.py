"""Generate the Capital Observatory icon and social-preview banner (PNG).

Requires Pillow (not a project dependency; a build-time asset tool only).
Run: python scripts/generate-icon.py  ->  writes assets/icon-<size>.png and assets/social-preview.png
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ASSETS = Path(__file__).resolve().parent.parent / "assets"
SIZES = (512, 256, 128, 64, 32)
SS = 4  # supersample factor for smooth edges

INK = (15, 23, 42, 255)        # #0f172a
ACCENT = (59, 130, 246, 255)   # #3b82f6
PAPER = (248, 250, 252, 255)   # #f8fafc
MUTED = (148, 163, 184, 255)   # #94a3b8

BOLD_FONTS = (
    "C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)
REGULAR_FONTS = (
    "C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)


def _font(paths, size):
    for path in paths:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _draw_emblem(draw, ox, oy, size, ss):
    """Draw the ring + ascending bars (the 512 design) into a box, on an ss image."""
    f = (size * ss) / 512.0
    cx, cy, r = 256, 244, 150
    center = (ox * ss + cx * f, oy * ss + cy * f)
    rr = r * f
    draw.ellipse(
        [center[0] - rr, center[1] - rr, center[0] + rr, center[1] + rr],
        outline=ACCENT, width=max(1, round(26 * f)),
    )
    for dx, dy, w, h in ((168, 266, 44, 70), (234, 220, 44, 116), (300, 174, 44, 162)):
        x0 = ox * ss + dx * f
        y0 = oy * ss + dy * f
        draw.rounded_rectangle([x0, y0, x0 + w * f, y0 + h * f], radius=10 * f, fill=PAPER)


def render(size: int) -> Image.Image:
    canvas = size * SS
    scale = canvas / 512.0
    image = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle([0, 0, canvas, canvas], radius=112 * scale, fill=INK)
    _draw_emblem(draw, 0, 0, size, SS)
    return image.resize((size, size), Image.LANCZOS)


def render_banner(width: int = 1280, height: int = 640) -> Image.Image:
    ss = 2
    image = Image.new("RGBA", (width * ss, height * ss), INK)
    draw = ImageDraw.Draw(image)
    ebox, ex = 300, 120
    ey = (height - ebox) // 2
    _draw_emblem(draw, ex, ey, ebox, ss)

    title = _font(BOLD_FONTS, 64 * ss)
    subtitle = _font(REGULAR_FONTS, 28 * ss)
    tx = (ex + ebox + 64) * ss
    draw.text((tx, height / 2 * ss - 74 * ss), "Capital Observatory", font=title, fill=PAPER)
    draw.text(
        (tx, height / 2 * ss + 8 * ss),
        "Evidence-first capital disclosures  ·  read-only MCP",
        font=subtitle, fill=MUTED,
    )
    return image.resize((width, height), Image.LANCZOS)


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    for size in SIZES:
        render(size).save(ASSETS / f"icon-{size}.png")
    render_banner().save(ASSETS / "social-preview.png")
    print("wrote icon PNGs and assets/social-preview.png")


if __name__ == "__main__":
    main()
