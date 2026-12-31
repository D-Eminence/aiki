"""Public settings the web app needs before sign-in."""
import re

from fastapi import APIRouter, Response

from .. import edge
from ..config import get_settings
from ..services import google, plans

router = APIRouter(prefix="/api", tags=["meta"])

_seen: dict = {}


def web_build() -> str | None:
    """The id of the web app being served (the page carries the same one). None when it cannot be worked out."""
    from .. import main as m
    s = get_settings()
    v = m._web_version(s)
    if v is None:
        return None
    if _seen.get("v") != v:
        html = s.web_path.read_text(encoding="utf-8") if s.web_path.exists() else m._build_from_src()
        hit = re.search(r"BUILD_ID='([0-9a-f]{12})'", html)
        _seen.update(v=v, id=hit.group(1) if hit else None)
    return _seen["id"]


@router.get("/config")
def config(response: Response):
    response.headers.update(edge.headers())   # the same for everyone: nothing here is about the person asking
    s = get_settings()
    return {"server": True, "signups": s.signups_enabled, "emailVerification": s.require_email_verification,
            "google": s.google_enabled, "googleSignin": s.google_signin_enabled, "freeForAll": s.free_for_all, "ownKey": s.allow_own_key, "pwa": s.pwa, "landing": s.landing_page, "googleApps": sorted(google.live_apps()) if s.google_enabled else [], "googleReading": google.reading_enabled(), "googleDrive": google.drive_mode() if s.google_enabled else None, "googleCopy": google.app_copy(), "googleUse": google.use_copy(), "paystack": s.paystack_enabled, "email": s.smtp_enabled,
            "ai": bool(s.anthropic_api_key), "defaultModel": s.default_model, "plans": plans.public_plans(),
            "maxUploadMb": s.max_upload_mb, "build": web_build(),
            # how this server wants to be talked to (Vercel: uploads in pieces, exports in parts, maybe polling)
            "live": s.live_updates, "uploadChunkMb": s.upload_chunk_mb or 0, "exportPartMb": s.export_part_mb or 0}
