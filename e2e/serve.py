"""Runs the real Aiki server for browser tests, with Claude, Google and Paystack replaced by scripted fakes.
Extra test-only routes live under /__e2e and exist only in this launcher."""
import json, os, re, sys, threading, time, hashlib, hmac
from pathlib import Path
from urllib.parse import parse_qs

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
PORT = int(os.environ.get("PORT", "8765"))
DB = os.environ.get("E2E_DB", "postgresql://aiki@localhost:5433/aiki_e2e")
# The app may connect through a pooler (e.g. PgBouncer in transaction mode, standing in for Supabase's) while the
# database itself is created directly on DB.
APP_DB = os.environ.get("E2E_APP_DB", DB)
SECRET = "sk_test_e2e"
# VERCEL_SIM=1: run as on Vercel. The app goes through a stand-in for Vercel's runtime (server/tests/vercel_sim.py),
# thread pools refuse work, and a "cron" thread calls /api/internal/tick like Supabase Cron would.
SIM = os.environ.get("VERCEL_SIM") == "1"
CRON = "e2e-cron-secret-0123456789"
if SIM:
    os.environ.update(SERVERLESS="true", CRON_SECRET=CRON)
os.environ.update(ENV="dev", DATABASE_URL=APP_DB, SECRET_KEY="e2e-secret-key-e2e-secret-key-e2e-secret-key", BASE_URL=f"http://localhost:{PORT}",
                  STORAGE_DIR="/tmp/aiki-e2e-files", RUN_SCHEDULER="true", SCHEDULER_INTERVAL="2", ANTHROPIC_API_KEY="sk-ant-e2e",
                  GOOGLE_CLIENT_ID="cid.apps.googleusercontent.com", GOOGLE_CLIENT_SECRET="gsecret", PAYSTACK_SECRET_KEY=SECRET,
                  PAYSTACK_PLAN_PLUS="PLN_plus", PAYSTACK_PLAN_BUSINESS="PLN_biz", WEB_FILE=str(ROOT / "web/dist/aiki.html"), SMTP_HOST="", FREE_FOR_ALL=os.environ.get("FREE_FOR_ALL", "false"), REQUIRE_EMAIL_VERIFICATION=os.environ.get("REQUIRE_EMAIL_VERIFICATION", "false"))

import httpx, psycopg  # noqa: E402

admin = DB.rsplit("/", 1)[0] + "/postgres"
with psycopg.connect(admin, autocommit=True) as c:
    name = DB.rsplit("/", 1)[1]
    c.execute(f"drop database if exists {name} with (force)")
    c.execute(f"create database {name}")
import shutil  # noqa: E402
shutil.rmtree("/tmp/aiki-e2e-files", ignore_errors=True)
if os.environ.get("STORAGE_BACKEND") == "s3":  # a fresh bucket for every run
    import boto3  # noqa: E402
    _s3 = boto3.client("s3", endpoint_url=os.environ["S3_ENDPOINT_URL"], region_name=os.environ.get("S3_REGION") or "us-east-1",
                       aws_access_key_id=os.environ["S3_ACCESS_KEY"], aws_secret_access_key=os.environ["S3_SECRET_KEY"])
    try:
        for o in _s3.list_objects_v2(Bucket=os.environ["S3_BUCKET"]).get("Contents", []):
            _s3.delete_object(Bucket=os.environ["S3_BUCKET"], Key=o["Key"])
    except Exception:  # noqa: BLE001
        _s3.create_bucket(Bucket=os.environ["S3_BUCKET"])

from aiki.services import agent, applications, applyforms, browseagent, cloudbrowser, google, paystack, mailer, zoho  # noqa: E402

CLAUDE_LOG: list[dict] = []
DELAY = float(os.environ.get("CLAUDE_DELAY", "0.4"))


def claude(req: httpx.Request):
    body = json.loads(req.content)
    CLAUDE_LOG.append(body)
    time.sleep(DELAY)
    msgs = body["messages"]
    last = msgs[-1]
    names = [x.get("name") for x in body.get("tools", [])]
    if "act" in names:
        return cloud_step(msgs[0]["content"])
    if "report_call" in names:
        return call_report(msgs[0]["content"])
    if "make_deck" in names and str(body.get("system", "")).startswith("You make the pitch deck for one application"):
        return httpx.Response(200, json={"stop_reason": "tool_use", "content": [{"type": "tool_use", "id": "tu_d", "name": "make_deck", "input": {"slides": [
            {"layout": "cover", "title": "Acme Health", "subtitle": "For the Agent Prize"}, {"layout": "closing", "title": "Thank you"}]}}]})
    if "new_answer" in names:
        return httpx.Response(200, json={"stop_reason": "tool_use", "content": [{"type": "tool_use", "id": "tu_n", "name": "new_answer", "input": {
            "value": "Records that travel with the patient, clinic to clinic."}}]})
    if "suggest_answers" in names or "fill_application" in names or "add_calls" in names or "match_replies" in names or "found_call" in names:
        return apply_claude(names, msgs[0]["content"])
    if last["role"] == "user" and isinstance(last["content"], list) and last["content"] and last["content"][0].get("type") == "tool_result":
        return httpx.Response(200, json={"stop_reason": "end_turn", "content": [{"type": "text", "text": "All done. I took care of that for you."}]})
    txt = last["content"] if isinstance(last["content"], str) else " ".join(b.get("text", "") for b in last["content"] if isinstance(b, dict))
    low = txt.lower()
    def tu(name, inp, pre=None):
        return httpx.Response(200, json={"stop_reason": "tool_use", "content": ([{"type": "text", "text": pre}] if pre else []) + [{"type": "tool_use", "id": "tu_1", "name": name, "input": inp}]})
    if "add a to-do" in low or "add a todo" in low:
        return tu("create_todo", {"title": "Call the supplier about rice", "priority": "high"}, "Adding that now.")
    if "routine" in low:
        return tu("create_routine", {"name": "Morning brief", "instruction": "Summarise my open to-dos", "frequency": "daily", "time": "08:00"})
    if "email" in low:
        return tu("request_email_approval", {"to": "tunde@example.com", "to_name": "Tunde", "subject": "Rice order", "body": "Hi Tunde,\n\nPlease confirm the rice order.\n\nThanks"})
    if "document" in low:
        return tu("create_file", {"name": "Plan.md", "content": "# Plan\n\n- Order rice\n- Call Tunde\n"})
    if "summarise my open" in low or "routine run" in low:
        return httpx.Response(200, json={"stop_reason": "end_turn", "content": [{"type": "text", "text": "You have open to-dos to work through today."}]})
    return httpx.Response(200, json={"stop_reason": "end_turn", "content": [{"type": "text", "text": "Hello! I am your Aiki helper. Tell me what to do."}]})


def cloud_step(content):
    """One look at the pretend website's form in the cloud browser."""
    filled = "filled" in content.split("DONE SO FAR:")[1].split("\n")[0]
    out = ({"actions": [], "state": "filled", "say": "Name filled. The promise box and Submit are yours."} if filled else
           {"actions": [{"do": "type", "n": 1, "value": "Ada Obi"}], "state": "working", "say": "Filling your name"})
    return httpx.Response(200, json={"stop_reason": "tool_use", "content": [{"type": "tool_use", "id": "tu_b", "name": "act", "input": out}]})


class CloudSocket:
    """The one tab of a pretend cloud browser."""

    def __init__(self):
        self.out = []

    def send(self, raw):
        m = json.loads(raw)
        method, js = m["method"], m["params"].get("expression", "")
        result = {}
        if method == "Target.getTargets":
            result = {"targetInfos": [{"type": "page", "targetId": "p1"}]}
        elif method == "Target.attachToTarget":
            result = {"sessionId": "cdp1"}
        elif method == "Cloudflare.getLiveView":
            result = {"devtoolsFrontendUrl": "https://live.example.org/view"}
        elif js == browseagent.SNAPSHOT:
            result = {"result": {"value": {"url": "https://grants.example.org/agent-prize", "title": "Apply", "text": "Form", "frames": [], "captcha": False,
                                           "fields": [{"n": 1, "type": "text", "label": "Full name", "value": ""}], "press": [{"n": 2, "text": "Submit", "submits": True}]}}}
        elif method == "Runtime.evaluate":
            result = {"result": {"value": True}}
        self.out.append(json.dumps({"id": m["id"], "result": result}))

    def recv(self, timeout=None):
        return self.out.pop(0)

    def close(self):
        pass


cloudbrowser.http_client = lambda: httpx.Client(transport=httpx.MockTransport(
    lambda r: httpx.Response(200, json={"sessionId": "s1"} if r.method == "POST" else {})))
cloudbrowser.connect_socket = lambda url, headers: CloudSocket()


def call_report(content):
    """What reading a call's pages finds. Only the "agent-prize" link has rules, questions and a deck to send."""
    link = content.split("LINK: ")[1].split("\n")[0]
    report = {"fit": "unsure", "rules": [], "ai_rule": "none_found", "needs": [], "fields": []}
    if "agent-prize" in link:
        report = {"title": "Agent Prize", "deadline": "2099-05-01", "fit": "unsure", "official": True, "summary": "A prize for health records teams.",
                  "rules": [{"rule": "Registered company", "meets": "unknown"}], "ai_rule": "none_found",
                  "needs": [{"kind": "deck", "text": "A pitch deck of up to 10 slides", "required": True}], "deck_max_slides": 10,
                  "fields": [{"title": "Full name", "type": "short"}], "ask": [{"question": "Is your company registered?", "why": "Only registered companies may apply"}]}
    return httpx.Response(200, json={"stop_reason": "tool_use", "content": [
        {"type": "web_fetch_tool_result", "content": {"type": "web_fetch_result", "url": link}},
        {"type": "tool_use", "id": "tu_c", "name": "report_call", "input": report}]})


def apply_claude(names, content):
    """The Applications page: a drafted form, a search result and a matched reply."""
    def use(name, data):
        return httpx.Response(200, json={"stop_reason": "tool_use", "content": [{"type": "tool_use", "id": "tu_a", "name": name, "input": data}]})
    if "suggest_answers" in names:
        asked = content.split("THE QUESTIONS:")[-1]
        return use("suggest_answers", {"answers": [{"n": int(n), "answer": "None yet: [fill this in] pilot users so far.", "source": "advice",
                                                    "note": "Say the number if you have one."} for n in re.findall(r"^(\d+)\. .*customers", asked, re.M)]})
    if "fill_application" in names and "Website Grant" in content:
        fields = json.loads(content[content.index("THE FORM:") + 9:].strip())["fields"]
        want = {"Full name": "Ada Obi", "Describe your solution": "Records that follow the patient.", "Country": "Nigeria", "Which stage are you at?": "Pilot",
                "Email": "ada@example.com", "Team size": "4", "Your story": "We started in 2026.", "Website": "https://example.org"}
        out = [{"field_id": f["id"], "value": want[f["title"]]} for f in fields if f["title"] in want]
        out += [{"field_id": f["id"], "values": ["Health", "Finance"]} for f in fields if f["title"] == "Sectors"]
        out += [{"field_id": f["id"], "values": [f["options"][0]]} for f in fields if f["title"].startswith("I agree")]   # must be ignored
        return use("fill_application", {"title": "Website Grant", "deadline": "", "answers": out, "questions": []})
    if "fill_application" in names:
        answered = "PAYING-CUSTOMERS" in content or "None yet" in content
        return use("fill_application", {"title": "Seed Fund 2027", "deadline": "2027-01-30", "answers": [
            {"field_id": "f1", "value": "Ada Obi"}, {"field_id": "f2", "value": "Records that follow the patient between clinics. Used by 40 clinics."},
            {"field_id": "f3", "value": "Pilot"}, {"field_id": "f5", "values": ["Health"]}] + ([{"field_id": "f4", "value": "None yet"}] if answered else []),
            "questions": [] if answered else [{"question": "How many customers pay you today?", "field_ids": ["f4"], "why": "The form asks for it."}]})
    if "found_call" in names:
        return httpx.Response(200, json={"stop_reason": "tool_use", "content": [
            {"type": "web_search_tool_result", "content": [{"url": "https://grants.example.org/health-prize"}]},
            {"type": "tool_use", "id": "t9", "name": "found_call", "input": {"found": True, "title": "Health Prize 2027", "link": "https://grants.example.org/health-prize",
                                                                         "deadline": "2027-03-01", "applicants": "individual", "summary": "A prize for health ideas."}}]})
    if "add_calls" in names:
        return httpx.Response(200, json={"stop_reason": "tool_use", "content": [
            {"type": "web_search_tool_result", "content": [{"url": "https://grants.example.org/list"}]},
            {"type": "tool_use", "id": "tu_b", "name": "add_calls", "input": {"calls": [
                {"title": "Health Innovation Challenge", "link": "https://grants.example.org/health", "deadline": "2027-02-15", "why": "Grant for health startups in Africa. No equity."}]}}]})
    ids = re.findall(r'"id": "(ap_[a-f0-9]+)"', content)
    first = re.search(r'"id": "([A-Za-z0-9_-]+)"', content.split("EMAILS:")[-1])
    return use("match_replies", {"matches": [{"email_id": first.group(1) if first else "", "application_id": ids[0], "kind": "shortlisted",
                                              "summary": "You are shortlisted. Send your pitch video by 5 January.", "due": "2027-01-05"}] if ids else []})


def fform(req: httpx.Request):
    if req.url.host == "forms.gle":
        return httpx.Response(302, headers={"location": "https://docs.google.com/forms/d/e/1FAIpQLSe2e/viewform?usp=send_form"})
    def q(i, title, kind, entry, options=None, required=1):
        return [i, title, None, kind, [[entry, [[o, None, None, None, 0] for o in options] if options else None, required]]]
    items = [q(1, "Full name", 0, 101), q(2, "Describe your solution", 1, 102), q(3, "Stage", 2, 103, ["Idea", "Pilot", "Revenue"]),
             q(4, "How many paying customers do you have?", 0, 104), q(5, "Sectors", 4, 105, ["Health", "Education", "Finance"], 0),
             q(6, "I agree to the terms and conditions", 4, 106, ["I agree"]), q(7, "Upload your pitch deck", 13, 107)]
    data = [None, ["Apply by 30 January.", items, None, None, None, None, None, None, "Seed Fund 2027"], "/forms", "Seed Fund 2027"]
    return httpx.Response(200, text=f"<script>var FB_PUBLIC_LOAD_DATA_ = {json.dumps(data)};</script>")


def fzoho(req: httpx.Request):
    path = req.url.path
    if path.endswith("/revoke"):
        return httpx.Response(200, json={})
    if path == "/oauth/v2/token":
        if b"code=1000.expired" in req.content:
            return httpx.Response(200, json={"error": "invalid_code"})
        return httpx.Response(200, json={"access_token": "a", "refresh_token": "r"})
    if path == "/api/accounts":
        return httpx.Response(200, json={"data": [{"accountId": "55", "primaryEmailAddress": "ada@company.example"}]})
    if path.endswith("/folders"):
        return httpx.Response(200, json={"data": [{"folderId": "11", "folderType": "Inbox"}]})
    if path.endswith("/view"):
        return httpx.Response(200, json={"data": [{"messageId": "7000001", "subject": "You are shortlisted", "sender": "Team", "fromAddress": "team@example.org",
                                                   "receivedTime": str(int(time.time() * 1000) - 60000), "summary": "s"}]})
    return httpx.Response(200, json={"data": {"content": "<p>Congratulations, you are shortlisted.</p>"}})


zoho.http = lambda: httpx.Client(transport=httpx.MockTransport(fzoho))
applyforms.web_client = lambda: httpx.Client(transport=httpx.MockTransport(fform), follow_redirects=False)
agent.http_client = lambda: httpx.Client(base_url="https://api.anthropic.com", transport=httpx.MockTransport(claude), timeout=30)

GOOGLE_CALLS: list[str] = []
# Who Google says is signing in (for "Continue with Google"); tests change it through /__e2e/gsign.
GSIGN: dict = {"sub": "g-e2e-1", "email": "e2e.user@gmail.com", "email_verified": True, "name": "Gina Google"}


DRIVE_FILES = {"e2edoc00001": {"id": "e2edoc00001", "name": "Product plan", "mimeType": "application/vnd.google-apps.document"},
               "e2esheet001": {"id": "e2esheet001", "name": "Budget 2027", "mimeType": "application/vnd.google-apps.spreadsheet"},
               "e2etext0001": {"id": "e2etext0001", "name": "notes.txt", "mimeType": "text/plain"}}


def fgoogle(req: httpx.Request):
    u = str(req.url)
    GOOGLE_CALLS.append(req.method + " " + u.split("?")[0])
    if u.startswith("https://oauth2.googleapis.com/token"):
        form = parse_qs(req.content.decode())
        if form.get("grant_type") == ["refresh_token"]:
            return httpx.Response(200, json={"access_token": "ya29.refreshed", "expires_in": 3600})
        if form.get("code") == ["drivefile"]:  # a person who approved only the picked-files Drive permission
            return httpx.Response(200, json={"access_token": "ya29.first", "refresh_token": "1//r", "expires_in": 3600,
                                             "scope": "openid https://www.googleapis.com/auth/userinfo.email https://www.googleapis.com/auth/drive.file"})
        return httpx.Response(200, json={"access_token": "ya29.first", "refresh_token": "1//r", "expires_in": 3600,
                                         "scope": "openid https://www.googleapis.com/auth/userinfo.email https://www.googleapis.com/auth/gmail.send https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/calendar.events.readonly https://www.googleapis.com/auth/calendar.readonly https://www.googleapis.com/auth/drive.readonly"})
    if "openidconnect" in u:
        return httpx.Response(200, json={"email": GSIGN["email"], "sub": GSIGN["sub"], "email_verified": GSIGN["email_verified"], "name": GSIGN["name"]})
    if u.startswith("https://oauth2.googleapis.com/revoke"):
        return httpx.Response(200, json={})
    base = u.split("?")[0]
    if base.endswith("/users/me/messages") and req.method == "GET":
        return httpx.Response(200, json={"messages": [{"id": "mail00000001"}]})
    if base.endswith("/messages/mail00000001"):
        return httpx.Response(200, json={"snippet": "You are shortlisted", "payload": {"headers": [
            {"name": "From", "value": "Seed Fund <team@seedfund.example>"}, {"name": "Subject", "value": "Your application to Seed Fund 2027"}]}})
    if u.endswith("/messages/send"):
        return httpx.Response(200, json={"id": "sent1"})
    m = re.match(r"https://www\.googleapis\.com/drive/v3/files/([A-Za-z0-9_-]+)$", u.split("?")[0])
    if m and m.group(1) in DRIVE_FILES:  # Google only answers for files the person really picked
        return httpx.Response(200, json=DRIVE_FILES[m.group(1)])
    return httpx.Response(404, json={})


google.http = lambda: httpx.Client(transport=httpx.MockTransport(fgoogle), timeout=30)

REFS: dict[str, dict] = {}


def fpaystack(req: httpx.Request):
    body = json.loads(req.content) if req.content else None
    if req.url.path == "/transaction/initialize":
        REFS[body["reference"]] = body
        return httpx.Response(200, json={"status": True, "data": {"authorization_url": "https://checkout.paystack.com/e2e?ref=" + body["reference"], "reference": body["reference"]}})
    if req.url.path.startswith("/transaction/verify/"):
        ref = req.url.path.rsplit("/", 1)[1]
        b = REFS.get(ref)
        if not b:
            return httpx.Response(404, json={"status": False, "message": "Transaction not found"})
        return httpx.Response(200, json={"status": True, "data": {"id": 91, "reference": ref, "status": "success", "amount": b["amount"], "currency": "NGN",
                                                                   "customer": {"customer_code": "CUS_e2e"}, "metadata": b["metadata"]}})
    if req.url.path == "/subscription/disable":
        return httpx.Response(200, json={"status": True})
    if req.url.path.endswith("/manage/link"):
        return httpx.Response(200, json={"status": True, "data": {"link": "https://paystack.com/manage/e2e"}})
    return httpx.Response(404, json={"status": False})


paystack.http = lambda: httpx.Client(base_url="https://api.paystack.co", transport=httpx.MockTransport(fpaystack), headers={"Authorization": f"Bearer {SECRET}"}, timeout=30)

from aiki.main import app  # noqa: E402


@app.get("/__e2e/outbox")
def outbox():
    return mailer.OUTBOX


@app.get("/__e2e/claude")
def claude_log():
    return CLAUDE_LOG


@app.get("/__e2e/google")
def google_log():
    return GOOGLE_CALLS


@app.post("/__e2e/gsign")
def gsign(payload: dict):
    GSIGN.update(payload)
    return GSIGN


@app.post("/__e2e/webhook")
def webhook(payload: dict):
    """Signs an event like Paystack would and delivers it to the real webhook route (sync so it runs off the event loop)."""
    raw = json.dumps(payload).encode()
    sig = hmac.new(SECRET.encode(), raw, hashlib.sha512).hexdigest()
    with httpx.Client(base_url=f"http://localhost:{PORT}") as c:
        r = c.post("/api/billing/webhook", content=raw, headers={"x-paystack-signature": sig, "content-type": "application/json"})
    return {"status": r.status_code}


if __name__ == "__main__":
    import uvicorn
    served = app
    if SIM:
        sys.path.insert(0, str(ROOT / "server" / "tests"))
        from vercel_sim import RefusingPool, VercelSim
        agent.POOL = RefusingPool()
        from aiki.services import scheduler
        scheduler.POOL = RefusingPool()
        applications.POOL = RefusingPool()
        mailer._POOL = RefusingPool()
        served = VercelSim(app, max_seconds=float(os.environ.get("SIM_MAX_SECONDS", "300")))

        @app.get("/__e2e/sim")
        def sim_stats():
            return served.stats

        def cron():  # Supabase Cron stand-in (every 2 s here so tests do not wait)
            time.sleep(3)
            while True:
                try:
                    httpx.post(f"http://127.0.0.1:{PORT}/api/internal/tick", headers={"Authorization": f"Bearer {CRON}"}, timeout=30)
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(2)
        threading.Thread(target=cron, daemon=True).start()
        print(f"Vercel simulation on :{PORT} (live={os.environ.get('LIVE_UPDATES', 'sse')}, storage={os.environ.get('STORAGE_BACKEND', 'local')}, db={APP_DB})", flush=True)
    uvicorn.run(served, host="127.0.0.1", port=PORT, log_level="warning")
