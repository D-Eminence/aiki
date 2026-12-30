"""Pitch decks made from the chat: what is saved, what is refused, and who can reach it."""
import io
import json

import pytest

from test_agent import claude, text, tool  # noqa: F401
from aiki.db import session_scope
from aiki.models import Entity
from aiki.services import decks

SLIDES = [
    {"layout": "cover", "kicker": "Application to Example Fund", "title": "Records that follow the patient", "text": "Fictional test deck."},
    {"layout": "points", "kicker": "The problem", "title": "Histories are lost", "points": ["Paper folders stay in one clinic", "Tests are repeated"]},
    {"layout": "stats", "title": "What we have", "stats": [{"value": "₦45,000", "label": "a month per facility"}, {"value": "5", "label": "pilot sites"}], "points": ["Example only"]},
    {"layout": "steps", "title": "How it works", "steps": [{"title": "Capture", "text": "Take a picture"}, {"title": "Approve", "text": "A person confirms"}]},
    {"layout": "columns", "title": "Now and next", "columns": [{"title": "Now", "points": ["Built"]}, {"title": "Next", "points": ["More sites"]}]},
    {"layout": "closing", "title": "What we ask", "points": ["Guidance"]},
]
SPEC = {"name": "Example deck", "organisation": "Example Health Ltd", "contact": "hello@example.org", "slides": SLIDES}


def test_the_same_slides_come_out_as_powerpoint_and_pdf():
    from pptx import Presentation
    from pypdf import PdfReader

    pptx, pdf, n = decks.render(SPEC)
    p, r = Presentation(io.BytesIO(pptx)), PdfReader(io.BytesIO(pdf))
    assert n == len(p.slides) == len(r.pages) == 6
    assert [s.shapes.title.text for s in p.slides][:2] == ["Records that follow the patient", "Histories are lost"]
    assert "₦45,000" in r.pages[2].extract_text()


def test_it_refuses_what_would_not_fit_or_breaks_the_limit():
    with pytest.raises(decks.DeckError, match="limit is 10"):
        decks.render({"slides": [SLIDES[1]] * 11})
    with pytest.raises(decks.DeckError, match="Slide 1: too many words"):
        decks.render({"slides": [{"layout": "columns", "title": "T", "columns": [{"title": "C", "points": ["word " * 40] * 5}] * 3}]})
    with pytest.raises(decks.DeckError, match="no picture called"):
        decks.render({"slides": [{"layout": "points", "title": "T", "image": "missing.png"}]})
    assert decks.render({"max_slides": 12, "slides": [SLIDES[1]] * 11})[2] == 11


def test_chat_saves_both_files(me, claude):
    from test_apply_tools import _results, _say

    reply = _say(me, claude, tool(("make_deck", SPEC)), text("Done."), words="make the deck")
    got = _results(claude)[0]
    assert got["saved"] == ["Example deck.pptx", "Example deck.pdf"] and got["slides"] == 6 and "Nothing was uploaded" in got["note"]
    assert [s["label"] for s in reply["steps"]] == ["Made a slide deck"]
    with session_scope() as db:
        files = {e.data["name"]: e.data for e in db.query(Entity).filter_by(workspace_id=me.wid, kind="file")}
    assert files["Example deck.pdf"]["vis"] == "private" and files["Example deck.pptx"]["size"] > 1000


RICH = [
    {"layout": "cover", "title": "Records that follow the patient", "image": "card.png", "paper": "card.png",
     "panel": {"title": "History", "items": [{"title": "Allergy", "text": "Made up"}]}},
    {"layout": "problem", "title": "Lost", "chain": [{"title": "Clinic A"}, {"title": "Lab B"}], "callout": {"title": "Today", "text": "Again?"},
     "groups": [{"title": "Cost", "stats": [{"value": "1", "label": "example"}]}], "chips": ["Slow"]},
    {"layout": "hub", "title": "Connected", "left": ["Clinics"], "right": ["Labs"], "image": "card.png", "timeline": [{"when": "2026", "text": "Start"}]},
    {"layout": "screens", "title": "Screens", "steps": [{"title": "One", "image": "card.png"}, {"title": "Two"}]},
    {"layout": "flow", "title": "Flow", "steps": [{"title": "Read"}, {"title": "Check", "tag": "Ours"}], "image": "card.png"},
    {"layout": "stats", "title": "Proof", "stats": [{"value": "5", "label": "sites"}], "timeline": [{"when": "2026", "text": "Start"}]},
    {"layout": "market", "title": "Market", "rings": [{"tag": "TAM", "value": "₦3"}, {"tag": "SAM", "value": "₦2"}, {"tag": "SOM", "value": "₦1"}]},
    {"layout": "compare", "title": "Compare", "table": {"head": ["", "Paper", "Us"], "rows": [["Job", "Store", "Share"]]}},
    {"layout": "team", "title": "Team", "members": [{"name": "A Person", "role": "Lead", "image": "card.png"}, {"name": "B Person", "role": "Eng"}]},
    {"layout": "ask", "title": "Ask", "needs": [{"title": "Advice"}], "plan": {"title": "Next", "items": ["Pilot"]}, "banner": {"text": "Join us", "contact": "hello@example.org"}},
]


def _png(colour="#1C7ED6"):
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGBA", (60, 40), colour).save(out, "PNG")
    return out.getvalue()


def test_every_picture_design_draws_in_both_files():
    from pptx import Presentation
    from pypdf import PdfReader

    spec = {"slides": RICH, "logo": "logo.png"}
    assert decks.wanted(spec) == {"card.png", "logo.png"}
    pptx, pdf, n = decks.render(spec, {"card.png": _png(), "logo.png": _png("#FFFFFF")})
    assert n == 10 and len(Presentation(io.BytesIO(pptx)).slides) == 10
    pages = PdfReader(io.BytesIO(pdf)).pages
    assert "Join us" in pages[9].extract_text() and "Paper" in pages[7].extract_text()
    with pytest.raises(decks.DeckError, match="logo"):
        decks.render(spec, {"card.png": _png()})


def test_a_saved_design_is_reused_with_only_the_changes():
    base = {"name": "Master", "slides": SLIDES}
    got = decks.merge(base, {"base": "m.json", "name": "For Example Fund", "changes": [{"slide": 1, "kicker": "For Example Fund"}]})
    assert got["name"] == "For Example Fund" and got["slides"][0]["kicker"] == "For Example Fund" and got["slides"][0]["title"] == SLIDES[0]["title"]
    assert base["slides"][0]["kicker"] == "Application to Example Fund"
    with pytest.raises(decks.DeckError, match="slide number"):
        decks.merge(base, {"changes": [{"slide": 99}]})


def test_chat_builds_from_a_design_in_files(me, claude):
    from test_apply_tools import _results, _say

    design = json.dumps({"name": "Master", "slides": SLIDES})
    assert me.c.post(me.url("/files/doc"), json={"name": "deck master.json", "text": design}).status_code == 200
    _say(me, claude, tool(("make_deck", {"name": "Tailored", "base": "deck master.json", "changes": [{"slide": 1, "kicker": "For a fund"}]})), text("Done."), words="deck")
    got = _results(claude)[0]
    assert got["saved"] == ["Tailored.pptx", "Tailored.pdf"] and got["slides"] == 6
