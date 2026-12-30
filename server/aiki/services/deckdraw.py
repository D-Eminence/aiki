"""The boxes, lines, pictures and fitted text that every slide design is made of."""
from __future__ import annotations

import io
import re
from pathlib import Path

W, H = 960, 540   # points: 13.33 x 7.5 inches
FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
NAVY, INK, GREY, PALE, WHITE, MIST = "0B1F3A", "111827", "4B5563", "F3F6FA", "FFFFFF", "C7D2E3"


class DeckError(Exception):
    pass


def clean(v, n: int = 600) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:n]


def _fonts():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if "Deck" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("Deck", str(FONTS / "LiberationSans-Regular.ttf")))
        pdfmetrics.registerFont(TTFont("Deck-Bold", str(FONTS / "LiberationSans-Bold.ttf")))
    return pdfmetrics


def _wrap(text: str, width: float, size: float, bold: bool) -> list[str] | None:
    """The lines this text takes, or None when a single word is wider than the box."""
    m, font = _fonts(), "Deck-Bold" if bold else "Deck"
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if m.stringWidth(trial, font, size) <= width:
            line = trial
            continue
        if not line or m.stringWidth(word, font, size) > width:
            return None
        lines.append(line)
        line = word
    return lines + [line] if line else lines


def _lead(size: float) -> float:
    return size * 1.22


class Slide:
    def __init__(self, n: int, bg: str):
        self.n, self.bg, self.ops = n, bg, []

    def rect(self, x, y, w, h, fill, radius=0):
        self.ops.append(("rect", x, y, w, h, fill, radius))

    def line(self, x1, y1, x2, y2, color, width=1.5):
        self.ops.append(("line", x1, y1, x2, y2, color, width))

    def picture(self, x, y, w, h, data: bytes, *, round_=False, tint: str | None = None):
        """Fitted inside the box, never stretched. `round_` cuts a circle; `tint` repaints a see-through logo."""
        from PIL import Image, ImageChops, ImageDraw, ImageOps
        try:
            im = Image.open(io.BytesIO(data))
            im.load()
        except Exception:  # noqa: BLE001
            raise DeckError(f"Slide {self.n}: the picture could not be read") from None
        im = im.convert("RGBA")
        if round_:
            im = ImageOps.fit(im, (min(im.size), min(im.size)))
            mask = Image.new("L", im.size, 0)
            ImageDraw.Draw(mask).ellipse((0, 0, im.size[0] - 1, im.size[1] - 1), fill=255)
            im.putalpha(ImageChops.multiply(im.getchannel("A"), mask))
        if tint:
            flat = Image.new("RGBA", im.size, "#" + tint)
            flat.putalpha(im.getchannel("A"))
            im = flat
        im.thumbnail((int(w * 1.8) + 1, int(h * 1.8) + 1))   # twice the sharpness of a 1080p projector at this size, and quick to open
        out = io.BytesIO()
        if im.getchannel("A").getextrema()[0] >= 250:   # nothing see-through (a photo or a screen): a fraction of the size as JPEG
            im.convert("RGB").save(out, "JPEG", quality=86, optimize=True)
        else:
            im.save(out, "PNG", optimize=True)
        k = min(w / im.width, h / im.height)
        pw, ph = im.width * k, im.height * k
        self.ops.append(("image", x + (w - pw) / 2, y + (h - ph) / 2, pw, ph, out.getvalue()))

    def text(self, x, y, w, h, text: str, size: float, color: str, *, bold=False, least: float | None = None,
             align="left", what="text") -> float:
        """Draws one paragraph, smaller if it has to be, and returns the height it used."""
        if not text:
            return 0
        s, least = size, least or size * 0.72
        while s >= least - 0.01:
            lines = _wrap(text, w, s, bold)
            if lines is not None and len(lines) * _lead(s) <= h + 0.5:
                self.ops.append(("text", x, y, w, lines, text, s, color, bold, align))
                return len(lines) * _lead(s)
            s -= 1
        raise DeckError(f"Slide {self.n}: the {what} is too long to fit. Cut words or split the slide.")

    def points(self, x, y, w, h, items: list[str], size: float, color: str, dot: str, least=13.0, gap=12.0):
        s = size
        while s >= least:
            wrapped = [_wrap(t, w - 22, s, False) for t in items]
            if all(wrapped) and sum(len(a) * _lead(s) for a in wrapped) + gap * (len(items) - 1) <= h:
                for t, lines in zip(items, wrapped):
                    self.rect(x, y + _lead(s) / 2 - 4, 8, 8, dot, 4)
                    self.ops.append(("text", x + 22, y, w - 22, lines, t, s, color, False, "left"))
                    y += len(lines) * _lead(s) + gap
                return
            s -= 1
        raise DeckError(f"Slide {self.n}: too many words in the points. Cut words or split the slide.")


def listed(v, n: int, what: str, slide: int) -> list:
    v = [x for x in (v if isinstance(v, list) else []) if x]
    if len(v) > n:
        raise DeckError(f"Slide {slide}: at most {n} {what}")
    return v
