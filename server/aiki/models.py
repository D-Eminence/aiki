"""Database tables."""
from __future__ import annotations

import secrets
from datetime import datetime, timezone

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Float, ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint, false, true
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
    disabled: Mapped[bool] = mapped_column(Boolean, default=False)  # blocked: cannot sign in at all
    limits: Mapped[list] = mapped_column(JSONType, default=list, server_default="[]")  # parts of Aiki switched off for this person
    ai_allowance: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # AI tokens a month: None = as everybody, -1 = no limit
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class AppSetting(Base):
    """A setting for the whole of Aiki, changed on the /admin page."""
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[object] = mapped_column(JSONType)


class UseDay(Base):
    """For the /admin numbers: on this day this person used this part of Aiki this many times. Counts only, never content."""
    __tablename__ = "use_days"
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    feature: Mapped[str] = mapped_column(String(24), primary_key=True)
    n: Mapped[int] = mapped_column(Integer, default=0)
    last_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)


class AiUse(Base):
    """AI tokens a person used on a day, on the server's own key. For the allowance on /admin."""
    __tablename__ = "ai_use"
    user_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    requests: Mapped[int] = mapped_column(Integer, default=0)


class ApiHour(Base):
    """How many requests a route answered in one hour, and how fast (b0..b8 count them by speed)."""
    __tablename__ = "api_hours"
    hour: Mapped[str] = mapped_column(String(13), primary_key=True)
    route: Mapped[str] = mapped_column(String(120), primary_key=True)
    n: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)
    ms_total: Mapped[float] = mapped_column(Float, default=0)
    ms_max: Mapped[float] = mapped_column(Float, default=0)
    b0: Mapped[int] = mapped_column(Integer, default=0)
    b1: Mapped[int] = mapped_column(Integer, default=0)
    b2: Mapped[int] = mapped_column(Integer, default=0)
    b3: Mapped[int] = mapped_column(Integer, default=0)
    b4: Mapped[int] = mapped_column(Integer, default=0)
    b5: Mapped[int] = mapped_column(Integer, default=0)
    b6: Mapped[int] = mapped_column(Integer, default=0)
    b7: Mapped[int] = mapped_column(Integer, default=0)
    b8: Mapped[int] = mapped_column(Integer, default=0)


class UptimeSlot(Base):
    """A five-minute stretch in which the scheduled check reached the server."""
    __tablename__ = "uptime_slots"
    slot: Mapped[str] = mapped_column(String(16), primary_key=True)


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
    todo_seq: Mapped[int] = mapped_column(Integer, default=1)
    settings: Mapped[dict] = mapped_column(JSONType, default=dict)  # model, webSearch, mode
    ai_key_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Membership(Base):
    __tablename__ = "memberships"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    role: Mapped[str] = mapped_column(String(8), default="member")  # owner | admin | member | guest
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    # an admin paused this person: they stay on the member list but cannot open the workspace until an admin resumes them
    suspended_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class MemberNote(Base):
    """A comment about a person. `audience` is who may read it: "person" = only the one it is about (and whoever wrote it), "everyone" =
    everyone in the workspace who is not a guest (and the person it is about)."""
    __tablename__ = "member_notes"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("mn"))
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    subject_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    body: Mapped[str] = mapped_column(Text)
    audience: Mapped[str] = mapped_column(String(8), default="person")  # person | everyone
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    __table_args__ = (Index("ix_member_notes_subject", "workspace_id", "subject_id", "created_at"),)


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


# ------------------------------------------------------------------ team chat
# Channels are open to everyone in the workspace. Groups and one-to-one messages belong to the people listed in room_members.
PostId = BigInteger().with_variant(Integer(), "sqlite")


class Room(Base):
    __tablename__ = "rooms"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("rm"))
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # channel | group | dm
    name: Mapped[str] = mapped_column(String(80), default="")
    topic: Mapped[str] = mapped_column(String(200), default="")
    dm_key: Mapped[str | None] = mapped_column(String(70), nullable=True)  # the two people of a one-to-one chat, sorted
    created_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    last_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)  # newest post, to order the list
    archived_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    # a group anyone in the workspace can find under "Groups" and add themselves to (a private group has to be added to)
    joinable: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())

    __table_args__ = (UniqueConstraint("workspace_id", "dm_key", name="uq_rooms_dm"),)


class RoomMember(Base):
    __tablename__ = "room_members"
    room_id: Mapped[str] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    joined_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    added_by: Mapped[str | None] = mapped_column(String(32), nullable=True)


class RoomRead(Base):
    """How far someone has read in a room, so unread counts are right on every device."""
    __tablename__ = "room_reads"
    room_id: Mapped[str] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    last_read_id: Mapped[int] = mapped_column(PostId, default=0)
    at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class RoomPost(Base):
    __tablename__ = "room_posts"
    id: Mapped[int] = mapped_column(PostId, primary_key=True, autoincrement=True)
    room_id: Mapped[str] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"))
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    author_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    author_name: Mapped[str] = mapped_column(String(80), default="")  # kept so history still reads after someone leaves
    kind: Mapped[str] = mapped_column(String(8), default="text")  # text | system | call
    body: Mapped[str] = mapped_column(Text, default="")
    call_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    cid: Mapped[str | None] = mapped_column(String(40), nullable=True)  # the sender's own id, so a retried send is not posted twice
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)  # created, edited or deleted: what a refresh asks for
    edited_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    __table_args__ = (Index("ix_room_posts_room", "room_id", "id"), Index("ix_room_posts_ws_upd", "workspace_id", "updated_at"),
                      UniqueConstraint("room_id", "author_id", "cid", name="uq_room_posts_cid"))


# ------------------------------------------------------------------ calls and meetings
# Every call leaves a permanent record: who, when, for how long, notes, and recordings. There is deliberately no way to delete a call.
class Call(Base):
    __tablename__ = "calls"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("cl"))
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    room_id: Mapped[str | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True)  # a call made from a chat; none for a meeting with chosen people
    kind: Mapped[str] = mapped_column(String(8), default="video")  # audio | video: how it starts (anyone can switch the camera on or off)
    title: Mapped[str] = mapped_column(String(120), default="")
    agenda: Mapped[str] = mapped_column(String(1000), default="")
    status: Mapped[str] = mapped_column(String(10), default="live")  # scheduled | live | ended | cancelled
    created_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_by_name: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    scheduled_for: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    ended_by: Mapped[str | None] = mapped_column(String(80), nullable=True)  # a name, or "everyone left"
    most_people: Mapped[int] = mapped_column(Integer, default=0)
    recording_id: Mapped[str | None] = mapped_column(String(32), nullable=True)  # set while a recording is running
    pin_enc: Mapped[str | None] = mapped_column(String(200), nullable=True)  # the PIN outside guests type to get in (encrypted: the host can read it again)

    __table_args__ = (Index("ix_calls_ws_status", "workspace_id", "status"), Index("ix_calls_ws_created", "workspace_id", "created_at"))


class CallPerson(Base):
    """Someone who was invited to, or joined, a call. user_id is not a foreign key: the record outlives an account."""
    __tablename__ = "call_people"
    call_id: Mapped[str] = mapped_column(ForeignKey("calls.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), default="")
    invited: Mapped[bool] = mapped_column(Boolean, default=False)
    first_joined_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    joined_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)  # this visit
    left_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    seconds: Mapped[int] = mapped_column(Integer, default=0)  # all visits added up
    joins: Mapped[int] = mapped_column(Integer, default=0)
    sid: Mapped[str] = mapped_column(String(24), default="")  # this visit's session id
    state: Mapped[dict] = mapped_column(JSONType, default=dict)  # mic and camera, so everyone's screen can show them


class CallNote(Base):
    """Meeting notes. Added one at a time with the author and the time, and never edited or removed."""
    __tablename__ = "call_notes"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("cn"))
    call_id: Mapped[str] = mapped_column(ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    author_name: Mapped[str] = mapped_column(String(80), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class CallSignal(Base):
    """Short-lived messages two browsers pass through the server to set up a connection. Deleted when the call ends."""
    __tablename__ = "call_signals"
    id: Mapped[int] = mapped_column(PostId, primary_key=True, autoincrement=True)
    call_id: Mapped[str] = mapped_column(ForeignKey("calls.id", ondelete="CASCADE"))
    from_user: Mapped[str] = mapped_column(String(32))
    to_user: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(8))  # offer | answer | ice
    payload: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    __table_args__ = (Index("ix_call_signals_to", "call_id", "to_user", "id"),)


class CallRecording(Base):
    """A recording someone chose to make. Kept until a workspace admin deletes it; the entry stays, saying who deleted it and when."""
    __tablename__ = "call_recordings"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("rc"))
    call_id: Mapped[str] = mapped_column(ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    started_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    started_by_name: Mapped[str] = mapped_column(String(80), default="")
    mime: Mapped[str] = mapped_column(String(60), default="video/webm")
    parts: Mapped[int] = mapped_column(Integer, default=0)
    size: Mapped[int] = mapped_column(BigInteger, default=0)
    seconds: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    deleted_by_name: Mapped[str] = mapped_column(String(80), default="")


class CallMessage(Base):
    """Chat typed during a call. Part of the call's permanent record: never edited or removed."""
    __tablename__ = "call_messages"
    id: Mapped[int] = mapped_column(PostId, primary_key=True, autoincrement=True)
    call_id: Mapped[str] = mapped_column(ForeignKey("calls.id", ondelete="CASCADE"))
    author_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    author_name: Mapped[str] = mapped_column(String(80), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    cid: Mapped[str | None] = mapped_column(String(40), nullable=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    __table_args__ = (Index("ix_call_messages_call", "call_id", "id"), UniqueConstraint("call_id", "author_id", "cid", name="uq_call_message_cid"))


class CallReaction(Base):
    """An emoji sent during a call. Lives only for a couple of minutes: it is a gesture, not part of the record."""
    __tablename__ = "call_reactions"
    id: Mapped[int] = mapped_column(PostId, primary_key=True, autoincrement=True)
    call_id: Mapped[str] = mapped_column(ForeignKey("calls.id", ondelete="CASCADE"))
    user_id: Mapped[str] = mapped_column(String(32))
    emoji: Mapped[str] = mapped_column(String(16))
    at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    __table_args__ = (Index("ix_call_reactions_call", "call_id", "id"),)


class CallInvite(Base):
    """An email address the host invited to a meeting. A person already in the workspace joins from the link; anyone else needs the PIN."""
    __tablename__ = "call_invites"
    call_id: Mapped[str] = mapped_column(ForeignKey("calls.id", ondelete="CASCADE"), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), primary_key=True)
    kind: Mapped[str] = mapped_column(String(8), default="outside")  # member | outside
    user_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    sends: Mapped[int] = mapped_column(Integer, default=0)


class PushSubscription(Base):
    """A browser or phone that agreed to get push notifications from Aiki (one row per device)."""
    __tablename__ = "push_subscriptions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("ps"))
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    ua: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    last_ok_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    fails: Mapped[int] = mapped_column(Integer, default=0)


class PushSent(Base):
    """Which reminders were already pushed to whom, so a reminder goes out once ("digest:2026-12-11", "meet10:<call>", "chat:<room>:<post>")."""
    __tablename__ = "push_sent"
    user_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)


class PushKey(Base):
    """The server's own key pair for web push (VAPID). Made the first time it is needed, so nothing has to be set up by hand."""
    __tablename__ = "push_keys"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    public: Mapped[str] = mapped_column(String(200))
    private_enc: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


# --------------------------------------------------------------------------- applications
# A person's own list of grants, programmes and forms to apply for. Private to that person inside a workspace.
class ApplyItem(Base):
    __tablename__ = "apply_items"
    __table_args__ = (Index("ix_apply_items_owner", "workspace_id", "user_id", "status"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("ap"))
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    scope: Mapped[str] = mapped_column(String(4), default="me")  # me | org
    url: Mapped[str] = mapped_column(Text, default="")
    title: Mapped[str] = mapped_column(String(200), default="")
    deadline: Mapped[str] = mapped_column(String(10), default="")  # YYYY-MM-DD, or empty when not known
    status: Mapped[str] = mapped_column(String(12), default="working")  # queued | working | needs_info | ready | manual | submitted | skipped | error
    form: Mapped[dict] = mapped_column(JSONType, default=dict)  # {source, title, about, fields: [...]}
    answers: Mapped[dict] = mapped_column(JSONType, default=dict)  # field id -> {value, source, flags}
    questions: Mapped[list] = mapped_column(JSONType, default=list)  # what only the person can answer: [{q, fields, why}]
    note: Mapped[str] = mapped_column(Text, default="")
    replies: Mapped[list] = mapped_column(JSONType, default=list)  # emails that answered it: [{id, kind, summary, from, subject, date, due}]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class ApplyFact(Base):
    """Something the person told the app once, kept so no later form has to ask again."""

    __tablename__ = "apply_facts"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id", "scope", "key", name="uq_apply_facts_owner_key"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id("af"))
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    scope: Mapped[str] = mapped_column(String(4), default="me")  # me | org | both
    key: Mapped[str] = mapped_column(String(200))  # the question, simplified, for matching the same question again
    question: Mapped[str] = mapped_column(Text, default="")
    answer: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class ApplyPref(Base):
    __tablename__ = "apply_prefs"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    data: Mapped[dict] = mapped_column(JSONType, default=dict)  # orgName, emails, daily, lastRun, findingSince, lastFind
