"""Every workspace a person belongs to shows up for them: the ones they joined from an invitation link, and the ones they were invited to by
email after they already had an account (or signed up without the link)."""
from helpers import set_plan

from aiki.db import session_scope
from aiki.models import User


def verify(email):
    with session_scope() as db:
        from sqlalchemy import select
        db.scalar(select(User).where(User.email == email)).email_verified = True


def names(acc):
    return sorted(w["name"] for w in acc.c.get("/api/auth/me").json()["user"]["workspaces"])


def test_account_made_first_then_invited_sees_the_invitation_and_joins(me, signup):
    set_plan(me.wid, "business")
    tunde = signup("tunde@example.com", "Tunde Ade")
    verify("tunde@example.com")
    assert me.c.post(me.url("/invites"), json={"email": "tunde@example.com"}).status_code == 200
    got = tunde.c.get("/api/invites/mine").json()
    assert len(got["invites"]) == 1 and got["invites"][0]["role"] == "member" and got["invites"][0]["inviter"] == "Amina Bello"
    assert len(names(tunde)) == 1  # not a member until they say yes
    iid = got["invites"][0]["id"]
    r = tunde.c.post(f"/api/invites/mine/{iid}/accept")
    assert r.status_code == 200 and r.json()["workspaceId"] == me.wid
    assert len(names(tunde)) == 2
    assert tunde.c.get("/api/invites/mine").json()["invites"] == []


def test_signing_up_without_the_link_still_finds_the_invitation(me, signup):
    set_plan(me.wid, "business")
    assert me.c.post(me.url("/invites"), json={"email": "ife@example.com"}).status_code == 200
    ife = signup("ife@example.com", "Ife Okoro")  # opened the site, never the email
    verify("ife@example.com")
    assert len(ife.c.get("/api/invites/mine").json()["invites"]) == 1


def test_joining_with_the_invitation_link_makes_the_workspace_theirs(me, signup):
    set_plan(me.wid, "business")
    tok = me.c.post(me.url("/invites"), json={"email": "kemi@example.com"}).json()["link"].split("#/invite/")[1]
    kemi = signup("kemi@example.com", "Kemi Eze", invite=tok)
    assert any(w["id"] == me.wid for w in kemi.c.get("/api/auth/me").json()["user"]["workspaces"])


def test_an_unconfirmed_address_does_not_see_or_take_the_invitation(me, signup):
    set_plan(me.wid, "business")
    me.c.post(me.url("/invites"), json={"email": "sani@example.com"})
    sani = signup("sani@example.com", "Sani Musa")
    got = sani.c.get("/api/invites/mine").json()
    assert got["invites"] == [] and got["needsVerify"] is True
    with session_scope() as db:
        from sqlalchemy import select
        from aiki.models import Invitation
        iid = db.scalar(select(Invitation.id).where(Invitation.email == "sani@example.com"))
    r = sani.c.post(f"/api/invites/mine/{iid}/accept")
    assert r.status_code == 403 and r.json()["error"]["code"] == "email_unverified"


def test_someone_cannot_accept_an_invitation_for_another_address(me, signup):
    set_plan(me.wid, "business")
    me.c.post(me.url("/invites"), json={"email": "ade@example.com"})
    other = signup("other@example.com", "Other Person")
    verify("other@example.com")
    with session_scope() as db:
        from sqlalchemy import select
        from aiki.models import Invitation
        iid = db.scalar(select(Invitation.id).where(Invitation.email == "ade@example.com"))
    assert other.c.post(f"/api/invites/mine/{iid}/accept").status_code == 404
    assert other.c.get("/api/invites/mine").json()["invites"] == []


def test_declining_removes_it_and_a_revoked_invitation_disappears(me, signup):
    set_plan(me.wid, "business")
    tunde = signup("tunde@example.com", "Tunde Ade")
    verify("tunde@example.com")
    me.c.post(me.url("/invites"), json={"email": "tunde@example.com"})
    iid = tunde.c.get("/api/invites/mine").json()["invites"][0]["id"]
    assert tunde.c.post(f"/api/invites/mine/{iid}/decline").status_code == 200
    assert tunde.c.get("/api/invites/mine").json()["invites"] == []
    assert len(names(tunde)) == 1
    me.c.post(me.url("/invites"), json={"email": "tunde@example.com"})  # invited again
    iid2 = tunde.c.get("/api/invites/mine").json()["invites"][0]["id"]
    me.c.delete(me.url(f"/invites/{iid2}"))
    assert tunde.c.get("/api/invites/mine").json()["invites"] == []


def test_deleting_the_account_and_coming_back_needs_a_fresh_invitation(me, signup):
    set_plan(me.wid, "business")
    tunde = signup("tunde@example.com", "Tunde Ade")
    verify("tunde@example.com")
    me.c.post(me.url("/invites"), json={"email": "tunde@example.com"})
    iid = tunde.c.get("/api/invites/mine").json()["invites"][0]["id"]
    tunde.c.post(f"/api/invites/mine/{iid}/accept")
    assert tunde.c.post("/api/account/delete", json={"password": "correct-horse-9"}).status_code == 200
    again = signup("tunde@example.com", "Tunde Ade")
    verify("tunde@example.com")
    assert again.c.get("/api/invites/mine").json()["invites"] == []  # the old one was used up
    assert me.c.post(me.url("/invites"), json={"email": "tunde@example.com"}).status_code == 200
    assert len(again.c.get("/api/invites/mine").json()["invites"]) == 1


def test_a_code_by_email_unlocks_the_invitations(me, signup):
    import re
    from aiki.services import mailer
    set_plan(me.wid, "business")
    me.c.post(me.url("/invites"), json={"email": "sani@example.com"})
    sani = signup("sani@example.com", "Sani Musa")
    mailer.OUTBOX.clear()
    assert sani.c.post("/api/invites/mine/confirm").status_code == 200
    mail = [m for m in mailer.OUTBOX if m["to"] == "sani@example.com"][-1]
    code = re.search(r"\b(\d{6})\b", mail["text"]).group(1)
    assert sani.c.post("/api/auth/verify-code", json={"email": "sani@example.com", "code": code}).status_code == 200
    assert len(sani.c.get("/api/invites/mine").json()["invites"]) == 1
