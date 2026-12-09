"""The Follow up ability: find overdue to-dos, chase politely (through the approval flow), and do not nag."""
import json

from helpers import todo
from test_agent import claude, send, text, tool, wait_done  # noqa: F401


def tool_results(claude, i):
    """The tool results Claude was shown in request number i."""
    return [json.loads(r["content"]) for r in claude.requests[i]["body"]["messages"][-1]["content"] if r["type"] == "tool_result"]


def seed(me):
    me.push([
        {"k": "todo", "id": "t_late", "create": todo("t_late", "Send the invoice to Kemi", key="AK-100", due="2020-01-10", priority="high")},
        {"k": "todo", "id": "t_later", "create": todo("t_later", "Renew the shop licence", key="AK-101", due="2020-01-20")},
        {"k": "todo", "id": "t_future", "create": todo("t_future", "Plan the party", key="AK-102", due="2999-01-01")},
        {"k": "todo", "id": "t_done", "create": todo("t_done", "Old finished job", key="AK-103", due="2020-01-01", status="done")},
        {"k": "todo", "id": "t_none", "create": todo("t_none", "No date at all", key="AK-104")},
    ])


def test_overdue_list_is_right(me, claude):
    seed(me)
    claude.answers = [tool(("list_overdue", {})), text("Two are late.")]
    send(me, "what is overdue?")
    wait_done(me)
    assert "list_overdue" in {t["name"] for t in claude.requests[0]["body"]["tools"]}
    r = tool_results(claude, 1)[0]
    assert [x["key"] for x in r["overdue"]] == ["AK-100", "AK-101"]  # the most late first; done, future and undated ones are left out
    assert r["overdue"][0]["daysLate"] > 2000 and r["overdue"][0]["assignedTo"] == "Amina Bello" and r["overdue"][0]["assigneeEmail"] == "amina@example.com"
    assert r["notShownBecauseChasedRecently"] == 0
    assert "Following up" in claude.requests[0]["body"]["system"]


def test_chasing_is_recorded_and_not_repeated(me, claude):
    seed(me)
    claude.answers = [tool(("request_email_approval", {"to": "amina@example.com", "to_name": "Amina", "subject": "Invoice for Kemi", "body": "Hi, the invoice for Kemi was due on 10 January. Could you tell me a new date?"}),
                           ("mark_followed_up", {"key": "AK-100", "note": "Asked for a new date (waiting for approval)"})),
                      text("I drafted a reminder for your OK.")]
    send(me, "chase the invoice")
    wait_done(me)
    s = me.snap()
    t = next(x for x in s["todos"] if x["key"] == "AK-100")
    assert t["followedUp"] > 0 and t["comments"][-1]["text"] == "Follow-up: Asked for a new date (waiting for approval)" and t["comments"][-1]["who"] == {"type": "helper", "id": "aiki"}
    assert s["approvals"][0]["state"] == "pending" and s["approvals"][0]["kind"] == "email"  # nothing was sent
    assert any("Followed up" in a["text"] for a in s["activity"])
    # asking again straight away: AK-100 rests, AK-101 is still listed
    claude.answers = [tool(("list_overdue", {})), tool(("list_overdue", {"skip_recent_days": 0})), text("ok")]
    send(me, "anything else overdue?", chat="c_2")
    wait_done(me, "c_2")
    again = tool_results(claude, 3)[0]
    assert [x["key"] for x in again["overdue"]] == ["AK-101"] and again["notShownBecauseChasedRecently"] == 1
    everything = tool_results(claude, 4)[0]
    assert [x["key"] for x in everything["overdue"]] == ["AK-100", "AK-101"] and everything["overdue"][0]["lastChased"]


def test_unknown_key_and_bad_input(me, claude):
    claude.answers = [tool(("mark_followed_up", {"key": "AK-999"}), ("list_overdue", {"skip_recent_days": "lots"})), text("ok")]
    send(me, "x")
    wait_done(me)
    a, b = tool_results(claude, 1)
    assert a == {"error": "No to-do with that key"} and b["overdue"] == []


def test_helper_without_the_ability_has_no_chasing_tools(me, claude):
    me.push([{"k": "helper", "id": "aiki", "set": {"abilities": ["todo"]}}])
    claude.answers = [text("ok")]
    send(me, "hi")
    wait_done(me)
    names = {t["name"] for t in claude.requests[0]["body"]["tools"]}
    assert "list_overdue" not in names and "mark_followed_up" not in names
    assert "Following up" not in claude.requests[0]["body"]["system"]
