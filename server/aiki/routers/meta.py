"""Public settings the web app needs before sign-in."""
from fastapi import APIRouter

from ..config import get_settings
from ..services import google, plans

router = APIRouter(prefix="/api", tags=["meta"])


@router.get("/config")
def config():
    s = get_settings()
    return {"server": True, "signups": s.signups_enabled, "emailVerification": s.require_email_verification,
            "google": s.google_enabled, "googleSignin": s.google_signin_enabled, "freeForAll": s.free_for_all, "ownKey": s.allow_own_key, "pwa": s.pwa, "landing": s.landing_page, "googleApps": sorted(google.live_apps()) if s.google_enabled else [], "googleReading": google.reading_enabled(), "googleDrive": google.drive_mode() if s.google_enabled else None, "googleCopy": google.app_copy(), "googleUse": google.use_copy(), "paystack": s.paystack_enabled, "email": s.smtp_enabled,
            "ai": bool(s.anthropic_api_key), "defaultModel": s.default_model, "plans": plans.public_plans(),
            "maxUploadMb": s.max_upload_mb,
            # how this server wants to be talked to (Vercel: uploads in pieces, exports in parts, maybe polling)
            "live": s.live_updates, "uploadChunkMb": s.upload_chunk_mb or 0, "exportPartMb": s.export_part_mb or 0}
