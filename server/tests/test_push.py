"""Web push: the message is encrypted the way browsers expect, goes only to real push services, respects each person's choices, and is
sent for the things people care about (a message, work for them, a meeting, a new Inbox item)."""
import json
import os
import time

import pytest
from conftest import make_client
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from helpers import todo
from sqlalchemy import select
from test_team import team, uid  # noqa: F401  (team is a fixture)

from aiki.db import session_scope
from aiki.models import PushKey, PushSubscription
from aiki.services import push
from aiki.services.push import b64u, unb64u

FCM = "https://fcm.googleapis.com/fcm/send/"


class Device:
    """A pretend browser: it holds the private key, so a test can open what the server sent."""
    def __init__(self, tag="a"):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.pub = self.key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.auth = os.urandom(16)
        self.endpoint = FCM + f"device-{tag}-" + b64u(os.urandom(18))

    def sub(self):
        return {"endpoint": self.endpoint, "keys": {"p256dh": b64u(self.pub), "auth": b64u(self.auth)}}

    def open(self, body: bytes) -> dict:
        salt, idlen = body[:16], body[20]
        as_pub = body[21:21 + idlen]
        ct = body[21 + idlen:]
        shared = self.key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_pub))
        ikm = HKDF(hashes.SHA256(), 32, self.auth, b"WebPush: info\x00" + self.pub + as_pub).derive(shared)
        cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
        nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
        plain = AESGCM(cek).decrypt(nonce, ct, None)
        assert plain.endswith(b"\x02")
        return json.loads(plain[:-1])


@pytest.fixture(autouse=True)
def _fresh_keys():
    push.forget_keys()      # the tables are wiped between tests, so the key kept in memory must be forgotten too
    yield
    push.forget_keys()


@pytest.fixture
def sent(monkeypatch):
    """Stands in for the push services: records what the server posts and says "created"."""
    box = []
    monkeypatch.setattr(push, "SYNC", True)
    monkeypatch.setattr(push, "_post", lambda endpoint, body, headers: (box.append({"endpoint": endpoint, "body": body, "headers": headers}), 201)[1])
    return box


def sign_up(a, dev):
    r = a.c.post("/api/push/subscribe", json=dev.sub())
    assert r.status_code == 200, r.text


# ------------------------------------------------------------------ the standards
def test_encryption_matches_the_example_in_rfc_8291():
    """The worked example from the standard (appendix A): same keys in, the same bytes out."""
    as_priv = ec.derive_private_key(int.from_bytes(unb64u("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
    out = push.encrypt_payload(b"When I grow up, I want to be a watermelon", unb64u("BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"),
                               unb64u("BTBZMqHH6r4Tts7J_aSIgg"), as_private=as_priv, salt=unb64u("DGv6ra1nlYgDCS1FRnbzlw"))
    assert b64u(out) == ("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_the_server_identifies_itself_with_a_signed_token():
    h = push.vapid_header(FCM + "abc")
    assert h.startswith("vapid t=") and ", k=" in h
    jwt, k = h[len("vapid t="):].split(", k=")
    head, claims, sig = jwt.split(".")
    c = json.loads(unb64u(claims))
    assert c["aud"] == "https://fcm.googleapis.com" and time.time() < c["exp"] <= time.time() + 13 * 3600 and c["sub"]
    assert json.loads(unb64u(head)) == {"typ": "JWT", "alg": "ES256"}
    raw = unb64u(sig)
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64u(k))
    pub.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")), f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))   # raises if wrong
    assert k == push.public_key()


def test_the_key_pair_is_made_once_and_kept_safe_in_the_database(me):
    first = push.public_key()
    push.forget_keys()
    assert push.public_key() == first                    # another instance (or a restart) reads the same one
    with session_scope() as db:
        row = db.get(PushKey, "vapid")
        assert row.public == first and "PRIVATE KEY" not in row.private_enc and len(unb64u(first)) == 65


def test_only_real_push_services_are_ever_contacted():
    ok = ["https://fcm.googleapis.com/fcm/send/abc", "https://updates.push.services.mozilla.com/wpush/v2/abc", "https://web.push.apple.com/QWxs",
          "https://par02p.notify.windows.com/w/?token=x"]
    bad = ["http://fcm.googleapis.com/fcm/send/abc", "https://evil.example.com/fcm", "https://fcm.googleapis.com.evil.example/x", "https://127.0.0.1/x",
           "https://localhost/x", "https://user:pw@fcm.googleapis.com/x", "https://fcm.googleapis.com:8443/x", "file:///etc/passwd", "https://169.254.169.254/latest",
           "https://notify.windows.com.attacker.io/x"]
    assert all(push.allowed_endpoint(u) for u in ok)
    assert not any(push.allowed_endpoint(u) for u in bad)


# ------------------------------------------------------------------ signing up a device
def test_a_device_signs_up_and_off_again(me, app):
    assert make_client(app).get("/api/push/key").status_code == 401
    key = me.c.get("/api/push/key").json()["key"]
    assert key == push.public_key()
    d = Device()
    assert me.c.post("/api/push/subscribe", json=d.sub()).json() == {"ok": True, "devices": 1}
    assert me.c.post("/api/push/subscribe", json=d.sub()).json()["devices"] == 1       # again: still one device
    other = Device("b")
    r = me.c.post("/api/push/unsubscribe", json={"endpoint": d.endpoint})
    assert r.status_code == 200
    with session_scope() as db:
        assert db.scalar(select(PushSubscription).where(PushSubscription.endpoint == d.endpoint)) is None
    sign_up(me, other)


def test_an_address_that_is_not_a_push_service_is_refused(me):
    d = Device()
    bad = d.sub(); bad["endpoint"] = "https://169.254.169.254/latest/meta-data/aaaaaaaa"
    r = me.c.post("/api/push/subscribe", json=bad)
    assert r.status_code == 422 and r.json()["error"]["code"] == "bad_endpoint"
    broken = d.sub(); broken["keys"]["p256dh"] = "!!!notbase64!!!"
    assert me.c.post("/api/push/subscribe", json=broken).status_code in (422,)


def test_a_phone_that_changes_hands_belongs_to_the_new_person_and_only_the_owner_can_remove_it(team):
    a, t = team["amina"], team["tunde"]
    d = Device()
    sign_up(a, d)
    sign_up(t, d)                                                    # the same browser, now signed in as Tunde
    with session_scope() as db:
        assert db.scalar(select(PushSubscription.user_id).where(PushSubscription.endpoint == d.endpoint)) == uid(t)
    a.c.post("/api/push/unsubscribe", json={"endpoint": d.endpoint})   # Amina cannot remove Tunde's
    with session_scope() as db:
        assert db.scalar(select(PushSubscription).where(PushSubscription.endpoint == d.endpoint)) is not None


def test_a_person_keeps_at_most_eight_devices(me):
    for i in range(10):
        sign_up(me, Device(str(i)))
    with session_scope() as db:
        assert len(db.execute(select(PushSubscription).where(PushSubscription.user_id == me.user["id"])).scalars().all()) == push.MAX_DEVICES


# ------------------------------------------------------------------ sending
def test_a_notification_arrives_encrypted_and_only_that_device_can_read_it(me, sent):
    d, other = Device("a"), Device("b")
    sign_up(me, d)
    assert push.notify([me.user["id"]], "Hello", "World", "/?app=1#/todos", tag="t1") == 1
    (m,) = sent
    assert m["endpoint"] == d.endpoint and m["headers"]["Content-Encoding"] == "aes128gcm" and m["headers"]["Authorization"].startswith("vapid t=")
    assert m["headers"]["TTL"] == "86400" and m["headers"]["Topic"] and b"Hello" not in m["body"] and b"World" not in m["body"]
    assert d.open(m["body"]) == {"title": "Hello", "body": "World", "url": "/?app=1#/todos", "tag": "t1", "urgency": "normal"}
    with pytest.raises(Exception):
        other.open(m["body"])                                           # someone else's key cannot open it


def test_people_who_turned_push_off_or_are_in_quiet_hours_are_not_disturbed(me, sent, monkeypatch):
    sign_up(me, Device())
    from aiki.models import User
    def prefs(p):
        with session_scope() as db:
            db.get(User, me.user["id"]).prefs = p
    prefs({"notif": {"push": False}})
    assert push.notify([me.user["id"]], "x") == 0
    prefs({"notif": {"push": True, "quiet": True}})
    class Clock:
        hour = 23
        @classmethod
        def now(cls, tz=None):
            return type("T", (), {"hour": cls.hour})()
    monkeypatch.setattr(push, "datetime", Clock)
    assert push.notify([me.user["id"]], "x") == 0
    Clock.hour = 12
    assert push.notify([me.user["id"]], "x") == 1
    prefs({"notif": {"push": False}})
    assert push.notify([me.user["id"]], "test", force=True) == 1       # the "send a test" button always sends


def test_a_gone_device_is_forgotten_and_a_failing_one_is_counted(me, monkeypatch):
    monkeypatch.setattr(push, "SYNC", True)
    gone, flaky = Device("gone"), Device("flaky")
    sign_up(me, gone); sign_up(me, flaky)
    monkeypatch.setattr(push, "_post", lambda endpoint, body, headers: 410 if "gone" in endpoint else 503)
    push.notify([me.user["id"]], "x")
    with session_scope() as db:
        left = {s.endpoint: s.fails for s in db.execute(select(PushSubscription)).scalars()}
    assert gone.endpoint not in left and left[flaky.endpoint] == 1
    monkeypatch.setattr(push, "_post", lambda endpoint, body, headers: 201)
    push.notify([me.user["id"]], "x")
    with session_scope() as db:
        assert db.scalar(select(PushSubscription.fails).where(PushSubscription.endpoint == flaky.endpoint)) == 0


def test_a_failure_while_sending_never_breaks_what_caused_it(me, monkeypatch):
    monkeypatch.setattr(push, "SYNC", True)
    sign_up(me, Device())
    def boom(*a, **k):
        raise RuntimeError("push service down")
    monkeypatch.setattr(push, "_post", boom)
    assert push.notify([me.user["id"]], "x") == 1


def test_the_test_button_sends_to_your_own_devices(me, sent):
    d = Device()
    sign_up(me, d)
    assert me.c.post("/api/push/test").json() == {"sent": 1}
    assert d.open(sent[0]["body"])["force"] is True


# ------------------------------------------------------------------ what triggers one
def inbox_for(sent, dev):
    return [dev.open(m["body"]) for m in sent if m["endpoint"] == dev.endpoint]


def test_a_chat_message_reaches_the_other_person_but_not_the_sender(team, sent):
    a, t = team["amina"], team["tunde"]
    da, dt = Device("amina"), Device("tunde")
    sign_up(a, da); sign_up(t, dt)
    rid = a.c.post(a.url("/talk/rooms"), json={"kind": "dm", "members": [uid(t)]}).json()["room"]["id"]
    assert a.c.post(a.url(f"/talk/rooms/{rid}/posts"), json={"body": "Can you count the till?"}).status_code == 200
    got = inbox_for(sent, dt)
    assert len(got) == 1 and got[0]["title"] == "Amina Bello" and got[0]["body"] == "Can you count the till?" and got[0]["url"].endswith(f"#/talk/{rid}")
    assert inbox_for(sent, da) == []


def test_work_given_to_someone_reaches_them(team, sent):
    a, t = team["amina"], team["tunde"]
    dt = Device("tunde"); sign_up(t, dt)
    d = todo("t_stock", "Count the stock", key="AK-1", assignee={"type": "person", "id": uid(t)}, due="2026-12-20")
    assert not a.push([{"k": "todo", "id": "t_stock", "create": d}])["rejected"]
    (n,) = inbox_for(sent, dt)
    assert n["title"] == "Amina Bello gave you work" and n["body"] == "Count the stock · due 2026-12-20" and n["url"].endswith("#/todos")
    # giving it to yourself is not news; moving it to somebody else is
    mine = todo("t_mine", "My own", key="AK-2", assignee={"type": "person", "id": uid(t)})
    t.push([{"k": "todo", "id": "t_mine", "create": mine}])
    assert len(inbox_for(sent, dt)) == 1
    z = team["zainab"]; dz = Device("zainab"); sign_up(z, dz)
    r = a.push([{"k": "todo", "id": "t_stock", "set": {"assignee": {"type": "person", "id": uid(z)}}}])
    assert not r["rejected"], r
    assert [x["body"] for x in inbox_for(sent, dz)] == ["Count the stock · due 2026-12-20"]


def test_a_new_inbox_item_reaches_its_owner(team, sent):
    from aiki.models import Workspace
    from aiki.services import store
    t = team["tunde"]
    dt = Device(); sign_up(t, dt)
    with session_scope() as db:
        store.inbox_item(db, db.get(Workspace, team["amina"].wid), uid(t), "Morning summary", "Three things need you today")
    (n,) = inbox_for(sent, dt)
    assert n["title"] == "Morning summary" and n["body"] == "Three things need you today" and n["url"].endswith("#/inbox")


def test_a_meeting_invite_and_the_start_of_a_meeting_reach_the_people_invited(team, sent):
    a, t, z = team["amina"], team["tunde"], team["zainab"]
    dt, dz = Device("tunde"), Device("zainab")
    sign_up(t, dt); sign_up(z, dz)
    r = a.c.post(a.url("/calls"), json={"kind": "video", "title": "Standup", "emails": ["tunde@example.com"], "people": [uid(z)]})
    assert r.status_code == 200, r.text
    cid = r.json()["call"]["id"]
    tn = inbox_for(sent, dt)
    assert [x["title"] for x in tn][:1] == ["Amina Bello invited you to a meeting"] and tn[0]["body"].startswith("Standup") and tn[0]["url"].endswith(f"#/call/{cid}")
    # it started right away, so the people invited are told it is live and can join
    assert any("started Standup" in x["title"] and x["body"] == "Tap to join" and x["urgency"] == "high" for x in tn)
    assert any("started Standup" in x["title"] for x in inbox_for(sent, dz))
    # a meeting for later: the invitation goes out now, and again when the host opens it
    n0 = len(sent)
    later = a.c.post(a.url("/calls"), json={"kind": "video", "title": "Friday", "emails": ["zainab@example.com"], "scheduledFor": int((time.time() + 7200) * 1000)}).json()["call"]["id"]
    assert len(sent) == n0 + 1 and "Friday" in inbox_for(sent, dz)[-1]["body"]
    assert a.c.post(a.url(f"/calls/{later}/join"), json={"sid": "h"}).status_code == 200
    assert "started Friday" in inbox_for(sent, dz)[-1]["title"]


# ------------------------------------------------------------------ ringing: how fast and how long
def test_a_call_is_sent_at_high_priority_and_expires_after_a_minute(team, sent):
    a, t = team["amina"], team["tunde"]
    dt = Device(); sign_up(t, dt)
    a.c.post(a.url("/calls"), json={"kind": "video", "title": "Standup", "people": [uid(t)]})
    ring = [(m, dt.open(m["body"])) for m in sent]
    ring = [(m, n) for m, n in ring if n.get("kind") == "call"]
    assert len(ring) == 1
    m, n = ring[0]
    assert m["headers"]["Urgency"] == "high" and m["headers"]["TTL"] == "60"   # a phone that was off does not ring a minute late
    assert "ttl" not in n and n["urgency"] == "high" and n["tag"].startswith("meet-")


def test_a_chat_message_is_high_priority_and_marked_as_a_message(team, sent):
    a, t = team["amina"], team["tunde"]
    dt = Device(); sign_up(t, dt)
    rid = a.c.post(a.url("/talk/rooms"), json={"kind": "dm", "members": [uid(t)]}).json()["room"]["id"]
    assert a.c.post(a.url(f"/talk/rooms/{rid}/posts"), json={"body": "Are you there?"}).status_code == 200
    (n,) = inbox_for(sent, dt)
    assert n["kind"] == "message" and n["urgency"] == "high"
    (m,) = sent
    assert m["headers"]["Urgency"] == "high" and m["headers"]["TTL"] == "86400"   # a message can wait for a phone that is off


def test_work_given_to_someone_is_marked_as_work_and_high_priority(team, sent):
    a, t = team["amina"], team["tunde"]
    dt = Device(); sign_up(t, dt)
    a.push([{"k": "todo", "id": "t_r", "create": {"id": "t_r", "key": "AK-1", "title": "Count the stock", "desc": "", "status": "todo", "priority": "medium",
             "assignee": {"type": "person", "id": uid(t)}, "due": None, "space": None, "comments": [], "log": [], "created": 1, "updated": 1}}])
    (n,) = inbox_for(sent, dt)
    assert n["kind"] == "work" and n["urgency"] == "high"
