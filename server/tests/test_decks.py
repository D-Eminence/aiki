"""Pitch decks made from the chat: what is saved, what is refused, and who can reach it."""
import io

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
