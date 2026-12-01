"""Render a 1080x1920 story or feed card. Needs Pillow, which the POS already uses."""

from __future__ import annotations

from pathlib import Path

from .content import Piece

W, H = 1080, 1920
BG = (12, 16, 28)
GOLD = (212, 192, 140)
INK = (244, 240, 230)
MUTED = (168, 164, 150)

_FONTS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)


def _wrap(draw, text: str, font, width: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        trial = f"{current} {word}"
        if draw.textlength(trial, font=font) <= width:
            current = trial
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def render_card(piece: Piece, path: Path) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    bold = ImageFont.truetype(_FONTS[0], 72)
    body = ImageFont.truetype(_FONTS[0], 54)
    small = ImageFont.truetype(_FONTS[1], 32)
    image = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(image)
    draw.text((80, 160), "POLAR", font=bold, fill=GOLD)
    draw.text((80, 250), "LOUNGE  ·  CAUSEWAY BAY", font=small, fill=MUTED)

    y = 520
    for line in piece.card_lines:
        for wrapped in _wrap(draw, line, body, W - 160):
            draw.text((80, y), wrapped, font=body, fill=INK)
            y += 78
            if y > H - 360:
                break
        if y > H - 360:
            break

    draw.text((80, H - 220), "16/F, L Square, Lockhart Road", font=small, fill=GOLD)
    draw.text((80, H - 160), "Daily 2pm-2am", font=small, fill=MUTED)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "JPEG", quality=86, optimize=True)
    return path
