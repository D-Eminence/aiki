"""Two real people in two browsers: a member only sees work that is theirs, given to everyone or pinned by an admin, and the
leaderboard ranks everyone's streak with its tier."""
from lib import *
tag = str(int(time.time()))
oe, me_ = f'lead{tag}@example.com', f'crew{tag}@example.com'

t = T(); A = t.pg
t.open(); t.signup('Lola Lead', oe); t.onboard('shop')
wid = A.evaluate('db.cur')
upgrade(t, A, 'plus')
A.evaluate("location.hash='#/settings/members'"); A.wait_for_timeout(800)
A.click('[data-act=invite]'); A.wait_for_timeout(300)
A.fill('#iv2', me_); A.click('button:has-text("Send invitation")'); A.wait_for_timeout(1200)
link = A.input_value('#lk1'); A.click('button:has-text("Done")'); A.wait_for_timeout(300)
cB, B = t.ctx2(390, 844)
B.goto(link); B.wait_for_timeout(1200)
B.fill('#au_n', 'Kemi Crew'); B.fill('#au_p', 'another good pass 77'); B.click('button[type=submit]'); B.wait_for_timeout(2500)
t.ok(B.evaluate('SRV.ready') and B.evaluate('db.cur') == wid, 'member joined the workspace')
t.wait("W().members.some(m=>m.name==='Kemi Crew')", pg=A, label='admin sees Kemi')
kemi = A.evaluate("W().members.find(m=>m.name==='Kemi Crew').id")

def new_todo(title, who, pin=False):
    A.evaluate("location.hash='#/todos'"); A.wait_for_timeout(500)
    A.click('button:has-text("New to-do")'); A.wait_for_timeout(300)
    A.fill('#nt1', title)
    A.select_option('#nt5', who)
    if pin: A.check('#nt6')
    A.click('button:has-text("Add to-do")'); A.wait_for_timeout(700)
    t.wait(f"W().todos.some(x=>x.title==={title!r})", pg=A, label='admin has ' + title)
    return A.evaluate(f"W().todos.find(x=>x.title==={title!r}).id")

titles = lambda pg: sorted(pg.evaluate("W().todos.map(x=>x.title)"))

# ---------- 1. the member only sees what is theirs
mine = new_todo('Count the till', 'person:' + kemi)
own = new_todo('Lola private plan', 'person:me')
t.wait("W().todos.some(x=>x.title==='Count the till')", pg=B, label='member sees the work given to them')
B.wait_for_timeout(800)
t.ok(titles(B) == ['Count the till'], f'member sees only their own to-do ({titles(B)})')
t.ok({'Count the till', 'Lola private plan'} <= set(titles(A)), 'admin sees everything')
B.evaluate("location.hash='#/todos'"); B.wait_for_timeout(700)
t.ok('Lola private plan' not in B.inner_text('body'), "the admin's private to-do is nowhere on the member's screen")

# ---------- 2. admin gives work to everyone, and pins another
everyone = new_todo('Shop opens at 8 sharp', 'everyone')
pinned = new_todo('Month-end stock count', 'person:me', pin=True)
t.wait("W().todos.some(x=>x.title==='Shop opens at 8 sharp')&&W().todos.some(x=>x.title==='Month-end stock count')", pg=B, label='member receives the shared and pinned work')
t.ok('Lola private plan' not in titles(B), 'still no private work')
t.ok(B.evaluate(f"W().todos.find(x=>x.id=={everyone!r}).everyone===true"), 'work for everyone is marked so')
B.evaluate("location.hash='#/todos'"); B.wait_for_timeout(700)
B.evaluate("ui.todoView='list';rerender()"); B.wait_for_timeout(500)
body = B.inner_text('body')
t.ok('Everyone' in body and 'Pinned' in body, 'cards say Everyone and Pinned')

# ---------- 3. a pinned to-do is read-only for the member; shared work can be worked on
B.evaluate(f"showTodo({pinned!r})"); B.wait_for_selector('.ak-drawer, [role=dialog]', timeout=8000); B.wait_for_timeout(500)
t.ok(B.evaluate("document.getElementById('dt_status').disabled&&document.getElementById('dt_title').disabled"), 'a pinned to-do cannot be edited by the member')
t.ok('pinned for everyone to read' in B.inner_text('body'), 'the drawer explains why')
t.ok(B.locator('[data-act=tdDelete]').count() == 0 and B.locator('#dt_pin').count() == 0, 'no delete and no pin switch for the member')
B.screenshot(path=SH + '260_member_pinned_readonly.png')
B.keyboard.press('Escape'); B.wait_for_timeout(400)
B.evaluate(f"showTodo({everyone!r})"); B.wait_for_selector('.ak-drawer, [role=dialog]', timeout=8000); B.wait_for_timeout(500)
t.ok(not B.evaluate("document.getElementById('dt_status').disabled"), 'work for everyone can be worked on by a member')
B.select_option('#dt_status', 'progress'); B.wait_for_timeout(900)
t.wait(f"W().todos.find(x=>x.id=={everyone!r}).status==='progress'", pg=A, label='admin sees the member start the shared work')
B.keyboard.press('Escape'); B.wait_for_timeout(300)

# ---------- 4. a member cannot hand out work to everyone or pin
B.evaluate("location.hash='#/todos'"); B.wait_for_timeout(500)
B.click('button:has-text("New to-do")'); B.wait_for_timeout(300)
t.ok(B.locator('#nt6').count() == 0 and 'Everyone (all members)' not in B.inner_html('#nt5'), 'the member is not offered Everyone or Pin')
B.keyboard.press('Escape'); B.wait_for_timeout(300)

# ---------- 5. taking the pin off removes it from the member
A.evaluate(f"showTodo({pinned!r})"); A.wait_for_selector('.ak-drawer, [role=dialog]', timeout=8000); A.wait_for_timeout(500)
A.uncheck('#dt_pin'); A.wait_for_timeout(1200)
t.wait(f"!W().todos.some(x=>x.id=={pinned!r})", pg=B, label='unpinned work leaves the member screen')
t.ok(True, 'unpinned work disappears from the member')
A.keyboard.press('Escape'); A.wait_for_timeout(300)

# ---------- 6. leaderboard
A.evaluate("location.hash='#/scores'"); A.wait_for_timeout(900)
t.ok(A.locator('.lb').count() == 1 and A.locator('.lb-row').count() == 2, 'leaderboard lists both people')
B.evaluate("location.hash='#/scores'"); B.wait_for_timeout(900)
t.ok(B.locator('.lb-row').count() == 2, 'the member sees the whole leaderboard too')
t.ok('Diamond' in B.inner_text('.lb-key') and 'Gold' in B.inner_text('.lb-key') and 'Silver' in B.inner_text('.lb-key') and 'Bronze' in B.inner_text('.lb-key'), 'tiers are shown')
t.ok('Naira' not in B.inner_text('.lb') and '₦' not in B.inner_text('.lb'), 'no money on the leaderboard')
# give Kemi a streak on the server so the tiers show
import os
# (the test server keeps its data in Postgres or SQLite: set the streak through the app's own database session)
import subprocess, sys, json
code = f"""
import os,sys
sys.path.insert(0, os.path.join({os.path.dirname(os.path.abspath(__file__))!r}, '..', 'server'))
from aiki.db import session_scope
from aiki.services import scoring
with session_scope() as db:
    st = scoring._stat(db, {wid!r}, {kemi!r}); st.streak = 16; st.best = 20
    me = scoring._stat(db, {wid!r}, {A.evaluate("SRV.user.id")!r}); me.streak = 4; me.best = 4
"""
env = dict(os.environ); env.update(ENV='dev', DATABASE_URL=os.environ.get('E2E_DB', 'postgresql://aiki@localhost:5433/aiki_e2e'), SECRET_KEY='e2e-secret-key-e2e-secret-key-e2e-secret-key')
r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, env=env, cwd=os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'server'))
t.ok(r.returncode == 0, 'set streaks on the server ' + r.stderr[-200:])
B.evaluate("Sync.pull&&Sync.pull()"); B.wait_for_timeout(1500)
B.reload(); B.wait_for_timeout(2500)
B.evaluate("location.hash='#/scores'"); B.wait_for_timeout(1200)
rows = B.evaluate("[...document.querySelectorAll('.lb-row')].map(r=>r.innerText.replace(/\\s+/g,' '))")
t.ok(len(rows) == 2 and 'Kemi Crew' in rows[0] and 'Gold' in rows[0] and rows[0].startswith('1'), f'Kemi leads with Gold ({rows})')
t.ok('Bronze' in rows[1] and rows[1].startswith('2'), f'Lola is second with Bronze ({rows})')
t.ok('Silver' not in B.inner_text('.lb-me') and 'more on-time job' in B.inner_text('.lb-me'), 'the member is told how far the next tier is')
B.screenshot(path=SH + '261_leaderboard_phone.png')
t.ok(B.evaluate("document.documentElement.scrollWidth<=window.innerWidth+1"), 'leaderboard fits a 390px phone')
A.evaluate("location.hash='#/scores'"); A.wait_for_timeout(900)
A.screenshot(path=SH + '262_leaderboard_desktop.png')
t.done()
