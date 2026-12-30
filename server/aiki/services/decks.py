"""Pitch decks made from the chat: one set of slides, saved as an editable PowerPoint and as a PDF to upload.

Both files are drawn from the same boxes. Lines are wrapped and sizes chosen here, with Liberation Sans, which has the
same widths as Arial and carries the Naira sign, so text that does not fit is refused instead of spilling off a slide.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

from ..db import session_scope
from ..models import User, Workspace
from . import files as F
from . import store

W, H = 960, 540   # points: 13.33 x 7.5 inches
FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
NAVY, INK, GREY, PALE, WHITE, MIST = "0B1F3A", "111827", "4B5563", "F3F6FA", "FFFFFF", "C7D2E3"
ACCENT = "1C7ED6"
LAYOUTS = ("cover", "points", "stats", "steps", "columns", "closing")
PICTURES = ("cover", "points", "closing")
MAX_SLIDES = 20


class DeckError(Exception):
    pass


def _s(v, n: int = 600) -> str:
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

    def picture(self, x, y, w, h, data: bytes):
        """Fitted inside the box, never stretched."""
        from PIL import Image
        try:
            im = Image.open(io.BytesIO(data))
            im.load()
        except Exception:  # noqa: BLE001
            raise DeckError(f"Slide {self.n}: the picture could not be read") from None
        im.thumbnail((1600, 1600))
        out = io.BytesIO()
        im.convert("RGBA").save(out, "PNG")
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


def _list(v, n: int, what: str, slide: int) -> list:
    v = [x for x in (v if isinstance(v, list) else []) if x]
    if len(v) > n:
        raise DeckError(f"Slide {slide}: at most {n} {what}")
    return v


def _layout(n: int, total: int, spec: dict, deck: dict, pictures: dict) -> Slide:
    kind = spec.get("layout") if spec.get("layout") in LAYOUTS else "points"
    dark = kind in ("cover", "closing")
    s = Slide(n, NAVY if dark else WHITE)
    accent, ink, soft = deck["accent"], WHITE if dark else INK, MIST if dark else GREY
    title, lead, kicker = _s(spec.get("title"), 160), _s(spec.get("text")), _s(spec.get("kicker"), 70)
    if not title:
        raise DeckError(f"Slide {n} needs a title")
    points = [_s(p, 260) for p in _list(spec.get("points"), 6, "points", n)]
    image = _s(spec.get("image"), 200)
    if image:
        if kind not in PICTURES:
            raise DeckError(f"Slide {n}: pictures go on cover, points and closing slides")
        data = pictures.get(image.lower())
        if data is None:
            raise DeckError(f"Slide {n}: there is no picture called “{image}” in Files")
    wide = 470 if image else 864

    if kind == "cover":
        if deck["organisation"]:
            s.text(48, 44, 600, 26, deck["organisation"], 18, WHITE, bold=True, what="organisation name")
        y = 130
        y += s.text(48, y, wide, 210, title, 46, WHITE, bold=True, least=28, what="title") + 20
        if lead:
            s.text(48, y, wide, 440 - y, lead, 20, MIST, least=14, what="text")
        if kicker:
            s.rect(48, 462, 48, 4, accent)
            s.text(48, 478, 700, 22, kicker, 15, MIST, what="line under the cover")
        if image:
            s.picture(548, 90, 364, 360, pictures[image.lower()])
        return s

    if kicker:
        s.text(48, 38, 864, 18, kicker.upper(), 13, accent, bold=True, least=11, what="small heading")
    y = 62
    y += s.text(48, y, 864, 80, title, 32, ink, bold=True, least=22, what="title") + 10
    if lead:
        y += s.text(48, y, wide, 66, lead, 17, soft, least=13, what="text") + 8
    y = max(y + 16, 180)
    bottom = 482

    if kind in ("points", "closing"):
        if points:
            s.points(48, y, wide, bottom - y, points, 20, ink, accent)
        if image:
            s.picture(548, y, 364, bottom - y, pictures[image.lower()])
    elif kind == "stats":
        stats = _list(spec.get("stats"), 4, "figures", n)
        if not stats:
            raise DeckError(f"Slide {n}: a stats slide needs figures")
        cw = (864 - 16 * (len(stats) - 1)) / len(stats)
        ch = 190 if points else min(bottom - y, 220)
        for i, st in enumerate(stats):
            x = 48 + i * (cw + 16)
            s.rect(x, y, cw, ch, PALE, 10)
            s.text(x + 18, y + 22, cw - 36, 60, _s((st or {}).get("value"), 24), 44, accent, bold=True, least=22, what="figure")
            s.text(x + 18, y + 92, cw - 36, ch - 104, _s((st or {}).get("label"), 180), 15, GREY, least=11, what="figure's label")
        if points:
            s.points(48, y + ch + 22, 864, bottom - y - ch - 22, points, 17, ink, accent, least=12, gap=8)
    elif kind == "steps":
        steps = _list(spec.get("steps"), 5, "steps", n)
        if not steps:
            raise DeckError(f"Slide {n}: a steps slide needs steps")
        cw = (864 - 14 * (len(steps) - 1)) / len(steps)
        bottom = min(bottom, y + 260)   # short cards look better than tall empty ones
        for i, st in enumerate(steps):
            x = 48 + i * (cw + 14)
            s.rect(x, y, cw, bottom - y, PALE, 10)
            s.rect(x + 16, y + 18, 34, 34, accent, 17)
            s.text(x + 16, y + 26, 34, 20, str(i + 1), 16, WHITE, bold=True, align="center")
            used = s.text(x + 16, y + 70, cw - 32, 66, _s((st or {}).get("title"), 70), 18, INK, bold=True, least=12, what="step title")
            s.text(x + 16, y + 82 + used, cw - 32, bottom - y - 96 - used, _s((st or {}).get("text"), 240), 14, GREY, least=11, what="step")
    else:
        cols = _list(spec.get("columns"), 3, "columns", n)
        if len(cols) < 2:
            raise DeckError(f"Slide {n}: a columns slide needs two or three columns")
        cw = (864 - 16 * (len(cols) - 1)) / len(cols)
        for i, c in enumerate(cols):
            x = 48 + i * (cw + 16)
            s.rect(x, y, cw, bottom - y, PALE, 10)
            used = s.text(x + 18, y + 18, cw - 36, 46, _s((c or {}).get("title"), 80), 18, INK, bold=True, least=13, what="column title")
            items = [_s(p, 200) for p in _list((c or {}).get("points"), 5, "points in a column", n)]
            if items:
                s.points(x + 18, y + 34 + used, cw - 36, bottom - y - 48 - used, items, 15, GREY, accent, least=11, gap=9)

    foot = deck["contact"] if kind == "closing" and deck["contact"] else deck["organisation"]
    if foot:
        s.text(48, 504, 760, 18, foot, 12, soft, least=10, what="footer")
    s.text(852, 504, 60, 18, str(n), 12, soft, align="right")
    return s


def _pptx(slides: list[Slide], title: str) -> bytes:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Pt

    p = Presentation()
    p.slide_width, p.slide_height = Pt(W), Pt(H)
    p.core_properties.title, p.core_properties.author = title[:250], "Aiki"
    for s in slides:
        sl = p.slides.add_slide(p.slide_layouts[5])   # "Title Only": the title stays a real title
        sl.background.fill.solid()
        sl.background.fill.fore_color.rgb = RGBColor.from_string(s.bg)
        holder = sl.shapes.title
        titled = False
        for op in s.ops:
            if op[0] == "rect":
                _, x, y, w, h, fill, radius = op
                sh = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE, Pt(x), Pt(y), Pt(w), Pt(h))
                if radius:
                    sh.adjustments[0] = min(0.5, radius / min(w, h))
                sh.fill.solid()
                sh.fill.fore_color.rgb = RGBColor.from_string(fill)
                sh.line.fill.background()
                sh.shadow.inherit = False
            elif op[0] == "image":
                _, x, y, w, h, data = op
                sl.shapes.add_picture(io.BytesIO(data), Pt(x), Pt(y), Pt(w), Pt(h))
            else:
                _, x, y, w, lines, text, size, color, bold, align = op
                box = (Pt(x), Pt(y), Pt(w + 4), Pt(len(lines) * _lead(size) + 4))
                if not titled and bold and size >= 22:
                    sh, titled = holder, True
                    sh.left, sh.top, sh.width, sh.height = box
                else:
                    sh = sl.shapes.add_textbox(*box)
                tf = sh.text_frame
                tf.word_wrap = True
                tf.auto_size = None
                tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
                tf.vertical_anchor = 1   # top
                para = tf.paragraphs[0]
                para.line_spacing = Pt(_lead(size))
                para.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}[align]
                run = para.add_run()
                run.text = text
                run.font.name, run.font.size, run.font.bold = "Arial", Pt(size), bold
                run.font.color.rgb = RGBColor.from_string(color)
    out = io.BytesIO()
    p.save(out)
    return out.getvalue()


def _pdf(slides: list[Slide], title: str) -> bytes:
    from reportlab.lib.colors import HexColor
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=(W, H))
    c.setTitle(title[:250])
    for s in slides:
        c.setFillColor(HexColor("#" + s.bg))
        c.rect(0, 0, W, H, stroke=0, fill=1)
        for op in s.ops:
            if op[0] == "rect":
                _, x, y, w, h, fill, radius = op
                c.setFillColor(HexColor("#" + fill))
                c.roundRect(x, H - y - h, w, h, radius, stroke=0, fill=1)
            elif op[0] == "image":
                _, x, y, w, h, data = op
                c.drawImage(ImageReader(io.BytesIO(data)), x, H - y - h, w, h, mask="auto")
            else:
                _, x, y, w, lines, _text, size, color, bold, align = op
                c.setFillColor(HexColor("#" + color))
                c.setFont("Deck-Bold" if bold else "Deck", size)
                for i, line in enumerate(lines):
                    base = H - (y + size * 0.95 + i * _lead(size))
                    if align == "center":
                        c.drawCentredString(x + w / 2, base, line)
                    elif align == "right":
                        c.drawRightString(x + w, base, line)
                    else:
                        c.drawString(x, base, line)
        c.showPage()
    c.save()
    return out.getvalue()


def render(spec: dict, pictures: dict[str, bytes] | None = None) -> tuple[bytes, bytes, int]:
    """(pptx, pdf, number of slides). `pictures` maps a lower-case file name to its bytes."""
    slides = [x for x in (spec.get("slides") or []) if isinstance(x, dict)]
    try:
        limit = max(1, min(int(spec.get("max_slides") or 10), MAX_SLIDES))
    except (TypeError, ValueError):
        limit = 10
    if not slides:
        raise DeckError("A deck needs slides")
    if len(slides) > limit:
        raise DeckError(f"That is {len(slides)} slides and the limit is {limit}. Merge some.")
    accent = str(spec.get("accent") or "").lstrip("#").upper()
    deck = {"accent": accent if re.fullmatch(r"[0-9A-F]{6}", accent) else ACCENT,
            "organisation": _s(spec.get("organisation"), 90), "contact": _s(spec.get("contact"), 120)}
    made = [_layout(i + 1, len(slides), sl, deck, pictures or {}) for i, sl in enumerate(slides)]
    title = _s(spec.get("name"), 120) or "Pitch deck"
    return _pptx(made, title), _pdf(made, title), len(made)


# --------------------------------------------------------------------------- the chat tool
def _schema(props: dict, req: tuple = ()) -> dict:
    return {"type": "object", "properties": props, "required": list(req)}


T = {"type": "string"}
SLIDE = _schema({
    "layout": {"type": "string", "enum": list(LAYOUTS)}, "kicker": {"type": "string", "description": "Small line above the title; on the cover, what the deck is for"},
    "title": T, "text": {"type": "string", "description": "One or two sentences under the title"},
    "points": {"type": "array", "items": T, "description": "points and closing: up to 6; also under stats"},
    "stats": {"type": "array", "items": _schema({"value": T, "label": T}, ("value", "label")), "description": "stats: up to 4 big figures"},
    "steps": {"type": "array", "items": _schema({"title": T, "text": T}, ("title",)), "description": "steps: up to 5, in order"},
    "columns": {"type": "array", "items": _schema({"title": T, "points": {"type": "array", "items": T}}, ("title",)), "description": "columns: 2 or 3"},
    "image": {"type": "string", "description": "Exact name of a picture in Files; cover, points and closing only"},
}, ("layout", "title"))
TOOLS = [{
    "name": "make_deck",
    "description": "Design a slide deck and save it to Files as an editable PowerPoint and a PDF. Use it whenever a deck or pitch deck is asked for. "
                   "Every figure and claim must come from saved answers, files or what the person said.",
    "input_schema": _schema({
        "name": {"type": "string", "description": "File name without an ending, e.g. 'Acme deck for NVIDIA'"},
        "organisation": T, "contact": {"type": "string", "description": "Email and website for the last slide"},
        "accent": {"type": "string", "description": "Brand colour as 6 hex digits"},
        "max_slides": {"type": "integer", "description": "The call's limit; 10 if it sets none"},
        "slides": {"type": "array", "items": SLIDE},
    }, ("name", "slides")),
}]
NAMES = {t["name"] for t in TOOLS}
LABELS = {"make_deck": "Made a slide deck"}


def run(name: str, inp: dict, ctx) -> dict:
    with session_scope() as db:
        ws, user = db.get(Workspace, ctx.ws_id), db.get(User, ctx.user_id)
        role = store.role_of(db, ws.id, user.id) if ws and user else None
        rank = store.ROLE_RANK.get(role or "", -1)
        if rank < store.ROLE_RANK["member"]:
            return {"error": "You need to be a member of this workspace to do that"}
        wanted = {_s(s.get("image"), 200).lower() for s in (inp.get("slides") or []) if isinstance(s, dict) and s.get("image")}
        pictures = {}
        if wanted:
            for e in store.entities_for(db, ws.id, "file", user.id, rank):
                nm = str(e.data.get("name", "")).lower()
                if nm in wanted and e.data.get("kind") == "image":
                    got = F.read_bytes(db, ws.id, e.id)
                    if got:
                        pictures[nm] = got[0]
        try:
            pptx, pdf, count = render(inp, pictures)
        except DeckError as e:
            return {"error": str(e)}
        base = re.sub(r"[^\w .-]+", " ", _s(inp.get("name"), 90)).strip(" .") or "Pitch deck"
        made = [F.create_file(db, ws, user, f"{base}.{ext}", data, by=ctx.helper_id) for ext, data in (("pptx", pptx), ("pdf", pdf))]
        store.log_activity(db, ws, f"Made the deck “{base}” and saved it to Files", ctx.helper_id, user.id)
        ctx.refs["fileId"] = made[1].id
        ctx.blocks.append({"type": "chips", "items": [{"label": "Open " + e.data["name"], "kind": "go", "href": "#/files/open/" + e.id} for e in made]})
        return {"saved": [e.data["name"] for e in made], "slides": count,
                "note": "Saved in Files, private to this person. Nothing was uploaded or sent anywhere."}
