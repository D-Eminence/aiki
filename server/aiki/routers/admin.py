"""The /admin dashboard: how Aiki is doing, for the people who run it.

Off by default. Set ADMIN_EMAILS (comma-separated) to switch it on. Only a signed-in person whose confirmed email is on that list gets
anything; everybody else, signed in or not, gets the same plain "Not found" as for any address that does not exist.

It shows totals and trends, and the list of people with their names and email addresses, with switches for which parts of Aiki each
may use. It never shows what people wrote or stored, and never a token or a key.
`/admin` is a fixed page with no data in it; the numbers come from `/api/admin/overview`, which does the checking.
"""
from __future__ import annotations

import base64
import hashlib
import os
import sys
import time
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy import case, distinct, func, or_, select
from sqlalchemy.orm import Session

from .. import __version__, metrics
from ..config import get_settings
from ..db import get_db
from ..deps import current_user
from ..services import access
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


PAGE_SIZE = 30


def _person(u: User) -> dict:
    ms = lambda t: int(t.timestamp() * 1000) if t else None  # noqa: E731
    return {"id": u.id, "name": u.name or "", "email": u.email, "joined": ms(u.created_at), "lastSignIn": ms(u.last_login_at),
            "confirmed": bool(u.email_verified), "google": bool(u.google_sub), "blocked": bool(u.disabled), "admin": access.is_admin(u),
            "off": [] if access.is_admin(u) else [f for f in access.FEATURES if f in (u.limits or [])]}


@router.get("/api/admin/people")
def people(q: str = Query("", max_length=120), page: int = Query(0, ge=0, le=10000), _: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Newest first. `q` matches part of a name or an email address."""
    where = []
    if q.strip():
        like = "%" + q.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append(or_(func.lower(User.name).like(like, escape="\\"), func.lower(User.email).like(like, escape="\\")))
    total = _n(db, select(func.count(User.id)).where(*where))
    rows = db.scalars(select(User).where(*where).order_by(User.created_at.desc(), User.id).offset(page * PAGE_SIZE).limit(PAGE_SIZE))
    return {"people": [_person(u) for u in rows], "total": total, "page": page, "pageSize": PAGE_SIZE,
            "features": [{"id": k, "label": v, "needs": access.NEEDS.get(k)} for k, v in access.FEATURES.items()],
            "offForAll": access.off_for_all(db)}


class PersonIn(BaseModel):
    off: list[str] | None = None
    blocked: bool | None = None


@router.patch("/api/admin/people/{uid}")
def change_person(uid: str, body: PersonIn, _: User = Depends(admin_user), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if not u:
        raise _not_found()
    if u.email.lower() in get_settings().admin_set:
        raise HTTPException(400, detail={"code": "is_admin", "message": "An admin of Aiki cannot be restricted."})
    if body.off is not None:
        u.limits = [f for f in access.FEATURES if f in body.off]
    if body.blocked is not None:
        u.disabled = body.blocked
        if body.blocked:  # signed out everywhere at once
            for sess in db.scalars(select(AuthSession).where(AuthSession.user_id == u.id, AuthSession.revoked_at.is_(None))):
                sess.revoked_at = utcnow()
    db.commit()
    return {"person": _person(u)}


class EveryoneIn(BaseModel):
    off: list[str]


@router.put("/api/admin/everyone")
def change_everyone(body: EveryoneIn, _: User = Depends(admin_user), db: Session = Depends(get_db)):
    value = access.set_off_for_all(db, body.off)
    db.commit()
    return {"offForAll": value}


CSS = """
:root{color-scheme:light dark;--page:#FAF8F4;--card:#fff;--hair:#E7E1D7;--ink:#1E1B18;--muted:#615B53;--brand:#3340A3;--ok:#1d7a46;--warn:#b25b00;--bad:#b3261e}
@media(prefers-color-scheme:dark){:root{--page:#14120f;--card:#1e1b18;--hair:#34302a;--ink:#f1ede6;--muted:#aaa397;--brand:#9aa5ff;--ok:#62c98f;--warn:#e8a24a;--bad:#ff8a80}}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
header{display:flex;flex-wrap:wrap;gap:8px 16px;align-items:center;justify-content:space-between;padding:14px 20px;border-bottom:1px solid var(--hair);background:var(--card)}
h1{font-size:18px;margin:0}h2{font-size:14px;margin:0 0 10px;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}
main{max-width:1100px;margin:0 auto;padding:20px;display:grid;gap:16px}#ppl,#list,#out{display:grid;gap:12px;grid-template-columns:minmax(0,1fr)}
.grid{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(150px,1fr))}.two{display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr))}
.card{background:var(--card);border:1px solid var(--hair);border-radius:14px;padding:14px 16px;min-width:0}
.big{font-size:28px;font-weight:700;line-height:1.1}.sub{color:var(--muted);font-size:13px}
table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--hair);overflow-wrap:anywhere}th{color:var(--muted);font-weight:600}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.bars{display:flex;align-items:flex-end;gap:4px;height:90px}.bars i{flex:1;background:var(--brand);border-radius:3px 3px 0 0;min-height:2px;opacity:.85}
.ok{color:var(--ok)}.warn{color:var(--warn)}.bad{color:var(--bad)}button,a.btn{font:inherit;padding:8px 14px;border-radius:10px;border:1px solid var(--hair);background:var(--card);color:var(--ink);cursor:pointer;text-decoration:none;min-height:40px}
[hidden]{display:none!important}nav{display:flex;gap:8px}nav button[aria-current=true]{background:var(--brand);color:var(--page);border-color:var(--brand)}
input[type=search]{font:inherit;width:100%;min-height:44px;padding:8px 14px;border-radius:10px;border:1px solid var(--hair);background:var(--card);color:var(--ink)}
.row{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;justify-content:space-between}.who{min-width:0;overflow-wrap:anywhere}.who b{font-size:16px}
.switches{display:grid;gap:0 18px;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));margin:12px 0 4px}
label.sw{display:flex;gap:12px;align-items:center;justify-content:space-between;min-height:44px;border-bottom:1px solid var(--hair);cursor:pointer}
label.sw input{appearance:none;-webkit-appearance:none;flex:none;width:44px;height:26px;border-radius:99px;background:var(--hair);position:relative;cursor:pointer;margin:0}
label.sw input:before{content:"";position:absolute;width:20px;height:20px;top:3px;left:3px;border-radius:50%;background:#fff;box-shadow:0 1px 3px #0005}
label.sw input:checked{background:var(--ok)}label.sw input:checked:before{left:21px}label.sw input:disabled{opacity:.45;cursor:default}
button.danger{color:var(--bad);border-color:var(--bad)}#note{position:fixed;left:50%;transform:translateX(-50%);bottom:16px;background:var(--ink);color:var(--page);padding:10px 16px;border-radius:10px;max-width:92vw;z-index:2}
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
function say(text,link){var m=$('msg');m.textContent=text+' ';if(link){var a=el('a','btn','Open Aiki');a.href=link;m.appendChild(a)}m.hidden=false;$('out').hidden=true;$('ppl').hidden=true}
function call(url,method,body){var o={method:method||'GET',credentials:'same-origin',headers:{'X-Requested-With':'aiki-web'},cache:'no-store'};if(body){o.headers['Content-Type']='application/json';o.body=JSON.stringify(body)}return fetch(url,o)}
async function api(url,method,body){
  var r=await call(url,method,body);
  if(r.status===401){var rf=await call('/api/auth/refresh','POST');if(rf.ok)r=await call(url,method,body)}
  if(r.status===401){say('Sign in to Aiki first, then come back to this page.','/?app=1');return null}
  if(r.status===404&&url.indexOf('/api/admin/people?')===0){say('Not found.');return null}
  var d=await r.json().catch(function(){return {}});
  if(!r.ok){note((d.error&&d.error.message)||(d.detail&&d.detail.message)||d.message||'That did not save. Try again.');return null}
  return d}
var noteT;function note(t){var n=$('note');n.textContent=t;n.hidden=false;clearTimeout(noteT);noteT=setTimeout(function(){n.hidden=true},3500)}
var S={tab:'people',q:'',page:0,open:null,all:false,confirm:null,data:null};
async function load(){
  if(S.tab==='numbers'){var d=await api('/api/admin/overview');if(d)paint(d);return}
  var q=S.q,p=S.page,x=await api('/api/admin/people?q='+encodeURIComponent(q)+'&page='+p);
  if(!x||q!==S.q||p!==S.page||S.tab!=='people')return;
  S.data=x;paintPeople();$('msg').hidden=true;$('ppl').hidden=false;$('out').hidden=true;$('stamp').textContent=''}
function switches(off,forAll,features,save){
  var g=el('div','switches');
  features.forEach(function(f){
    var everyone=forAll&&forAll.indexOf(f.id)>=0,needs=f.needs&&(off.indexOf(f.needs)>=0||(forAll&&forAll.indexOf(f.needs)>=0));
    var l=el('label','sw'),t=el('span','',f.label),i=el('input');i.type='checkbox';i.checked=!everyone&&!needs&&off.indexOf(f.id)<0;i.disabled=!!(everyone||needs);
    if(everyone)t.appendChild(el('span','sub',' (off for everybody)'));else if(needs)t.appendChild(el('span','sub',' (needs AI)'));
    i.addEventListener('change',function(){var next=off.filter(function(x){return x!==f.id});if(!i.checked)next.push(f.id);i.disabled=true;save(next,f.label+(i.checked?' is on':' is off'))});
    l.appendChild(t);l.appendChild(i);g.appendChild(l)});
  return g}
function button(text,fn,cls){var b=el('button',cls||'',text);b.type='button';b.addEventListener('click',fn);return b}
function personCard(p,d){
  var c=el('div','card'),top=el('div','row'),who=el('div','who');
  var n=el('div');n.appendChild(el('b','',p.name||'(no name)'));
  if(p.admin)n.appendChild(el('span','pill ok',' Admin'));if(p.blocked)n.appendChild(el('span','pill bad','Blocked'));else if(p.off.length)n.appendChild(el('span','pill warn',p.off.length+' switched off'));
  who.appendChild(n);who.appendChild(el('div','',p.email));
  who.appendChild(el('div','sub','Joined '+ago(p.joined)+(p.lastSignIn?' · last signed in '+ago(p.lastSignIn):'')+(p.google?' · Google':p.confirmed?'':' · email not confirmed')));
  top.appendChild(who);
  if(!p.admin)top.appendChild(button(S.open===p.id?'Close':'Manage',function(){S.open=S.open===p.id?null:p.id;S.confirm=null;paintPeople()}));
  c.appendChild(top);
  if(S.open===p.id&&!p.admin){
    var change=async function(body,done){var r=await api('/api/admin/people/'+encodeURIComponent(p.id),'PATCH',body);if(r){d.people[d.people.indexOf(p)]=r.person;S.confirm=null;note(done)}paintPeople()};
    if(!p.blocked)c.appendChild(switches(p.off,d.offForAll,d.features,function(next,done){change({off:next},done)}));
    var act=el('div','row');act.style.marginTop='12px';
    if(p.blocked)act.appendChild(button('Unblock',function(){change({blocked:false},'Unblocked')}));
    else if(S.confirm===p.id){act.appendChild(el('span','','Block '+(p.name||p.email)+'? They are signed out at once.'));
      var yn=el('span');yn.appendChild(button('Yes, block',function(){change({blocked:true},'Blocked')},'danger'));yn.appendChild(button('Cancel',function(){S.confirm=null;paintPeople()}));act.appendChild(yn)}
    else act.appendChild(button('Block this person',function(){S.confirm=p.id;paintPeople()},'danger'));
    c.appendChild(act)}
  return c}
function paintPeople(){
  var d=S.data,all=$('all'),list=$('list'),pg=$('pager');all.textContent='';list.textContent='';pg.textContent='';
  var h=el('div','row');var t=el('div');t.appendChild(el('b','','Switches for everybody'));t.appendChild(el('div','sub',d.offForAll.length?d.offForAll.length+' part(s) switched off for everybody':'Every part is on'));
  h.appendChild(t);h.appendChild(button(S.all?'Close':'Change',function(){S.all=!S.all;paintPeople()}));all.appendChild(h);
  if(S.all){all.appendChild(el('div','sub','These apply to everyone who is not an admin, now and in future.'));
    all.appendChild(switches(d.offForAll,null,d.features,async function(next,done){var r=await api('/api/admin/everyone','PUT',{off:next});if(r){d.offForAll=r.offForAll;note(done+' for everybody')}paintPeople()}))}
  $('count').textContent=num(d.total)+(S.q?' found':' people, newest first');
  d.people.forEach(function(p){list.appendChild(personCard(p,d))});
  if(!d.people.length)list.appendChild(el('div','card sub','Nobody matches that.'));
  if(S.page>0)pg.appendChild(button('Newer',function(){S.page--;load()}));
  if((S.page+1)*d.pageSize<d.total)pg.appendChild(button('Older',function(){S.page++;load()}))}
function paint(d){
  var o=$('out');o.textContent='';o.hidden=false;$('msg').hidden=true;$('ppl').hidden=true;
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
  // health + settings
  var mg=H.migration,st=d.settings;
  var hs=[['Version',d.version],['Environment',d.env+(d.serverless?' (serverless)':'')],['Python',d.python],
    ['Database up to date',{t:mg.ok==null?'unknown':mg.ok?'yes':'NO: at '+mg.current+', latest is '+mg.head,cls:mg.ok?'ok':'bad'}]];
  Object.keys(st).forEach(function(k){var v=st[k];hs.push([k,{t:v===true?'on':v===false?'off':String(v||'off'),cls:v===true?'ok':''}])});
  o.appendChild(card('Server and settings (on or off only, never the values)',table(['Name','Value'],hs)));
  $('stamp').textContent='Updated '+new Date(d.now).toLocaleTimeString()}
function run(){load().catch(function(e){say('Could not load: '+e)})}
['people','numbers'].forEach(function(t){$('t-'+t).addEventListener('click',function(){S.tab=t;['people','numbers'].forEach(function(x){$('t-'+x).setAttribute('aria-current',String(x===t))});run()})});
var typing;$('q').addEventListener('input',function(){clearTimeout(typing);typing=setTimeout(function(){S.q=$('q').value.trim();S.page=0;S.open=null;run()},300)});
$('go').addEventListener('click',run);
run();setInterval(function(){if(!document.hidden&&!S.open&&!S.all)load().catch(function(){})},60000)
})();
"""


def _page() -> tuple[str, str]:
    body = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="robots" content="noindex,nofollow"><title>Aiki admin</title><style>' + CSS + '</style></head><body>'
            '<header><h1>Aiki admin</h1><nav><button id="t-people" type="button" aria-current="true">People</button><button id="t-numbers" type="button" aria-current="false">Numbers</button></nav><span><span id="stamp" class="sub"></span> <button id="go" type="button">Refresh</button> <a class="btn" href="/?app=1">Open Aiki</a></span></header>'
            '<main><div id="msg" hidden></div><div id="ppl" hidden><div class="card" id="all"></div><input type="search" id="q" placeholder="Search by name or email" aria-label="Search by name or email" autocomplete="off"><div class="sub" id="count"></div><div id="list"></div><div class="row" id="pager"></div></div><div id="out" hidden></div><div id="note" role="status" hidden></div><noscript><p>This page needs JavaScript to show the numbers.</p></noscript></main>'
            '<script>' + JS + '</script></body></html>')
    h = lambda t: "'sha256-" + base64.b64encode(hashlib.sha256(t.encode()).digest()).decode() + "'"  # noqa: E731
    csp = f"default-src 'none'; script-src {h(JS)}; style-src {h(CSS)}; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    return body, csp


_PAGE = _page()


@router.get("/admin", response_class=HTMLResponse, include_in_schema=False)
def admin_page(_on: None = Depends(admin_on)):
    body, csp = _PAGE
    return HTMLResponse(body, headers={"Content-Security-Policy": csp, "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "X-Frame-Options": "DENY"})
