"""One person in two workspaces: every workspace is listed on Spaces and in the switcher, with the number of things waiting in
each shown before it is opened, and clicking one opens it."""
from lib import *
tag = str(int(time.time()))
oe, ke = f'boss{tag}@example.com', f'aide{tag}@example.com'

t = T(); A = t.pg
t.open(); t.signup('Bisi Boss', oe); t.onboard('shop')
w1 = A.evaluate('db.cur')
t.ok(A.locator('.ak-ws .wsb').count() == 0, 'one workspace: no number on the workspace button')

# a second workspace, and a person in it
A.evaluate("createServerWs('Second Shop')"); t.wait("db.cur!==" + repr(w1) + "&&SRV.ready", pg=A, label='second workspace is open')
w2 = A.evaluate('db.cur')
upgrade(t, A, 'plus')
A.evaluate("location.hash='#/settings/members'"); A.wait_for_timeout(800)
A.click('[data-act=invite]'); A.wait_for_timeout(300)
A.fill('#iv2', ke); A.click('button:has-text("Send invitation")'); A.wait_for_timeout(1200)
link = A.input_value('#lk1'); A.click('button:has-text("Done")'); A.wait_for_timeout(300)
cB, B = t.ctx2(390, 844)
B.goto(link); B.wait_for_timeout(1200)
B.fill('#au_n', 'Ade Aide'); B.fill('#au_p', 'another good pass 77'); B.click('button[type=submit]'); B.wait_for_timeout(2500)
t.ok(B.evaluate('SRV.ready') and B.evaluate('db.cur') == w2, 'second person joined the second workspace')
t.wait("W().members.some(m=>m.name==='Ade Aide')", pg=A, label='owner sees Ade')
ade = A.evaluate("W().members.find(m=>m.name==='Ade Aide').id")

# work for everyone, made while still in the second workspace
A.evaluate("location.hash='#/todos'"); A.wait_for_timeout(500)
A.click('button:has-text("New to-do")'); A.wait_for_timeout(300)
A.fill('#nt1', 'Shop opens at 8 sharp'); A.select_option('#nt5', 'everyone'); A.click('button:has-text("Add to-do")'); A.wait_for_timeout(900)

# ---------- 1. back in the first workspace nothing shows, then the second one fills up
A.evaluate(f"switchWs({w1!r})"); t.wait(f"db.cur=={w1!r}&&SRV.ready", pg=A, label='back in the first workspace')
A.evaluate("wbLoad(true)"); t.wait(f"WB.counts[{w2!r}]>=1", pg=A, label='the second workspace shows what is waiting there')
n0 = A.evaluate(f"WB.counts[{w2!r}]")   # the work for everyone, plus the Inbox note that Ade joined
t.ok(n0 == 2 and A.evaluate("db.cur") == w1, f'second workspace: the work for everyone and the "Ade joined" note = {n0}')
t.ok(A.locator('.ak-ws .wsb').inner_text().strip() == str(n0), f'the workspace button shows {n0} waiting in the other workspace')
t.ok(A.locator('.ak-nav[href="#/spaces"] .wsb').inner_text().strip() == str(n0), 'Spaces in the sidebar carries the same number')

room = B.evaluate("POST(WU('/talk/rooms'),{kind:'dm',members:[" + repr(A.evaluate("SRV.user.id")) + "]})")['room']['id']
for i in range(2):
    B.evaluate("POST(WU('/talk/rooms/" + room + "/posts'),{body:'Boss, the till is short " + str(i) + "'})")
A.evaluate("wbLoad(true)"); t.wait(f"WB.counts[{w2!r}]=={n0 + 2}", pg=A, label=f'two chat messages are counted too: {n0 + 2}')
t.ok(A.locator('.ak-ws .wsb').inner_text().strip() == str(n0 + 2), f'the button follows: {n0 + 2}')

# ---------- 2. the switcher menu shows each workspace with its number
A.click('.ak-ws'); A.wait_for_selector('.ak-menu', timeout=5000)
items = A.evaluate("[...document.querySelectorAll('.ak-menu .ak-menuitem')].map(b=>b.innerText.replace(/\\s+/g,' ').trim())")
t.ok(any(i.startswith('Second Shop') and i.endswith(str(n0 + 2)) for i in items), f'the menu lists Second Shop with {n0 + 2} ({items})')
t.ok(any('Bisi' in i or 'shop' in i.lower() for i in items if not i.startswith('Second Shop') and 'New workspace' not in i and 'settings' not in i), f'and the open workspace without a number ({items})')
A.keyboard.press('Escape'); A.wait_for_timeout(200)

# ---------- 3. Spaces lists all workspaces, with numbers, before anything is clicked
A.click('.ak-nav[href="#/spaces"]'); A.wait_for_selector('#wslist', timeout=5000); A.wait_for_timeout(400)
rows = A.evaluate("[...document.querySelectorAll('#wslist .wsrow')].map(r=>({t:r.innerText.replace(/\\s+/g,' ').trim(),here:r.classList.contains('here'),b:(r.querySelector('.wsb')||{}).innerText||''}))")
t.ok(len(rows) == 2, f'Spaces lists both workspaces ({rows})')
second = next((r for r in rows if 'Second Shop' in r['t']), None)
t.ok(second and second['b'] == str(n0 + 2) and f'{n0 + 2} waiting' in second['t'] and not second['here'], f'Second Shop shows {n0 + 2} waiting and is not the open one ({second})')
open_ = next((r for r in rows if r['here']), None)
n1 = A.evaluate("wbWaiting(W())")
t.ok(open_ and 'Open now' in open_['t'] and open_['b'] == str(n1 or ''), f'the open workspace says so and shows its own count, counted live ({open_}, {n1})')
t.ok('Spaces in' in A.inner_text('.page'), 'the spaces of this workspace are still below')
A.screenshot(path=SH + '280_workspaces_desktop.png')

# ---------- 4. clicking a workspace opens it, and the number moves to the one just left
A.click('#wslist .wsrow.link'); t.wait(f"db.cur=={w2!r}&&SRV.ready", pg=A, label='clicking opened Second Shop')
t.ok(A.locator('.ak-ws .wsb').inner_text().strip() == str(n1), f'inside Second Shop the button shows what waits in the first one ({n1})')
A.evaluate("location.hash='#/spaces'"); A.wait_for_selector('#wslist', timeout=5000); A.wait_for_timeout(300)
here = A.evaluate("document.querySelector('#wslist .wsrow.here').innerText.replace(/\\s+/g,' ')")
t.ok('Second Shop' in here and 'Open now' in here, f'now Second Shop is the open one ({here})')

# ---------- 5. reading the messages brings the number down
A.evaluate("POST(WU('/talk/rooms/" + room + "/read'),{})"); A.wait_for_timeout(500)
A.evaluate(f"switchWs({w1!r})"); t.wait(f"db.cur=={w1!r}&&SRV.ready", pg=A, label='back in the first workspace again')
A.evaluate("wbLoad(true)"); t.wait(f"WB.counts[{w2!r}]=={n0}", pg=A, label=f'after reading the chat the number is back to {n0}')
t.ok(A.locator('.ak-ws .wsb').inner_text().strip() == str(n0), f'the button follows: {n0}')

# ---------- 6. phone: the list fits, the sheet shows the numbers
A.set_viewport_size({'width': 390, 'height': 844}); A.wait_for_timeout(600)
A.evaluate("location.hash='#/spaces'"); A.wait_for_selector('#wslist', timeout=5000); A.wait_for_timeout(500)
A.screenshot(path=SH + '281_workspaces_phone.png')
t.ok(A.evaluate("document.documentElement.scrollWidth<=window.innerWidth+1"), 'Spaces with the workspace list fits a 390px phone')
t.ok(A.evaluate("[...document.querySelectorAll('#wslist .wsrow')].every(r=>r.getBoundingClientRect().height>=44&&r.getBoundingClientRect().right<=window.innerWidth)"), 'rows are tall enough to tap and inside the screen')
A.evaluate("wbLoad(true)"); A.wait_for_timeout(800)
A.evaluate("A.wsSheet()"); A.wait_for_selector('.ak-dialog', timeout=5000); A.wait_for_timeout(400)
sheet = A.evaluate("[...document.querySelectorAll('.ak-dialog .ak-nav')].map(b=>b.innerText.replace(/\\s+/g,' ').trim())")
t.ok(any(s.startswith('Second Shop') for s in sheet), f'the phone sheet lists the workspaces ({sheet})')
A.screenshot(path=SH + '282_workspace_sheet_phone.png')
t.ok(A.evaluate("document.documentElement.scrollWidth<=window.innerWidth+1"), 'the sheet fits too')
t.done()
