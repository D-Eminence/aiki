"""ALLOW_OWN_API_KEY off (the server default): nobody can add a Claude key; the platform key does the work."""
from aiki.config import get_settings
from test_agent import claude, send, text, wait_done  # noqa: F401

MINE = "sk-ant-my-own-key-123456789"


def test_config_hides_the_key_option(me, client, monkeypatch):
    monkeypatch.setattr(get_settings(), "allow_own_key", False)
    assert client.get("/api/config").json()["ownKey"] is False
    monkeypatch.setattr(get_settings(), "allow_own_key", True)
    assert client.get("/api/config").json()["ownKey"] is True


def test_adding_a_key_is_refused_but_other_settings_work(me, monkeypatch):
    monkeypatch.setattr(get_settings(), "allow_own_key", False)
    r = me.c.put(me.url("/ai"), json={"key": MINE})
    assert r.status_code == 403 and r.json()["error"]["code"] == "own_key_off"
    assert me.c.put(me.url("/ai"), json={"key": "hello"}).status_code == 403  # no hints about what a valid key looks like
    assert me.c.put(me.url("/ai"), json={"model": "claude-haiku-5-5", "webSearch": True}).status_code == 200
    assert me.c.put(me.url("/ai"), json={"key": ""}).status_code == 200  # removing is always fine
    assert me.snap()["ai"]["ownKey"] is False


def test_a_key_saved_earlier_is_ignored(me, claude, monkeypatch):
    assert me.c.put(me.url("/ai"), json={"key": MINE}).status_code == 200  # saved while it was allowed
    assert me.snap()["ai"]["ownKey"] is True
    monkeypatch.setattr(get_settings(), "allow_own_key", False)
    s = me.snap()
    assert s["ai"]["ownKey"] is False and s["usage"]["platformKey"] is True
    claude.answers = [text("hi")]
    send(me, "hello")
    wait_done(me)
    assert claude.requests[0]["headers"]["x-api-key"] == "sk-ant-platform-key-000000"  # the platform key, not theirs


def test_without_a_platform_key_a_saved_key_does_not_turn_the_ai_on(me, monkeypatch):
    assert me.c.put(me.url("/ai"), json={"key": MINE}).status_code == 200
    monkeypatch.setattr(get_settings(), "allow_own_key", False)
    assert me.snap()["ai"]["enabled"] is False
    r = send(me)
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_ai"


def test_switch_is_read_from_the_documented_env_name(monkeypatch):
    """The README and .env.example call it ALLOW_OWN_API_KEY; the shorter ALLOW_OWN_KEY works too."""
    from aiki.config import Settings
    monkeypatch.delenv("ALLOW_OWN_API_KEY", raising=False)
    monkeypatch.delenv("ALLOW_OWN_KEY", raising=False)
    assert Settings(_env_file=None).allow_own_key is False
    monkeypatch.setenv("ALLOW_OWN_API_KEY", "true")
    assert Settings(_env_file=None).allow_own_key is True
    monkeypatch.delenv("ALLOW_OWN_API_KEY")
    monkeypatch.setenv("ALLOW_OWN_KEY", "true")
    assert Settings(_env_file=None).allow_own_key is True
