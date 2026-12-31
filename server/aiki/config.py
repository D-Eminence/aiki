"""Settings, read from environment variables (or a .env file)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

INSECURE_KEY = "dev-insecure-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False, populate_by_name=True)

    env: str = "dev"  # dev | prod | test
    database_url: str = "sqlite:///./aiki.db"
    secret_key: str = INSECURE_KEY
    base_url: str = "http://localhost:8000"  # public URL, used in emails and OAuth redirects
    cookie_secure: bool | None = None
    signups_enabled: bool = True
    require_email_verification: bool = False
    # true = the Free plan has no limits at all (helper actions, routines, people, apps, files). Paid plans keep their own limits.
    # Set false to bring the Free plan limits (see services/plans.py) back.
    free_for_all: bool = True
    auto_migrate: bool = True
    run_scheduler: bool = True
    scheduler_interval: float = 20.0
    max_upload_mb: int = 25
    # Shown on the /about, /privacy and /terms pages: who runs this Aiki, and where people write to them. Change both if you run your own copy.
    legal_name: str = "AIKI WORKSPACE"
    landing_page: bool = True  # LANDING_PAGE: show the welcome page at "/" to people who have not signed in
    pwa: bool = True  # PWA: let people install Aiki on their device and open it with no connection. false removes it and clears devices that have it
    legal_contact_email: str = "aikiworkflow@gmail.com"
    # Who may open /admin: a comma-separated list of email addresses. Set ADMIN_EMAILS to an empty value to switch /admin off. The person must be
    # signed in with that address AND have confirmed it (Google sign-in, the email code, or a password reset link sent to it), so nobody can
    # claim an admin address by typing it.
    admin_emails: str = ""   # set ADMIN_EMAILS; with none, /admin does not exist
    # false (default) = people cannot add their own Claude API key. The platform key (ANTHROPIC_API_KEY) does all the work, nobody sees
    # a key field, and a key that was saved earlier is ignored. true = workspace owners and admins may add their own key.
    # Set it with ALLOW_OWN_API_KEY (the name the README uses); ALLOW_OWN_KEY works too.
    allow_own_key: bool = Field(False, validation_alias=AliasChoices("ALLOW_OWN_API_KEY", "ALLOW_OWN_KEY"))

    # Claude
    anthropic_api_key: str = ""
    anthropic_base_url: str = "https://api.anthropic.com"
    default_model: str = "claude-sonnet-5-6"
    # How hard the model works on each request: low | medium | high | xhigh ("Extra") | max. Empty = the model's own default.
    # Higher gives better answers, takes longer and costs more. Only sent to models that accept it.
    ai_effort: str = "xhigh"
    ai_timeout: int = 280  # seconds to wait for one answer from the model (never past the function's own deadline)

    # Google (Gmail, Calendar, Drive)
    google_client_id: str = ""
    google_client_secret: str = ""
    # false (the default) = ask Google only for "send" (Gmail, after the person approves each email), "see events" (Calendar) and
    # "files the person picks" (Drive): sensitive or non-sensitive scopes. Reading Gmail and the whole Drive are "restricted" scopes
    # that need Google's annual security assessment, so only set true once you have been through that and have added the two
    # scopes to your Google Cloud consent screen.
    google_read_access: bool = False
    # Which Google apps people may connect: any of gmail, gcal, gdrive (comma separated). An app that is left out shows as "Coming soon".
    # Each one also needs its own API switched on in Google Cloud (Gmail API, Google Calendar API, Google Drive API) before it can work.
    google_apps: str = "gmail,gcal,gdrive"
    # How Google Drive is read. "picked" = people choose the files in Google's file picker and Aiki asks only for the drive.file
    # permission (not sensitive or restricted, so no security assessment). "all" = read their whole Drive (drive.readonly, restricted;
    # only with GOOGLE_READ_ACCESS=true). "auto" = all when read access is on, otherwise picked. The default is picked.
    google_drive_access: str = "picked"
    # The file picker needs two more things from Google Cloud: a browser API key with the Google Picker API enabled
    # (GOOGLE_PICKER_KEY, not secret), and the project number (not the project id). The project number is the digits at the start
    # of GOOGLE_CLIENT_ID, so it is only set here when yours does not begin with it. Without both, picked-file Drive shows as "Coming soon".
    google_picker_key: str = ""
    google_project_number: str = ""
    # "Continue with Google" on the sign-in and sign-up screens. Uses the same Google client as the apps above, but only asks
    # for the basic profile scopes (openid, email, profile). Needs BASE_URL + /api/auth/google/callback registered in Google Cloud.
    google_signin: bool = True

    # Calls and meetings. Audio and video go straight between the people on the call (WebRTC). Most networks work with a STUN
    # server alone; some phone networks and offices need a relay (TURN). Give TURN as a static username and credential
    # (CALL_TURN_USERNAME, CALL_TURN_CREDENTIAL) or, for a coturn server, its shared secret (CALL_TURN_SECRET), which makes a
    # separate credential for each person that expires after a day.
    calls: bool = True
    call_stun_urls: str = "stun:stun.l.google.com:19302,stun:stun1.l.google.com:19302"
    call_turn_urls: str = ""
    call_turn_username: str = ""
    call_turn_credential: str = ""
    call_turn_secret: str = ""
    # Cloudflare's managed relay: the first 1,000 GB a month is free. Create a TURN key in the Cloudflare dashboard (Realtime, TURN Server) and give its key id
    # and secret. The server asks Cloudflare for logins that expire after a day, so the secret never reaches a browser. Used first when set; the CALL_TURN_* relay above is the fallback.
    call_cloudflare_turn_key_id: str = ""
    call_cloudflare_turn_secret: str = ""
    call_max_people: int = 12  # everyone sends video to everyone (the picture is made smaller as more people join); past about 12 a phone or home connection runs out
    call_recordings: bool = True  # false = nobody can record a call
    call_recording_max_mb: int = 300  # one recording stops at this size (about an hour of a small video call)

    # Paystack
    paystack_secret_key: str = ""
    paystack_base_url: str = "https://api.paystack.co"
    paystack_plan_plus: str = ""
    paystack_plan_business: str = ""

    # Email (SMTP)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_tls: bool = True
    mail_from: str = "Aiki <no-reply@localhost>"

    # Files
    storage_backend: str = "local"  # local | s3
    storage_dir: str = "./data/files"
    s3_bucket: str = ""
    s3_region: str = ""
    s3_endpoint_url: str = ""
    s3_access_key: str = ""
    s3_secret_key: str = ""

    s3_force_path_style: bool = True  # Supabase Storage, MinIO and most S3-compatible stores need path-style URLs

    web_file: str = ""  # path to the built web app (aiki.html)

    # --- Serverless (Vercel) ---
    # Detected from Vercel's VERCEL variable; set SERVERLESS=true to force it elsewhere.
    serverless: bool | None = None
    # Must match "maxDuration" in vercel.json. Long jobs (helper replies, routines) wrap up before this runs out.
    function_max_seconds: int = 300
    # Protects /api/internal/tick, which runs due routines. Vercel Cron sends it as "Authorization: Bearer <secret>";
    # the Supabase Cron job in deploy/supabase/cron.sql does the same.
    cron_secret: str = ""
    # How browsers hear about changes: "sse" (a live stream, instant) or "poll" (asks every few seconds; cheaper on Vercel).
    live_updates: str = "sse"
    # Where rate-limit counters live: "memory" (one process) or "db" (shared by every instance). Empty = automatic.
    rate_limit_backend: str = ""
    # Vercel refuses request bodies over 4.5 MB, so bigger uploads are sent in pieces of this size. 0 = one piece.
    upload_chunk_mb: float | None = None
    # Data exports bigger than this are split into several zip files, each downloaded in its own request. 0 = one file.
    export_part_mb: int | None = None

    @model_validator(mode="after")
    def _check(self):
        if self.cookie_secure is None:
            self.cookie_secure = self.base_url.startswith("https://")
        if self.serverless is None:
            import os
            self.serverless = bool(os.environ.get("VERCEL"))
        if self.upload_chunk_mb is None:
            self.upload_chunk_mb = 4.0 if self.serverless else 0.0
        if self.export_part_mb is None:
            self.export_part_mb = 250 if self.serverless else 0
        if not self.rate_limit_backend:
            self.rate_limit_backend = "db" if self.serverless else "memory"
        if self.live_updates not in ("sse", "poll"):
            raise ValueError("LIVE_UPDATES must be sse or poll")
        if self.rate_limit_backend not in ("memory", "db"):
            raise ValueError("RATE_LIMIT_BACKEND must be memory or db")
        if self.env == "prod":
            if self.secret_key == INSECURE_KEY or len(self.secret_key) < 32:
                raise ValueError("SECRET_KEY must be set to a random string of 32+ characters in production")
            if self.database_url.startswith("sqlite"):
                raise ValueError("Use PostgreSQL in production (set DATABASE_URL)")
            if self.serverless:
                if self.storage_backend != "s3":
                    raise ValueError("On Vercel, files must go to S3-compatible storage such as Supabase Storage: set STORAGE_BACKEND=s3 and the S3_* variables")
                if len(self.cron_secret) < 16:
                    raise ValueError("On Vercel, set CRON_SECRET (16+ random characters) and call /api/internal/tick on a schedule, or routines will never run")
        return self

    @property
    def admin_set(self) -> set[str]:
        return {e.strip().lower() for e in self.admin_emails.replace(";", ",").split(",") if e.strip()}

    @property
    def is_serverless(self) -> bool:
        return bool(self.serverless)

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def google_app_id(self) -> str:
        """The Google Cloud project number the file picker needs as its app id: set by hand, or the digits before the first dash
        of the OAuth client id (123456789012-abc.apps.googleusercontent.com). Empty when neither gives digits."""
        n = self.google_project_number.strip() or self.google_client_id.strip().split("-", 1)[0]
        return n if n.isdigit() else ""

    @property
    def google_picker_ready(self) -> bool:
        return bool(self.google_picker_key.strip() and self.google_app_id)

    @property
    def google_signin_enabled(self) -> bool:
        return self.google_enabled and self.google_signin

    @property
    def paystack_enabled(self) -> bool:
        return bool(self.paystack_secret_key)

    @property
    def smtp_enabled(self) -> bool:
        return bool(self.smtp_host)

    @property
    def web_path(self) -> Path:
        if self.web_file:
            return Path(self.web_file)
        here = Path(__file__).resolve().parent
        for c in (here.parent.parent / "web" / "dist" / "aiki.html", here.parent / "web" / "aiki.html"):
            if c.exists():
                return c
        return here.parent.parent / "web" / "dist" / "aiki.html"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings() -> Settings:
    get_settings.cache_clear()
    return get_settings()
