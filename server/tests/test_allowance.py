"""The monthly AI allowance set on /admin: counted in tokens on the server's own key, per person or for everybody."""
from test_admin_access import boss, code  # noqa: F401  (boss is a fixture)
from test_agent import claude, send, text, tool, wait_done  # noqa: F401  (claude is a fixture)

from aiki.services import access


def reply(words, tokens):
    return {**text(words), "usage": {"input_tokens": tokens - 100, "output_tokens": 100}}


def answer(who, chat):
    assert send(who, "hello", chat=chat).status_code == 200
    return wait_done(who, chat)["msgs"][-1]


def person(boss, who):
    return next(p for p in boss.c.get("/api/admin/people").json()["people"] if p["id"] == who.user["id"])


def change(boss, who, allowance):
    return boss.c.patch(f"/api/admin/people/{who.user['id']}", json={"allowance": allowance})


def test_tokens_are_counted_and_a_used_up_allowance_stops_the_next_message(boss, signup, claude):
    kemi = signup("kemi@example.com", "Kemi")
    assert change(boss, kemi, 5000).status_code == 200
    claude.answers = [reply("One", 3000), reply("Two", 3000)]
    assert answer(kemi, "c_1")["text"] == "One" and answer(kemi, "c_2")["text"] == "Two"   # 6,000 of 5,000: the second one started under the limit
    assert (person(boss, kemi)["aiTokens"], person(boss, kemi)["aiRequests"]) == (6000, 2)
    m = answer(kemi, "c_3")
    assert access.UNAVAILABLE in str(m) and len(claude.requests) == 2   # nothing was sent to the AI

    change(boss, kemi, 100_000)   # raised: it works again
    claude.answers = [reply("Three", 3000)]
    assert answer(kemi, "c_4")["text"] == "Three"


def test_everybodys_allowance_a_persons_own_and_no_limit(boss, signup, claude):
    kemi, tunde = signup("kemi@example.com", "Kemi"), signup("tunde@example.com", "Tunde")
    assert boss.c.put("/api/admin/allowance", json={"allowance": 1000}).json() == {"allowanceForAll": 1000}
    change(boss, tunde, -1)
    claude.answers = [reply(w, 4000) for w in ("a", "b", "c", "d", "e")]
    answer(kemi, "c_1")
    assert access.UNAVAILABLE in str(answer(kemi, "c_2"))                      # everybody's applies to her
    answer(tunde, "c_1")
    assert answer(tunde, "c_2")["text"] == "c"                                  # unlimited
    answer(boss, "c_1")
    assert answer(boss, "c_2")["text"] == "e"                                   # an admin is never limited
    change(boss, tunde, None)
    assert access.UNAVAILABLE in str(answer(tunde, "c_3"))
    assert boss.c.put("/api/admin/allowance", json={"allowance": None}).json() == {"allowanceForAll": None}


def test_a_job_that_has_started_is_allowed_to_finish(boss, signup, claude):
    kemi = signup("kemi@example.com", "Kemi")
    change(boss, kemi, 1000)
    claude.answers = [{**tool(("list_todos", {})), "usage": {"input_tokens": 5000}}, reply("Done", 5000)]
    assert answer(kemi, "c_1")["text"] == "Done"


def test_only_sensible_numbers_and_only_from_an_admin(boss, signup):
    kemi = signup("kemi@example.com", "Kemi")
    assert change(boss, kemi, 5).status_code == 422 and code(boss.c.put("/api/admin/allowance", json={"allowance": -1})) == (422, "bad_allowance")
    assert kemi.c.put("/api/admin/allowance", json={"allowance": 5000}).status_code == 404
    change(boss, kemi, 2000)
    boss.c.patch(f"/api/admin/people/{kemi.user['id']}", json={"off": []})   # other changes leave the number alone
    assert person(boss, kemi)["allowance"] == 2000
