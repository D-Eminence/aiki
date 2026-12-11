"""The /admin dashboard: how Aiki is doing, for the people who run it.

Off by default. Set ADMIN_EMAILS (comma-separated) to switch it on. Only a signed-in person whose confirmed email is on that list gets
anything; everybody else, signed in or not, gets the same plain "Not found" as for any address that does not exist.

It shows totals and trends, never what people wrote or stored, and never a token or a key. Recent sign-ups show a masked email.
`/admin` is a fixed page with no data in it; the numbers come from `/api/admin/overview`, which does the checking.
"""
from __future__ import annotations

import base64
import hashlib
import os
import sys
import time
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy import case, distinct, func, select
from sqlalchemy.orm import Session

from .. import __version__, metrics
from ..config import get_settings
from ..db import get_db
from ..deps import current_user
from ..models import AuthSession, Call, Connection, Entity, Membership, Room, RoomPost, StoredFile, UsageDay, User, Workspace, utcnow

router = APIRouter(tags=["admin"])


def _not_found() -> HTTPException:
    return HTTPException(404, detail={"code": "not_found", "message": "Not found."})


def admin_on() -> None:
    if not get_settings().admin_set:
        raise _not_found()


def admin_user(_on: None = Depends(admin_on), user: User = Depends(current_user)) -> User:
    if user.email.lower() not in get_settings().admin_set or not user.email_verified:
        raise _not_found()  # the same answer as for an address that does not exist
    return user


def mask(email: str) -> str:
    name, _, dom = email.partition("@")
    return (name[:1] + "***" if name else "***") + "@" + dom


def _n(db: Session, stmt) -> int:
    return int(db.execute(stmt).scalar() or 0)


def _ping(db: Session) -> list[float]:
    out = []
    for _ in range(5):
        t = time.perf_counter()
        db.execute(select(1)).scalar()
        out.append(round((time.perf_counter() - t) * 1000, 1))
    return out


def _migration() -> dict:
    try:
        from pathlib import Path
        from alembic.config import Config
        from alembic.script import ScriptDirectory
        from ..db import engine
        root = Path(__file__).resolve().parent.parent.parent
        cfg = Config(str(root / "alembic.ini"))
        cfg.set_main_option("script_location", str(root / "migrations"))
        head = ScriptDirectory.from_config(cfg).get_current_head()
        with engine().connect() as c:
            cur = [r[0] for r in c.exec_driver_sql("select version_num from alembic_version")]
        return {"current": cur[0] if cur else None, "head": head, "ok": cur == [head]}
    except Exception:  # noqa: BLE001
        return {"current": None, "head": None, "ok": None}


@router.get("/api/admin/overview")
def overview(_: User = Depends(admin_user), db: Session = Depends(get_db)):
    from ..services import google
    st = get_settings()
    now = utcnow()
    d1, d7, d30 = now - timedelta(days=1), now - timedelta(days=7), now - timedelta(days=30)
    flag = lambda cond: func.sum(case((cond, 1), else_=0))  # noqa: E731

    u = db.execute(select(func.count(User.id), flag(User.email_verified.is_(True)), flag(User.google_sub.is_not(None)), flag(User.disabled.is_(True)),
                          flag(User.created_at >= d1), flag(User.created_at >= d7), flag(User.created_at >= d30),
                          flag(User.last_login_at >= d1), flag(User.last_login_at >= d7))).one()
    users = {"total": int(u[0] or 0), "confirmed": int(u[1] or 0), "google": int(u[2] or 0), "disabled": int(u[3] or 0),
             "new1d": int(u[4] or 0), "new7d": int(u[5] or 0), "new30d": int(u[6] or 0), "signedIn1d": int(u[7] or 0), "signedIn7d": int(u[8] or 0)}

    day0 = (now - timedelta(days=13)).replace(hour=0, minute=0, second=0, microsecond=0)
    buckets = {(day0 + timedelta(days=i)).strftime("%Y-%m-%d"): 0 for i in range(14)}
    for (t,) in db.execute(select(User.created_at).where(User.created_at >= day0)):
        k = t.strftime("%Y-%m-%d")
        if k in buckets:
            buckets[k] += 1

    plans = {p: int(n) for p, n in db.execute(select(Workspace.plan, func.count(Workspace.id)).group_by(Workspace.plan))}
    ents = {k: int(n) for k, n in db.execute(select(Entity.kind, func.count()).where(Entity.deleted.is_(False)).group_by(Entity.kind))}
    calls = {k: int(n) for k, n in db.execute(select(Call.status, func.count(Call.id)).group_by(Call.status))}
    conns: dict[str, dict] = {}
    for c in db.scalars(select(Connection)):
        e = conns.setdefault(c.app_id, {"connected": 0, "needsReconnect": 0, "broader": 0})
        if c.state == "on":
            e["connected"] += 1
            if google.holds_broader(c):
                e["broader"] += 1
        else:
            e["needsReconnect"] += 1
    today = now.strftime("%Y-%m-%d")
    week = (now - timedelta(days=6)).strftime("%Y-%m-%d")
    used_today = _n(db, select(func.sum(UsageDay.used)).where(UsageDay.day == today))
    used_week = _n(db, select(func.sum(UsageDay.used)).where(UsageDay.day >= week))
    files = db.execute(select(func.count(), func.sum(StoredFile.size))).one()
    recent = [{"name": x.name or "", "email": mask(x.email), "at": int(x.created_at.timestamp() * 1000), "confirmed": bool(x.email_verified), "google": bool(x.google_sub)}
              for x in db.scalars(select(User).order_by(User.created_at.desc()).limit(10))]
    ping = _ping(db)
    return {
        "now": int(now.timestamp() * 1000), "version": __version__, "env": st.env, "serverless": st.is_serverless,
        "region": os.environ.get("VERCEL_REGION", ""), "python": sys.version.split()[0],
        "users": users, "signups": [{"day": k, "n": v} for k, v in buckets.items()],
        "workspaces": {"total": sum(plans.values()), "byPlan": plans, "members": _n(db, select(func.count()).select_from(Membership))},
        "sessions": {"active1d": _n(db, select(func.count(distinct(AuthSession.user_id))).where(AuthSession.revoked_at.is_(None), AuthSession.expires_at > now, AuthSession.last_used_at >= d1)),
                     "active7d": _n(db, select(func.count(distinct(AuthSession.user_id))).where(AuthSession.revoked_at.is_(None), AuthSession.expires_at > now, AuthSession.last_used_at >= d7))},
        "content": {"items": ents, "files": int(files[0] or 0), "fileBytes": int(files[1] or 0), "rooms": _n(db, select(func.count()).select_from(Room)),
                    "posts": _n(db, select(func.count()).select_from(RoomPost)), "posts1d": _n(db, select(func.count()).select_from(RoomPost).where(RoomPost.created_at >= d1)),
                    "calls": calls, "calls7d": _n(db, select(func.count()).select_from(Call).where(Call.created_at >= d7))},
        "helperActions": {"today": used_today, "last7d": used_week},
        "google": conns,
        "recent": recent,
        "health": {"dbPingMs": ping, "dbPingMedianMs": sorted(ping)[len(ping) // 2], "migration": _migration()},
        "latency": metrics.summary(),
        "settings": {"googleSignIn": st.google_enabled, "googleReadAccess": bool(st.google_read_access), "googleDrive": google.drive_mode(),
                     "aiKey": bool(st.anthropic_api_key), "email": st.smtp_enabled, "payments": st.paystack_enabled,
                     "emailConfirmationRequired": bool(st.require_email_verification), "signupsOpen": bool(st.signups_enabled),
                     "storage": st.storage_backend, "liveUpdates": st.live_updates},
    }


CSS = """
:root{color-scheme:light dark;--page:#FAF8F4;--card:#fff;--hair:#E7E1D7;--ink:#1E1B18;--muted:#615B53;--brand:#3340A3;--ok:#1d7a46;--warn:#b25b00;--bad:#b3261e}
@media(prefers-color-scheme:dark){:root{--page:#14120f;--card:#1e1b18;--hair:#34302a;--ink:#f1ede6;--muted:#aaa397;--brand:#9aa5ff;--ok:#62c98f;--warn:#e8a24a;--bad:#ff8a80}}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
header{display:flex;flex-wrap:wrap;gap:8px 16px;align-items:center;justify-content:space-between;padding:14px 20px;border-bottom:1px solid var(--hair);background:var(--card)}
h1{font-size:18px;margin:0}h2{font-size:14px;margin:0 0 10px;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}
main{max-width:1100px;margin:0 auto;padding:20px;display:grid;gap:16px}
.grid{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(150px,1fr))}.two{display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr))}
.card{background:var(--card);border:1px solid var(--hair);border-radius:14px;padding:14px 16px;min-width:0}
.big{font-size:28px;font-weight:700;line-height:1.1}.sub{color:var(--muted);font-size:13px}
table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--hair);overflow-wrap:anywhere}th{color:var(--muted);font-weight:600}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.bars{display:flex;align-items:flex-end;gap:4px;height:90px}.bars i{flex:1;background:var(--brand);border-radius:3px 3px 0 0;min-height:2px;opacity:.85}
.ok{color:var(--ok)}.warn{color:var(--warn)}.bad{color:var(--bad)}button,a.btn{font:inherit;padding:8px 14px;border-radius:10px;border:1px solid var(--hair);background:var(--card);color:var(--ink);cursor:pointer;text-decoration:none;min-height:40px}
#msg{padding:40px 20px;text-align:center;color:var(--muted)}.pill{display:inline-block;padding:1px 8px;border-radius:99px;border:1px solid var(--hair);font-size:12px}
"""

JS = r"""
(function(){
var $=function(id){return document.getElementById(id)};
function el(t,c,x){var e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e}
function num(n){return n==null?'-':Number(n).toLocaleString()}
function ago(ms){var s=Math.round((Date.now()-ms)/1000);if(s<60)return s+' s ago';if(s<3600)return Math.round(s/60)+' min ago';if(s<86400)return Math.round(s/3600)+' h ago';return Math.round(s/86400)+' days ago'}
function bytes(n){if(n<1024)return n+' B';if(n<1048576)return (n/1024).toFixed(0)+' KB';if(n<1073741824)return (n/1048576).toFixed(1)+' MB';return (n/1073741824).toFixed(2)+' GB'}
function stat(label,val,sub){var c=el('div','card');c.appendChild(el('div','sub',label));c.appendChild(el('div','big',val));if(sub)c.appendChild(el('div','sub',sub));return c}
function table(head,rows,numCols){var t=el('table');var h=el('tr');head.forEach(function(x,i){h.appendChild(el('th',numCols&&numCols.indexOf(i)>=0?'n':'',x))});t.appendChild(h);
  rows.forEach(function(r){var tr=el('tr');r.forEach(function(x,i){var td=el('td',numCols&&numCols.indexOf(i)>=0?'n':'');if(x&&typeof x==='object'){if(x.cls)td.className+=(td.className?' ':'')+x.cls;x=x.t}td.textContent=x;tr.appendChild(td)});t.appendChild(tr)});return t}
function card(title,child){var c=el('div','card');c.appendChild(el('h2','',title));c.appendChild(child);return c}
function say(text,link){var m=$('msg');m.textContent=text+' ';if(link){var a=el('a','btn','Open Aiki');a.href=link;m.appendChild(a)}m.hidden=false;$('out').hidden=true}
function get(url){return fetch(url,{credentials:'same-origin',headers:{'X-Requested-With':'aiki-web'},cache:'no-store'})}
async function load(){
  var r=await get('/api/admin/overview');
  if(r.status===401){var rf=await fetch('/api/auth/refresh',{method:'POST',credentials:'same-origin',headers:{'X-Requested-With':'aiki-web'}});if(rf.ok)r=await get('/api/admin/overview')}
  if(r.status===401)return say('Sign in to Aiki first, then come back to this page.','/?app=1');
  if(!r.ok)return say('Not found.');
  var d=await r.json();paint(d)}
function paint(d){
  var o=$('out');o.textContent='';o.hidden=false;$('msg').hidden=true;
  var u=d.users,w=d.workspaces,c=d.content,L=d.latency,H=d.health;
  var g=el('div','grid');
  g.appendChild(stat('People',num(u.total),num(u.new1d)+' new today, '+num(u.new7d)+' this week'));
  g.appendChild(stat('Workspaces',num(w.total),num(w.members)+' memberships'));
  g.appendChild(stat('Active now',num(d.sessions.active1d),'in the last 24 h ('+num(d.sessions.active7d)+' in 7 days)'));
  g.appendChild(stat('Helper actions',num(d.helperActions.today),'today ('+num(d.helperActions.last7d)+' in 7 days)'));
  g.appendChild(stat('Calls',num(c.calls7d),'started in 7 days'));
  g.appendChild(stat('Team chat posts',num(c.posts1d),'today ('+num(c.posts)+' in all)'));
  o.appendChild(g);
  // speed
  var sp=el('div');
  var u200=L.apiUnder200==null?'no requests yet':L.apiUnder200+'% of API requests answered in under 200 ms';
  sp.appendChild(el('div','big',L.apiP50+' ms'));sp.appendChild(el('div','sub','typical API answer on this server instance (p50); slowest 1 in 20: '+L.apiP95+' ms. '+u200+'.'));
  sp.appendChild(el('div','sub','Database round trip: '+H.dbPingMedianMs+' ms ('+H.dbPingMs.join(', ')+'). '+(d.region?'Server region: '+d.region+'. ':'')+'Instance up '+Math.round(L.uptimeS/60)+' min'+(L.coldStartMs?', start-up took '+L.coldStartMs+' ms':'')+'.'));
  var rows=L.routes.map(function(r){return [r.route,num(r.count),r.p50,r.p95,r.max,r.queries,{t:r.errors,cls:r.errors?'bad':''}]});
  sp.appendChild(rows.length?table(['Route','Calls','p50 ms','p95 ms','Max ms','Queries','Errors'],rows,[1,2,3,4,5,6]):el('div','sub','Nothing measured yet on this instance.'));
  if(L.slow.length){sp.appendChild(el('h2','','Slowest recent'));sp.appendChild(table(['When','Route','ms','Queries','Status'],L.slow.map(function(r){return [ago(r.at),r.route,r.ms,r.queries,r.status]}),[2,3,4]))}
  o.appendChild(card('Speed (this server instance only)',sp));
  var two=el('div','two');
  // signups
  var sg=el('div');var mx=Math.max.apply(null,d.signups.map(function(x){return x.n}).concat([1]));var bars=el('div','bars');
  d.signups.forEach(function(x){var b=el('i');b.style.height=Math.max(2,Math.round(x.n/mx*100))+'%';b.title=x.day+': '+x.n;bars.appendChild(b)});
  sg.appendChild(bars);sg.appendChild(el('div','sub','Sign-ups per day, last 14 days (hover a bar). '+num(u.new30d)+' in 30 days. '+num(u.confirmed)+' confirmed their email, '+num(u.google)+' used Google, '+num(u.disabled)+' disabled.'));
  two.appendChild(card('Sign-ups',sg));
  // plans
  var pl=Object.keys(w.byPlan).sort().map(function(k){return [k,num(w.byPlan[k])]});
  two.appendChild(card('Plans',table(['Plan','Workspaces'],pl,[1])));
  // google
  var gr=Object.keys(d.google).sort().map(function(k){var e=d.google[k];return [k,num(e.connected),num(e.needsReconnect),{t:num(e.broader),cls:e.broader?'warn':''}]});
  two.appendChild(card('Google connections',gr.length?table(['App','Connected','Reconnect needed','Old wider permission'],gr,[1,2,3]):el('div','sub','No one has connected Google yet.')));
  // content
  var ir=Object.keys(c.items).sort().map(function(k){return [k,num(c.items[k])]});
  ir.push(['files',num(c.files)+' ('+bytes(c.fileBytes)+')']);ir.push(['chat rooms',num(c.rooms)]);
  Object.keys(c.calls).sort().forEach(function(k){ir.push(['calls '+k,num(c.calls[k])])});
  two.appendChild(card('What people keep (counts only)',table(['What','How many'],ir,[1])));
  o.appendChild(two);
  // recent
  o.appendChild(card('Recent sign-ups (emails masked)',table(['Name','Email','When','Confirmed','Google'],d.recent.map(function(r){return [r.name||'-',r.email,ago(r.at),r.confirmed?'yes':'no',r.google?'yes':'']}))));
  // health + settings
  var mg=H.migration,st=d.settings;
  var hs=[['Version',d.version],['Environment',d.env+(d.serverless?' (serverless)':'')],['Python',d.python],
    ['Database up to date',{t:mg.ok==null?'unknown':mg.ok?'yes':'NO: at '+mg.current+', latest is '+mg.head,cls:mg.ok?'ok':'bad'}]];
  Object.keys(st).forEach(function(k){var v=st[k];hs.push([k,{t:v===true?'on':v===false?'off':String(v||'off'),cls:v===true?'ok':''}])});
  o.appendChild(card('Server and settings (on or off only, never the values)',table(['Name','Value'],hs)));
  $('stamp').textContent='Updated '+new Date(d.now).toLocaleTimeString()}
$('go').addEventListener('click',function(){load().catch(function(e){say('Could not load: '+e)})});
load().catch(function(e){say('Could not load: '+e)});setInterval(function(){if(!document.hidden)load().catch(function(){})},60000)
})();
"""


def _page() -> tuple[str, str]:
    body = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="robots" content="noindex,nofollow"><title>Aiki admin</title><style>' + CSS + '</style></head><body>'
            '<header><h1>Aiki admin</h1><span><span id="stamp" class="sub"></span> <button id="go" type="button">Refresh</button> <a class="btn" href="/?app=1">Open Aiki</a></span></header>'
            '<main><div id="msg" hidden></div><div id="out" hidden></div><noscript><p>This page needs JavaScript to show the numbers.</p></noscript></main>'
            '<script>' + JS + '</script></body></html>')
    h = lambda t: "'sha256-" + base64.b64encode(hashlib.sha256(t.encode()).digest()).decode() + "'"  # noqa: E731
    csp = f"default-src 'none'; script-src {h(JS)}; style-src {h(CSS)}; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    return body, csp


_PAGE = _page()


@router.get("/admin", response_class=HTMLResponse, include_in_schema=False)
def admin_page(_on: None = Depends(admin_on)):
    body, csp = _PAGE
    return HTMLResponse(body, headers={"Content-Security-Policy": csp, "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "X-Frame-Options": "DENY"})
