"""Vercel entry point.

Vercel finds the FastAPI `app` in this file and runs it as a Python Function (with Fluid compute). The server itself
lives in server/aiki; see the README section "Deploy on Vercel + Supabase". Not used by Docker or Render.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "server"))

from aiki.main import app as _aiki_app  # noqa: E402

app = _aiki_app
