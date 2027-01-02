"""Pitch decks made from the chat: one set of slides, saved as an editable PowerPoint and as a PDF to upload.

Both files are drawn from the same boxes. Lines are wrapped and sizes chosen here, with Liberation Sans, which has the
same widths as Arial and carries the Naira sign, so text that does not fit is refused instead of spilling off a slide.
"""
from __future__ import annotations

import io
import json
import re

from ..db import session_scope
from ..models import User, Workspace
from . import decklayouts as L
from . import files as F
from . import store
from .deckdraw import GREY, H, INK, MIST, NAVY, PALE, W, WHITE, DeckError, Slide, _fonts, _lead, clean, listed

ACCENT = "1C7ED6"
LAYOUTS = ("cover", "points", "stats", "steps", "columns", "closing", *L.NAMES)
PICTURES = ("cover", "points", "closing")
MAX_SLIDES = 20


def _layout(n: int, total: int, spec: dict, deck: dict, pictures: dict) -> Slide:
    kind = spec.get("layout") if spec.get("layout") in LAYOUTS else "points"
    dark = kind in ("cover", "closing") or kind in L.DARK
    s = Slide(n, NAVY if dark else WHITE)
    accent, ink, soft = deck["accent"], WHITE if dark else INK, MIST if dark else GREY
    title, lead, kicker = clean(spec.get("title"), 160), clean(spec.get("text")), clean(spec.get("kicker"), 70)
    if not title:
        raise DeckError(f"Slide {n} needs a title")
    points = [clean(p, 260) for p in listed(spec.get("points"), 6, "points", n)]
    image = clean(spec.get("image"), 200) if kind not in L.NAMES else ""
    if image:
        if kind not in PICTURES:
            raise DeckError(f"Slide {n}: pictures go on cover, points and closing slides")
        data = pictures.get(image.lower())
        if data is None:
            raise DeckError(f"Slide {n}: there is no picture called “{image}” in Files")
    wide = 470 if image else 864

    if kind == "cover":
        _cover(s, spec, deck, pictures, title, lead, kicker, image)
        return s

    if kicker:
        s.text(48, 38, 864, 18, kicker.upper(), 13, accent, bold=True, least=11, what="small heading")
    y = 62
    y += s.text(48, y, 864, 80, title, 32, ink, bold=True, least=22, what="title") + 10
    if lead:
        y += s.text(48, y, wide, 66, lead, 17, soft, least=13, what="text") + 8
    under = y + 6   # just below whatever heading and text there is
    y = max(y + 16, 180)
    bottom = 482

    if kind in L.NAMES:
        g = L.Grid(s, pictures)
        fn = getattr(L, kind)
        fn(g, spec, y, accent) if kind in ("screens", "flow", "market", "compare", "team", "ask") else fn(g, spec, y)
        _footer(s, deck, n, soft, dark, logo_only=bool(spec.get("footnote") or spec.get("banner") or kind == "market"))
        return s

    if kind in ("points", "closing"):
        if points:
            s.points(48, y, wide, bottom - y, points, 20, ink, accent)
        if image:
            s.picture(548, y, 364, bottom - y, pictures[image.lower()])
    elif kind == "stats":
        stats = listed(spec.get("stats"), 4, "figures", n)
        if not stats:
            raise DeckError(f"Slide {n}: a stats slide needs figures")
        cw = (864 - 16 * (len(stats) - 1)) / len(stats)
        rich = bool(spec.get("timeline"))
        if rich:   # the dated points below start at 330, so the cards take the room between
            y = under if lead else min(y, 132)
        ch = 306 - y if rich else 190 if points else min(bottom - y, 220)
        for i, st in enumerate(stats):
            x = 48 + i * (cw + 16)
            s.rect(x, y, cw, ch, PALE, 10)
            tone = (accent, "0F9D8A", INK, "D97706")[i] if rich else accent
            s.text(x + 18, y + 22, cw - 36, 60, clean((st or {}).get("value"), 24), 44, tone, bold=True, least=22, what="figure")
            s.text(x + 18, y + 92, cw - 36, ch - 104, clean((st or {}).get("label"), 180), 15, GREY, least=11, what="figure's label")
        if rich:
            g = L.Grid(s, pictures)
            L.milestones(g, spec)
            L.footnote(g, spec)
        elif points:
            s.points(48, y + ch + 22, 864, bottom - y - ch - 22, points, 17, ink, accent, least=12, gap=8)
    elif kind == "steps":
        steps = listed(spec.get("steps"), 5, "steps", n)
        if not steps:
            raise DeckError(f"Slide {n}: a steps slide needs steps")
        cw = (864 - 14 * (len(steps) - 1)) / len(steps)
        bottom = min(bottom, y + 260)   # short cards look better than tall empty ones
        for i, st in enumerate(steps):
            x = 48 + i * (cw + 14)
            s.rect(x, y, cw, bottom - y, PALE, 10)
            s.rect(x + 16, y + 18, 34, 34, accent, 17)
            s.text(x + 16, y + 26, 34, 20, str(i + 1), 16, WHITE, bold=True, align="center")
            used = s.text(x + 16, y + 70, cw - 32, 66, clean((st or {}).get("title"), 70), 18, INK, bold=True, least=12, what="step title")
            s.text(x + 16, y + 82 + used, cw - 32, bottom - y - 96 - used, clean((st or {}).get("text"), 240), 14, GREY, least=11, what="step")
    else:
        cols = listed(spec.get("columns"), 3, "columns", n)
        if len(cols) < 2:
            raise DeckError(f"Slide {n}: a columns slide needs two or three columns")
        cw = (864 - 16 * (len(cols) - 1)) / len(cols)
        for i, c in enumerate(cols):
            x = 48 + i * (cw + 16)
            s.rect(x, y, cw, bottom - y, PALE, 10)
            used = s.text(x + 18, y + 18, cw - 36, 46, clean((c or {}).get("title"), 80), 18, INK, bold=True, least=13, what="column title")
            items = [clean(p, 200) for p in listed((c or {}).get("points"), 5, "points in a column", n)]
            if items:
                s.points(x + 18, y + 34 + used, cw - 36, bottom - y - 48 - used, items, 15, GREY, accent, least=11, gap=9)

    foot = deck["contact"] if kind == "closing" and deck["contact"] else None
    _footer(s, deck, n, soft, dark, text=foot, logo_only=bool(spec.get("timeline")))
    return s


def _footer(s: Slide, deck: dict, n: int, soft: str, dark: bool, *, text: str | None = None, logo_only=False):
    """The logo when there is one, else the organisation's name, and the slide number."""
    if deck["logo"] and not text:
        s.picture(48, 515, 56, 16, deck["logo"], tint=None if dark else "94A3B8")
    elif not logo_only and (text or deck["organisation"]):
        s.text(48, 504, 760, 18, text or deck["organisation"], 12, soft, least=10, what="footer")
    s.text(852, 510, 60, 18, str(n), 11, soft, align="right")


def _cover(s: Slide, spec: dict, deck: dict, pictures: dict, title: str, lead: str, kicker: str, image: str):
    g, accent = L.Grid(s, pictures), deck["accent"]
    panel = spec.get("panel") if isinstance(spec.get("panel"), dict) else {}
    wide = 690 if image or panel else 1150
    if deck["logo"]:
        s.picture(54, 46, 141, 42, deck["logo"])
    elif deck["organisation"]:
        g.text(64, 58, 800, 34, deck["organisation"], 18, WHITE, bold=True, what="organisation name")
    g.text(72, 146, wide, 270, title, 38 if image or panel else 46, WHITE, bold=True, least=24, what="title")
    g.text(72, 428, min(wide, 660), 84, lead, 18, WHITE if image or panel else MIST, least=12, what="text")
    g.text(72, 516, wide, 34, spec.get("tagline"), 19, L.SKY, bold=True, least=13, what="tagline")
    foot = [x for x in (clean(spec.get("site"), 90), kicker) if x]
    if deck["logo"] and deck["organisation"]:
        g.text(72, 646, 690, 24, deck["organisation"], 13, WHITE, bold=True)
    g.text(72, 672, 690, 24, "  |  ".join(foot), 12, MIST, least=9, what="line under the cover")
    if image:
        if panel:
            g.picture(800, 54, 416, 290, image)
        else:
            s.picture(548, 90, 364, 360, pictures[image.lower()])
    if not panel:
        return
    y0 = 374 if image else 120
    if spec.get("paper"):
        g.picture(766, y0 + 26, 160, 200, spec["paper"])
        g.line(925, y0 + 130, 950, y0 + 130, accent, 3)
    g.box(950, y0, 266, 316, WHITE, 16)
    g.text(970, y0 + 18, 228, 28, panel.get("title"), 16, INK, bold=True)
    g.text(970, y0 + 46, 228, 22, panel.get("note"), 11, L.FAINT, least=9)
    for i, it in enumerate(listed(panel.get("items"), 3, "panel items", s.n)):
        it, y = it if isinstance(it, dict) else {}, y0 + 78 + i * 76
        g.box(962, y, 242, 66, PALE, 10)
        g.tick(972, y + 19, 28)
        g.text(1010, y + 13, 188, 24, it.get("title"), 13.5, INK, bold=True, least=10)
        g.text(1010, y + 39, 188, 22, it.get("text"), 11, GREY, least=9)


def _pptx(slides: list[Slide], title: str) -> bytes:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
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
            elif op[0] == "line":
                _, x1, y1, x2, y2, color, width = op
                ln = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Pt(x1), Pt(y1), Pt(x2), Pt(y2))
                ln.line.color.rgb = RGBColor.from_string(color)
                ln.line.width = Pt(width)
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
            elif op[0] == "line":
                _, x1, y1, x2, y2, color, width = op
                c.setStrokeColor(HexColor("#" + color))
                c.setLineWidth(width)
                c.setLineCap(1)
                c.line(x1, H - y1, x2, H - y2)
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
            "organisation": clean(spec.get("organisation"), 90), "contact": clean(spec.get("contact"), 120), "logo": None}
    if spec.get("logo"):
        deck["logo"] = (pictures or {}).get(clean(spec["logo"], 200).lower())
        if deck["logo"] is None:
            raise DeckError(f"There is no picture called “{clean(spec['logo'], 200)}” in Files")
    made = [_layout(i + 1, len(slides), sl, deck, pictures or {}) for i, sl in enumerate(slides)]
    title = clean(spec.get("name"), 120) or "Pitch deck"
    return _pptx(made, title), _pdf(made, title), len(made)


def merge(base: dict, inp: dict) -> dict:
    """A saved design with the changes for one call. Only the named fields of a slide are replaced."""
    if not isinstance(base, dict) or not isinstance(base.get("slides"), list):
        raise DeckError("That saved design has no slides")
    out = {**base, **{k: v for k, v in inp.items() if k not in ("base", "changes", "slides", "drop") and v}}
    slides = [dict(s) for s in base["slides"] if isinstance(s, dict)]
    for change in inp.get("changes") or []:
        try:
            n = int(change["slide"])
            assert 1 <= n <= len(slides)
        except (KeyError, TypeError, ValueError, AssertionError):
            raise DeckError(f"Each change needs a slide number from 1 to {len(slides)}") from None
        slides[n - 1].update({k: v for k, v in change.items() if k != "slide"})
    drop = {n for n in inp.get("drop") or [] if isinstance(n, int)}
    out.pop("drop", None)
    out["slides"] = [s for i, s in enumerate(slides, 1) if i not in drop]
    return out


def wanted(spec) -> set[str]:
    """Every picture a design names, wherever it sits."""
    found = set()
    if isinstance(spec, dict):
        for k, v in spec.items():
            if k in ("image", "logo", "paper") and isinstance(v, str) and v:
                found.add(clean(v, 200).lower())
            else:
                found |= wanted(v)
    elif isinstance(spec, list):
        for v in spec:
            found |= wanted(v)
    return found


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
    "image": {"type": "string", "description": "Exact name of a picture in Files (cover, points, closing, hub, flow)"},
    "footnote": {"type": "string", "description": "Sources, in small type"},
    "tagline": T, "site": T, "paper": {"type": "string", "description": "cover: a second picture beside the panel"},
    "panel": {"type": "object", "description": "cover: a white card {title, note, items:[{title,text}] up to 3}"},
    "chain": {"type": "array", "items": {"type": "object"}, "description": "problem: 2-3 places the history is stuck {title,text}"},
    "callout": {"type": "object", "description": "problem: {title,text} dark box after the chain"}, "heading": T,
    "groups": {"type": "array", "items": {"type": "object"}, "description": "problem: up to 2 boxes {title, stats:[{value,label}] up to 3, note}"},
    "chips": {"type": "array", "items": T, "description": "problem: up to 3 short consequences"},
    "before": {"type": "object", "description": "hub: {title, items:[{title,text}] up to 3, note}"},
    "left": {"type": "array", "items": T}, "right": {"type": "array", "items": T}, "center": T, "note": T,
    "timeline": {"type": "array", "items": {"type": "object"}, "description": "hub and stats: dated points {when,text}"},
    "timeline_title": T, "timeline_text": T, "caption_title": T, "caption": T,
    "banner": {"description": "flow and compare: a line of text. ask: {text, contact, site}"},
    "rings": {"type": "array", "items": {"type": "object"}, "description": "market: 3 {tag, name, label, value, text}, largest first"},
    "items": {"type": "array", "items": {"type": "object"}, "description": "market: up to 3 ways of earning {title,text}"},
    "table": {"type": "object", "description": "compare: {head:[up to 4], rows:[[cells]]}; the last column is yours"},
    "members": {"type": "array", "items": {"type": "object"}, "description": "team: up to 5 {name, role, about, image}; the lead first"},
    "needs": {"type": "array", "items": {"type": "object"}, "description": "ask: up to 4 {title,text}"},
    "plan": {"type": "object", "description": "ask: {title, items:[up to 4 goals], note}"},
}, ("layout", "title"))
TOOLS = [{
    "name": "make_deck",
    "description": "Design a slide deck and save it to Files as an editable PowerPoint and a PDF. Use it whenever a deck or pitch deck is asked for. "
                   "Every figure and claim must come from saved answers, files or what the person said.",
    "input_schema": _schema({
        "base": {"type": "string", "description": "A saved deck design in Files (a .json file). Its slides are used as they are, except for what you put in 'changes'"},
        "changes": {"type": "array", "items": {"type": "object"}, "description": "With base: [{slide: number, ...only the fields that differ}]"},
        "drop": {"type": "array", "items": {"type": "integer"}, "description": "With base: slide numbers to leave out, when the call allows fewer slides"},
        "logo": {"type": "string", "description": "Name of the logo picture in Files, white on see-through"},
        "name": {"type": "string", "description": "File name without an ending, e.g. 'Acme deck for NVIDIA'"},
        "organisation": T, "contact": {"type": "string", "description": "Email and website for the last slide"},
        "accent": {"type": "string", "description": "Brand colour as 6 hex digits"},
        "max_slides": {"type": "integer", "description": "The call's limit; 10 if it sets none"},
        "slides": {"type": "array", "items": SLIDE},
    }, ("name",)),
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
        files = {str(e.data.get("name", "")).lower(): e for e in store.entities_for(db, ws.id, "file", user.id, rank)}
        if inp.get("base"):
            row = files.get(clean(inp["base"], 200).lower())
            got = F.read_bytes(db, ws.id, row.id) if row else None
            if not got:
                return {"error": f"There is no saved deck design called “{clean(inp['base'], 200)}” in Files"}
            try:
                inp = merge(json.loads(got[0].decode("utf-8")), inp)
            except (ValueError, DeckError) as e:
                return {"error": str(e) if isinstance(e, DeckError) else "That saved design is not readable"}
        pictures = {}
        for nm in wanted(inp):
            row = files.get(nm)
            if row and row.data.get("kind") == "image":
                got = F.read_bytes(db, ws.id, row.id)
                if got:
                    pictures[nm] = got[0]
        try:
            pptx, pdf, count = render(inp, pictures)
        except DeckError as e:
            return {"error": str(e)}
        base = re.sub(r"[^\w .-]+", " ", clean(inp.get("name"), 90)).strip(" .") or "Pitch deck"
        made = [F.create_file(db, ws, user, f"{base}.{ext}", data, by=ctx.helper_id) for ext, data in (("pptx", pptx), ("pdf", pdf))]
        store.log_activity(db, ws, f"Made the deck “{base}” and saved it to Files", ctx.helper_id, user.id)
        ctx.refs["fileId"] = made[1].id
        ctx.blocks.append({"type": "chips", "items": [{"label": "Open " + e.data["name"], "kind": "go", "href": "#/files/open/" + e.id} for e in made]})
        return {"saved": [e.data["name"] for e in made], "slides": count,
                "note": "Saved in Files, private to this person. Nothing was uploaded or sent anywhere."}
