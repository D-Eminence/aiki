"""Database tables."""
from __future__ import annotations

import secrets
from datetime import datetime, timezone

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

JSONType = JSON().with_variant(JSONB(), "postgresql")


class UTCDateTime(TypeDecorator):
    """DateTime(timezone=True) that always gives back timezone-aware UTC datetimes.
    PostgreSQL keeps the zone itself. SQLite has no zone, so values are stored as UTC and read back as UTC;
    without this, comparing a SQLite value with utcnow() raises "can't compare offset-naive and offset-aware"."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is not None:
            value = value.astimezone(timezone.utc)
        return value

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(7)}"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("u"))
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(80), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    # false for accounts made with "Continue with Google": password_hash then holds a hash of a random value nobody knows
    has_password: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    google_sub: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, nullable=True)  # Google's stable id for the person
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    tz: Mapped[str] = mapped_column(String(64), default="Africa/Lagos")
    lang: Mapped[str] = mapped_column(String(8), default="en")
    prefs: Mapped[dict] = mapped_column(JSONType, default=dict)  # notif settings, onboarded flag, theme
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    disabled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("s"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64))
    prev_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rotated_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    user_agent: Mapped[str] = mapped_column(String(300), default="")
    ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    last_used_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class EmailToken(Base):
    __tablename__ = "email_tokens"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("et"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # verify | reset | vcode (6-digit confirmation code)
    token_hash: Mapped[str] = mapped_column(String(64), index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # wrong guesses against a 6-digit code


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("w"))
    name: Mapped[str] = mapped_column(String(80), default="My workspace")
    template: Mapped[str | None] = mapped_column(String(32), nullable=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    tz: Mapped[str] = mapped_column(String(64), default="Africa/Lagos")
    plan: Mapped[str] = mapped_column(String(16), default="free")  # free | plus | business
    plan_status: Mapped[str] = mapped_column(String(16), default="active")  # active | past_due | cancelling
    plan_renews_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    paystack_customer: Mapped[str | None] = mapped_column(String(64), nullable=True)
    paystack_subscription: Mapped[str | None] = mapped_column(String(64), nullable=True)
    paystack_email_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    change_seq: Mapped[int] = mapped_column(BigInteger, default=0)  # last change id handed out
    todo_seq: Mapped[int] = mapped_column(Integer, default=100)
    settings: Mapped[dict] = mapped_column(JSONType, default=dict)  # model, webSearch, mode
    ai_key_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Membership(Base):
    __tablename__ = "memberships"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    role: Mapped[str] = mapped_column(String(8), default="member")  # owner | admin | member | guest
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Invitation(Base):
    __tablename__ = "invitations"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("iv"))
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(254))
    role: Mapped[str] = mapped_column(String(8), default="member")
    token_hash: Mapped[str] = mapped_column(String(64), index=True)
    invited_by: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    accepted_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class Entity(Base):
    """Everything a workspace holds: to-dos, chats, messages, routines, helpers, inbox items ..."""

    __tablename__ = "entities"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))
    parent_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    owner_id: Mapped[str | None] = mapped_column(String(32), nullable=True)  # NULL = whole workspace can see it
    data: Mapped[dict] = mapped_column(JSONType, default=dict)
    rev: Mapped[int] = mapped_column(Integer, default=1)
    pos: Mapped[int] = mapped_column(BigInteger, default=0)  # creation order
    change_id: Mapped[int] = mapped_column(BigInteger, default=0)
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    next_run_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # routines only (ms since epoch)

    __table_args__ = (
        Index("ix_entities_ws_change", "workspace_id", "change_id"),
        Index("ix_entities_ws_kind", "workspace_id", "kind"),
        Index("ix_entities_parent", "workspace_id", "parent_id"),
        Index("ix_entities_next_run", "next_run_at"),
    )


class StoredFile(Base):
    __tablename__ = "stored_files"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    file_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    storage_key: Mapped[str] = mapped_column(String(200))
    size: Mapped[int] = mapped_column(BigInteger, default=0)
    mime: Mapped[str] = mapped_column(String(120), default="application/octet-stream")
    sha256: Mapped[str] = mapped_column(String(64), default="")
    uploaded_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Connection(Base):
    """A connected app (Google today). Tokens are encrypted at rest."""

    __tablename__ = "connections"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("cn"))
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    app_id: Mapped[str] = mapped_column(String(24))  # gmail | gcal | gdrive
    scope: Mapped[str] = mapped_column(String(10), default="personal")  # personal | workspace
    account_email: Mapped[str] = mapped_column(String(254), default="")
    scopes: Mapped[str] = mapped_column(Text, default="")
    access_token_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    refresh_token_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    state: Mapped[str] = mapped_column(String(16), default="on")  # on | needs_reconnect
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    __table_args__ = (UniqueConstraint("workspace_id", "user_id", "app_id", name="uq_conn"),)


class DrivePick(Base):
    """A Google Drive file the person chose in Google's file picker, so helpers may read it (drive.file access).
    Only these ids can be read through Aiki. Taking a file off the list stops Aiki using it; Google itself keeps the
    per-file grant until the person disconnects Drive or removes Aiki in their Google account."""

    __tablename__ = "drive_picks"
    connection_id: Mapped[str] = mapped_column(ForeignKey("connections.id", ondelete="CASCADE"), primary_key=True)
    file_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    name: Mapped[str] = mapped_column(String(300), default="")
    mime: Mapped[str] = mapped_column(String(120), default="")
    picked_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class UsageDay(Base):
    __tablename__ = "usage_days"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    used: Mapped[int] = mapped_column(Integer, default=0)


class BillingEvent(Base):
    __tablename__ = "billing_events"
    id: Mapped[str] = mapped_column(String(120), primary_key=True)  # dedupe key
    kind: Mapped[str] = mapped_column(String(48))
    workspace_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    payload: Mapped[dict] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class RateHit(Base):
    """Rate-limit counters shared by every server instance (used on Vercel, where each request may land anywhere)."""
    __tablename__ = "rate_hits"
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    win: Mapped[int] = mapped_column(BigInteger, primary_key=True)  # window number: int(epoch seconds / window length)
    hits: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)


class UploadChunk(Base):
    """One piece of an upload too big for a single request (Vercel caps request bodies at 4.5 MB). Deleted when the
    upload completes; leftovers from abandoned uploads are cleared by the scheduled tick."""
    __tablename__ = "upload_chunks"
    upload_id: Mapped[str] = mapped_column(String(48), primary_key=True)
    n: Mapped[int] = mapped_column(Integer, primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)


class MemberStat(Base):
    """A person's running score in one workspace: points, the streak they are on and their best streak, and the naira
    amount recorded against them by penalties. Rebuilt from nothing but the events below, so it can be audited."""
    __tablename__ = "member_stats"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    points: Mapped[int] = mapped_column(Integer, default=0)
    streak: Mapped[int] = mapped_column(Integer, default=0)
    best: Mapped[int] = mapped_column(Integer, default=0)
    naira: Mapped[int] = mapped_column(BigInteger, default=0)  # recorded, never collected
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class ScoreEvent(Base):
    """One line in the record: points earned, or a miss / penalty. Both the person it is about and the person on the
    other side (whoever assigned the work or published the policy) can see it, and so can admins."""
    __tablename__ = "score_events"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("sv"))
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # earn | penalty | miss (a miss resets the streak and has no amount)
    reason: Mapped[str] = mapped_column(String(12))  # on_time | policy_ok | late | low | rework | policy
    points: Mapped[int] = mapped_column(Integer, default=0)
    naira: Mapped[int] = mapped_column(BigInteger, default=0)
    ref_type: Mapped[str] = mapped_column(String(8), default="todo")  # todo | policy
    ref_id: Mapped[str] = mapped_column(String(64), default="")
    title: Mapped[str] = mapped_column(String(200), default="")
    other_id: Mapped[str | None] = mapped_column(String(32), nullable=True)  # the person on the other side
    note: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    waived_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    waived_by: Mapped[str | None] = mapped_column(String(32), nullable=True)

    __table_args__ = (Index("ix_score_events_ws_time", "workspace_id", "created_at"), Index("ix_score_events_ref", "workspace_id", "ref_id"))


class PolicyAck(Base):
    """Someone's "I have read and agree" for one version of a workspace policy."""
    __tablename__ = "policy_acks"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    policy_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    ver: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    name: Mapped[str] = mapped_column(String(80), default="")
    at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class PollVote(Base):
    """One person's vote in a workspace poll. `choices` lists the option ids they picked (one, or several in a multiple-choice poll).
    Kept in its own table so nobody can write somebody else's vote through the sync engine."""
    __tablename__ = "poll_votes"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    poll_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    choices: Mapped[list] = mapped_column(JSONType, default=list)
    at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
