"""The richer slide designs: pictures, diagrams, team cards, market rings and tables.

Coordinates are on a 1280 x 720 grid and drawn at three quarters of that, in points. Type sizes are in points.
"""
from __future__ import annotations

from .deckdraw import GREY, INK, MIST, NAVY, PALE, WHITE, DeckError, Slide, clean, listed

TEAL, ORANGE, SKY, LINE, FAINT, CARD = "0F9D8A", "D97706", "8FC5F5", "D5DDE9", "64748B", "1B3358"
TINT, SAND, SANDINK, FOLDER, TAB = "E6F1FC", "FDF1E1", "9A5B00", "FCE3AE", "F2C879"
K = 0.75


class Grid:
    """A slide addressed in grid units."""

    def __init__(self, slide: Slide, pictures: dict):
        self.s, self.pictures, self.n = slide, pictures, slide.n

    def box(self, x, y, w, h, fill, r=0):
        self.s.rect(x * K, y * K, w * K, h * K, fill, r * K)

    def dot(self, x, y, d, fill):
        self.s.rect(x * K, y * K, d * K, d * K, fill, d * K / 2)

    def text(self, x, y, w, h, value, size, color, **kw):
        if "least" in kw and kw["least"] is None:
            kw.pop("least")
        kw.setdefault("least", max(8, size * 0.72))
        return self.s.text(x * K, y * K, w * K, h * K, clean(value), size, color, **kw) / K

    def line(self, x1, y1, x2, y2, color, width=1.5):
        self.s.line(x1 * K, y1 * K, x2 * K, y2 * K, color, width)

    def tick(self, x, y, d, fill=TEAL):
        self.dot(x, y, d, fill)
        self.line(x + d * .27, y + d * .52, x + d * .43, y + d * .68, WHITE, 1.8)
        self.line(x + d * .43, y + d * .68, x + d * .75, y + d * .35, WHITE, 1.8)

    def number(self, x, y, d, n, fill):
        self.dot(x, y, d, fill)
        self.text(x, y + d / 2 - 10, d, 22, str(n), 15, WHITE, bold=True, align="center")

    def data(self, name: str) -> bytes:
        got = self.pictures.get(clean(name).lower())
        if got is None:
            raise DeckError(f"Slide {self.n}: there is no picture called “{name}” in Files")
        return got

    def picture(self, x, y, w, h, name, round_=False):
        self.s.picture(x * K, y * K, w * K, h * K, self.data(name), round_=round_)


def _d(v) -> dict:
    return v if isinstance(v, dict) else {}


def _items(g: Grid, spec: dict, key: str, most: int, least: int = 0) -> list:
    got = listed(spec.get(key), most, key, g.n)
    if len(got) < least:
        raise DeckError(f"Slide {g.n}: this layout needs “{key}”")
    return got


def footnote(g: Grid, spec: dict, color=FAINT):
    if spec.get("footnote"):
        g.text(64, 662, 1150, 22, spec["footnote"], 9, color, what="footnote")


def banner(g: Grid, x, y, w, h, value, fill=NAVY, size=14):
    if value:
        g.box(x, y, w, h, fill, 14)
        g.text(x + 24, y + h / 2 - size, w - 48, h / 2 + size - 4, value, size, WHITE, bold=True, what="banner")


def problem(g: Grid, spec: dict, top: float):
    chain = _items(g, spec, "chain", 3, 2)
    for i, c in enumerate(chain):
        x = 64 + i * 224
        g.box(x, 164, 90, 28, TAB, 8)
        g.box(x, 180, 208, 100, FOLDER, 10)
        g.text(x + 18, 200, 180, 30, _d(c).get("title"), 17, INK, bold=True)
        g.text(x + 18, 240, 180, 24, _d(c).get("text"), 12, GREY)
    if spec.get("callout"):
        c = _d(spec["callout"])
        end = 64 + len(chain) * 224 - 16
        g.line(end, 230, 818, 230, "B6C2D6", 2)
        g.dot(end + (818 - end) / 2 - 17, 213, 34, ORANGE)
        g.box(818, 164, 398, 116, NAVY, 16)
        g.text(842, 178, 356, 22, c.get("title"), 13, SKY, bold=True)
        g.text(842, 208, 356, 62, c.get("text"), 18, WHITE, bold=True, what="callout")
    if spec.get("heading"):
        g.text(64, 302, 800, 30, spec["heading"], 18, INK, bold=True)
    groups = _items(g, spec, "groups", 2)
    for i, gr in enumerate(groups):
        gr = _d(gr)
        warm = i == 1
        x, w = (64, 555) if i == 0 else (635, 581)
        if len(groups) == 1:
            w = 1152
        g.box(x, 340, w, 236, SAND if warm else NAVY, 18)
        g.text(x + 24, 356, w - 48, 24, gr.get("title"), 13, SANDINK if warm else SKY, bold=True)
        stats = listed(gr.get("stats"), 3, "figures in a group", g.n)
        cw = (w - 40) / max(1, len(stats))
        for j, st in enumerate(stats):
            cx = x + 24 + j * cw
            g.text(cx, 390, cw - 12, 56, _d(st).get("value"), 34, ORANGE if warm else WHITE, bold=True, least=20, what="figure")
            g.text(cx, 450, cw - 18, 62, _d(st).get("label"), 12, GREY if warm else MIST, least=9, what="figure's label")
        g.text(x + 24, 520, w - 48, 46, gr.get("note"), 11.5, GREY if warm else WHITE, least=9, what="note")
    chips = _items(g, spec, "chips", 3)
    for i, c in enumerate(chips):
        x = 64 + i * 388
        g.box(x, 592, 376, 60, PALE, 12)
        g.dot(x + 20, 610, 24, ORANGE)
        g.dot(x + 27, 617, 10, WHITE)
        g.text(x + 58, 610, 304, 40, c, 14, INK, bold=True, what="chip")
    footnote(g, spec)


def hub(g: Grid, spec: dict, top: float):
    before = _d(spec.get("before"))
    g.box(64, 190, 366, 336, PALE, 18)
    g.text(86, 204, 330, 26, before.get("title"), 16, INK, bold=True)
    for i, it in enumerate(listed(before.get("items"), 3, "items", g.n)):
        y = 240 + i * 72
        g.box(84, y, 326, 62, WHITE, 10)
        g.dot(98, y + 21, 20, ORANGE)
        g.text(132, y + 10, 270, 24, _d(it).get("title"), 13.5, INK, bold=True)
        g.text(132, y + 36, 270, 22, _d(it).get("text"), 11, GREY, least=9)
    g.text(86, 462, 326, 56, before.get("note"), 12.5, INK, bold=True)
    g.box(446, 190, 770, 336, NAVY, 18)
    g.text(470, 204, 724, 26, spec.get("heading"), 16, WHITE, bold=True)
    for side, key in ((0, "left"), (1, "right")):
        for i, name in enumerate(_items(g, spec, key, 3, 1)):
            y = 258 + i * 74
            x = 466 if side == 0 else 1002
            g.line(662 if side == 0 else 964, y + 28 if side == 0 else 340, 698 if side == 0 else 1002, 340 if side == 0 else y + 28, "5B8FD0", 1.5)
            g.box(x, y, 196, 56, CARD, 12)
            g.text(x + 16, y + 18, 168, 36, name, 13.5, WHITE, bold=True, least=10, what="name in the diagram")
    if spec.get("image"):
        g.picture(698, 250, 266, 184, spec["image"])
    g.text(672, 444, 318, 48, spec.get("center"), 12, SKY, bold=True, align="center")
    g.text(470, 498, 724, 20, spec.get("note"), 10.5, MIST, least=9)
    line = _items(g, spec, "timeline", 3)
    if line:
        g.text(64, 544, 300, 22, spec.get("timeline_title"), 12, TEAL, bold=True)
        g.text(64, 570, 300, 90, spec.get("timeline_text"), 14, INK, bold=True, least=10)
        g.line(412, 554, 1216, 554, LINE, 2)
        for i, t in enumerate(line):
            x = 396 + i * 280
            g.dot(x + 16, 544, 20, "1B7FD4")
            g.text(x + 16, 576, 250, 24, _d(t).get("when"), 14, "1B7FD4", bold=True)
            g.text(x + 16, 602, 252, 60, _d(t).get("text"), 11.5, GREY, least=9)
    footnote(g, spec)


def screens(g: Grid, spec: dict, top: float, accent: str):
    steps = _items(g, spec, "steps", 3, 2)
    cw = (1152 - 24 * (len(steps) - 1)) / len(steps)
    for i, st in enumerate(steps):
        st, x = _d(st), 64 + i * (cw + 24)
        g.box(x, 176, cw, 336, PALE, 18)
        if st.get("image"):
            g.picture(x + 16, 192, cw - 32, 304, st["image"])
        g.number(x, 534, 44, i + 1, accent)
        g.text(x + 58, 542, cw - 62, 34, st.get("title"), 22, INK, bold=True)
        g.text(x, 594, cw - 12, 62, st.get("text"), 14, GREY, least=10)
    footnote(g, spec)


def flow(g: Grid, spec: dict, top: float, accent: str):
    steps = _items(g, spec, "steps", 5, 2)
    gap = min(100, 500 / len(steps))
    for i, st in enumerate(steps):
        st, y = _d(st), 172 + i * gap
        ours = bool(st.get("tag"))
        if i:
            g.line(87, y - gap + 54, 87, y + 8, TEAL if ours else LINE, 2)
        g.number(64, y + 8, 46, i + 1, TEAL if ours else accent)
        g.text(130, y + 8, 300, 28, st.get("title"), 18, INK, bold=True)
        g.text(130, y + 38, 400, gap - 40, st.get("text"), 13.5, GREY, least=10)
        if ours:
            g.box(434, y + 8, 100, 24, "DDF3EF", 12)
            g.text(434, y + 13, 100, 18, st["tag"], 10, "0B6F62", bold=True, align="center")
    g.box(566, 170, 650, 420, PALE, 18)
    if spec.get("image"):
        g.box(582, 186, 618, 300, WHITE, 10)
        g.picture(592, 192, 598, 288, spec["image"])
    g.text(592, 504, 600, 34, spec.get("caption_title"), 17, INK, bold=True)
    g.text(592, 542, 600, 44, spec.get("caption"), 13, GREY, least=10)
    banner(g, 566, 608, 650, 62, spec.get("banner"))
    footnote(g, spec)


def milestones(g: Grid, spec: dict):
    ms = _items(g, spec, "timeline", 4)
    if not ms:
        return
    g.text(64, 440, 800, 30, spec.get("timeline_title"), 18, INK, bold=True)
    g.line(90, 522, 1216, 522, LINE, 2)
    cw = 1152 / len(ms)
    for i, t in enumerate(ms):
        x = 64 + i * cw
        g.dot(x + 16, 510, 24, TEAL)
        g.text(x, 548, cw - 20, 26, _d(t).get("when"), 14, TEAL, bold=True)
        g.text(x, 578, cw - 28, 66, _d(t).get("text"), 13.5, GREY, least=10)


def market(g: Grid, spec: dict, top: float, accent: str):
    rings = _items(g, spec, "rings", 3, 3)
    fills = ("DCEBFA", "9CC6F0", accent)
    for d, fill in zip((384, 268, 140), fills):
        g.dot(256 - d / 2, 566 - d, d, fill)
    for (y, name_y, color), r in zip(((214, 244, INK), (326, 356, INK), (470, 500, WHITE)), rings):
        r = _d(r)
        g.text(186, y, 140, 30, r.get("tag"), 18, color, bold=True, align="center")
        g.text(176, name_y, 160, 24, r.get("name"), 11.5, color, align="center", least=9)
    for i, r in enumerate(rings):
        r, y = _d(r), 184 + i * 130
        g.box(486, y, 730, 118, TINT if i == 2 else PALE, 16)
        g.dot(508, y + 20, 18, fills[i])
        g.text(536, y + 20, 440, 24, r.get("label"), 14, INK, bold=True)
        g.text(508, y + 52, 270, 56, r.get("value"), 34, accent if i == 2 else INK, bold=True, least=22, what="market figure")
        g.text(790, y + 34, 408, 76, r.get("text"), 13.5, GREY, least=10, what="market note")
    if spec.get("heading"):
        g.text(64, 580, 400, 24, spec["heading"], 15, INK, bold=True)
    for i, m in enumerate(_items(g, spec, "items", 3)):
        x = 64 + i * 390
        g.dot(x, 610, 40, TINT)
        g.dot(x + 14, 624, 12, accent)
        g.text(x + 52, 612, 320, 22, _d(m).get("title"), 14, INK, bold=True)
        g.text(x + 52, 636, 320, 30, _d(m).get("text"), 11.5, GREY, least=9)
    footnote(g, spec)


def compare(g: Grid, spec: dict, top: float, accent: str):
    steps = _items(g, spec, "steps", 4)
    left = 64
    if steps:
        left = 492
        g.line(87, 200, 87, 174 + (len(steps) - 1) * 122, LINE, 2)
        for i, st in enumerate(steps):
            y = 174 + i * 122
            g.number(64, y, 46, i + 1, TEAL if i == 0 else NAVY)
            g.text(128, y + 6, 320, 28, _d(st).get("title"), 18, INK, bold=True)
            g.text(128, y + 40, 325, 70, _d(st).get("text"), 13, GREY, least=10)
    table = _d(spec.get("table"))
    head = table.get("head") if isinstance(table.get("head"), list) else []   # blank cells count here, so not `listed`
    rows = [r for r in table.get("rows") or [] if isinstance(r, list)]
    if len(head) > 4 or len(rows) > 5 or any(len(r) > len(head) for r in rows):
        raise DeckError(f"Slide {g.n}: a table has at most 4 columns and 5 rows, and no row wider than its headings")
    if not head or not rows:
        raise DeckError(f"Slide {g.n}: this layout needs a table")
    w = 1216 - left
    first = w * 0.19
    widths = [first] + [(w - first) / (len(head) - 1)] * (len(head) - 1) if len(head) > 1 else [w]
    rh = min(80, 390 / (len(rows) + 1))
    x = left
    for c, (name, cw) in enumerate(zip(head, widths)):
        ours = c == len(head) - 1
        g.box(x, 174, cw - 2, rh - 2, TINT if ours else PALE)
        g.text(x + 10, 188, cw - 20, rh - 18, name, 13, INK, bold=True, least=9, what="table heading")
        for j, row in enumerate(rows):
            y = 174 + (j + 1) * rh
            if ours:
                g.box(x, y, cw - 2, rh - 2, TINT)
            g.text(x + 10, y + 14, cw - 20, rh - 20, row[c] if c < len(row) else "", 12.5, INK if ours else GREY,
                   bold=ours or c == 0, least=9, what="table cell")
            g.line(x, y - 1, x + cw, y - 1, LINE, 0.75)
        x += cw
    banner(g, left, 590, w, 72, spec.get("banner"))
    footnote(g, spec)


def team(g: Grid, spec: dict, top: float, accent: str):
    people = [_d(p) for p in _items(g, spec, "members", 5, 1)]
    lead, rest = people[0], people[1:]
    w = 377 if rest else 1152
    g.box(64, 198, w, 452, NAVY, 20)
    mid = 64 + w / 2
    if lead.get("image"):
        g.picture(mid - 90, 226, 180, 180, lead["image"], round_=True)
    g.text(mid - 170, 428, 340, 34, lead.get("name"), 22, WHITE, bold=True, align="center")
    g.text(mid - 170, 466, 340, 40, lead.get("role"), 13, SKY, bold=True, align="center", least=10)
    g.text(mid - 160, 512, 320, 126, lead.get("about"), 13, MIST, align="center", least=10, what="note on the lead")
    for i, p in enumerate(rest):
        x, y = 465 + (i % 2) * 380, 198 + (i // 2) * 208
        g.box(x, y, 368, 192, PALE, 18)
        tx = x + 20
        if p.get("image"):
            g.picture(x + 18, y + 20, 84, 84, p["image"], round_=True)
            tx = x + 116
        g.text(tx, y + 30, x + 354 - tx, 44, p.get("name"), 15, INK, bold=True, least=11, what="name")
        g.text(tx, y + 76, x + 354 - tx, 40, p.get("role"), 11.5, accent, bold=True, least=9, what="role")
        g.text(x + 20, y + 122, 332, 62, p.get("about"), 12, GREY, least=9, what="note on a person")
    if spec.get("note"):
        g.text(465, 620, 750, 26, spec["note"], 12, GREY, least=9)
    footnote(g, spec)


def ask(g: Grid, spec: dict, top: float, accent: str):
    g.text(64, 200, 500, 30, spec.get("heading"), 17, SKY, bold=True)
    for i, n in enumerate(_items(g, spec, "needs", 4)):
        n, y = _d(n), 242 + i * 82
        g.dot(64, y, 48, CARD)
        g.dot(80, y + 16, 16, accent)
        g.text(130, y + 2, 480, 26, n.get("title"), 16, WHITE, bold=True)
        g.text(130, y + 30, 490, 46, n.get("text"), 12.5, MIST, least=10)
    plan = _d(spec.get("plan"))
    g.box(660, 200, 556, 368, WHITE, 20)
    g.text(692, 224, 500, 30, plan.get("title"), 18, INK, bold=True)
    goals = listed(plan.get("items"), 4, "goals", g.n)
    for i, goal in enumerate(goals):
        y = 270 + i * 52
        g.tick(692, y, 30)
        g.text(736, y + 6, 462, 44, goal, 14.5, INK, least=10, what="goal")
    g.text(692, 492, 492, 68, plan.get("note"), 13, GREY, least=10)
    b = _d(spec.get("banner") if isinstance(spec.get("banner"), dict) else {"text": spec.get("banner")})
    if b.get("text") or b.get("contact"):
        g.box(64, 590, 1152, 82, accent, 16)
        g.text(92, 618, 700, 44, b.get("text"), 19, WHITE, bold=True, least=12, what="closing line")
        g.text(800, 608, 392, 24, b.get("contact"), 13, WHITE, bold=True, align="right", least=9)
        g.text(800, 632, 392, 24, b.get("site"), 13, WHITE, bold=True, align="right", least=9)


DARK = ("ask",)
NAMES = ("problem", "hub", "screens", "flow", "market", "compare", "team", "ask")
