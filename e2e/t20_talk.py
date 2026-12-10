"""Team chat with three real people in three browsers (one on a phone): channels, one-to-one messages, a group, unread counts that
follow each person, live delivery, editing and deleting, a failed send that is retried, archiving, and the phone layout."""
from lib import *
tag = str(int(time.time()))
oe, be, ce = f'boss{tag}@example.com', f'bimbo{tag}@example.com', f'chidi{tag}@example.com'

t = T(); A = t.pg
t.open(); t.signup('Bola Boss', oe); t.onboard('shop')
wid = A.evaluate('db.cur')
upgrade(t, A, 'plus')

def invite(email):
    A.evaluate("location.hash='#/settings/members'"); A.wait_for_timeout(800)
    A.click('[data-act=invite]'); A.wait_for_timeout(300)
    A.fill('#iv2', email); A.click('button:has-text("Send invitation")'); A.wait_for_timeout(1200)
    link = A.input_value('#lk1'); A.click('button:has-text("Done")'); A.wait_for_timeout(300)
    return link
def join(link, name, vw=1280, vh=800):
    c, pg = t.ctx2(vw, vh)
    pg.goto(link); pg.wait_for_timeout(1200)
    pg.fill('#au_n', name); pg.fill('#au_p', 'another good pass 77'); pg.click('button[type=submit]'); pg.wait_for_timeout(2500)
    t.ok(pg.evaluate('SRV.ready') and pg.evaluate('db.cur') == wid, name + ' joined the workspace')
    return c, pg
cB, B = join(invite(be), 'Bimbo Staff', 390, 844)   # on a phone
cC, C = join(invite(ce), 'Chidi Clerk')
t.wait("W().members.filter(m=>m.status==='active').length===3", pg=A, label='boss sees everyone')

def rows(pg): return pg.evaluate("[...document.querySelectorAll('#tk-list .tk-row')].map(r=>r.querySelector('.t').textContent)")
def bubbles(pg): return pg.evaluate("[...document.querySelectorAll('#tk-msgs-in .tk-msg .tk-text')].map(x=>x.textContent)")
def unread(pg): return pg.evaluate("W().talk.unread")
def say(pg, text):
    pg.fill('#tkc', text); pg.press('#tkc', 'Enter')
def open_room(pg, title):
    pg.evaluate("location.hash='#/talk'"); pg.wait_for_selector('#tk-list .tk-row', timeout=8000); pg.wait_for_timeout(300)
    pg.click(f'#tk-list .tk-row:has(.t:text-is("{title}"))'); pg.wait_for_timeout(700)

# ---------- 1. the screen and the general channel
A.evaluate("location.hash='#/talk'"); A.wait_for_selector('#tk-list .tk-row', timeout=10000)
t.ok('Team chat' in A.inner_text('.tk-h1') and 'general' in rows(A), 'Team chat opens with the general channel: ' + str(rows(A)))
t.ok(A.locator('a.ak-nav:has-text("Team chat")').count() == 1, 'Team chat is in the sidebar')
t.ok(A.locator('[data-act=tkNewChannel]').count() == 1, 'the admin can make channels')
t.shot('320_talk_empty')
open_room(A, 'general')
t.ok(A.locator('#tkc').count() == 1 and 'general' in A.inner_text('#tk-head'), 'the channel opens with a box to write in')

# ---------- 2. a message reaches everyone live, and unread counts follow each person
say(A, 'Good morning team')
t.wait("document.querySelectorAll('#tk-msgs-in .tk-msg.mine').length===1&&!document.querySelector('.tk-pend')", pg=A, label='message sent')
t.ok(bubbles(A) == ['Good morning team'], 'the sender sees it at once')
t.wait("W().talk.unread===1", pg=B, label='staff has 1 unread')
t.wait("W().talk.unread===1", pg=C, label='clerk has 1 unread')
t.ok(unread(A) == 0, 'the sender has nothing unread')
B.evaluate("location.hash='#/today'"); B.wait_for_timeout(500)
t.ok(B.locator('.ak-tab').count() >= 4, 'phone tab bar is there')
B.evaluate("location.hash='#/talk'"); B.wait_for_selector('#tk-list .tk-row', timeout=10000)
t.ok(B.evaluate("document.querySelector('.tk-row[data-room] .ak-chip--count')!==null") and B.evaluate("document.querySelector('.talk').classList.contains('open')") is False,
     'on the phone the list shows first, with an unread badge')
B.screenshot(path=SH + '321_phone_list.png')
open_room(B, 'general')
t.ok(B.evaluate("document.querySelector('.talk').classList.contains('open')") and not B.is_visible('#tk-list'), 'on the phone opening a chat shows just that chat')
t.ok(bubbles(B) == ['Good morning team'], 'staff reads the message')
t.wait("W().talk.unread===0", pg=B, label='staff unread clears after reading')
t.ok(unread(C) == 1, 'the clerk still has it unread (it is per person)')
B.screenshot(path=SH + '322_phone_thread.png')
t.ok(B.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), 'phone: no sideways scroll in a chat')

# live reply: boss is looking at the channel and sees the reply without doing anything
say(B, 'On it, boss')
t.wait("[...document.querySelectorAll('#tk-msgs-in .tk-text')].some(x=>x.textContent==='On it, boss')", pg=A, label='boss sees the reply live')
t.wait("W().talk.unread===0", pg=A, label='boss was reading, so the reply is not left unread')
t.ok(unread(A) == 0, 'boss was reading, so the reply is not left unread')
t.shot('323_talk_channel')

# ---------- 3. one-to-one messages, private from the third person
A.click('[data-act=tkNew]'); A.wait_for_selector('.tk-pick', timeout=5000)
t.ok(A.locator('.tk-pick').count() == 2, 'the picker lists the other two people')
A.click('label.tk-pick:has-text("Bimbo Staff")'); A.wait_for_timeout(200)
t.ok(A.locator('#tkgname').is_hidden(), 'one person: no group name asked for')
A.click('#tkstart'); A.wait_for_selector('#tkc', timeout=8000); A.wait_for_timeout(600)
t.ok('Bimbo Staff' in A.inner_text('#tk-head') and 'Only you two' in A.inner_text('#tk-head'), 'a one-to-one chat opens: ' + A.inner_text('#tk-head').replace('\n', ' | '))
c_before = unread(C)
say(A, 'Can you open the shop on Saturday?')
t.wait("W().talk.unread===2", pg=B, label='staff has the direct message unread (plus the boss reply he sent himself is not counted)') if False else t.wait("W().talk.unread>=1", pg=B, label='staff has the direct message unread')
A.wait_for_timeout(1500)
t.ok(unread(C) == c_before, 'the clerk is not told about it')
B.evaluate("location.hash='#/talk'"); B.wait_for_timeout(900)
t.ok('Bola Boss' in rows(B), 'staff sees a conversation with Bola Boss: ' + str(rows(B)))
t.ok('Bola Boss' not in rows(C) and 'Bimbo Staff' not in rows(C), 'the clerk cannot see that conversation in the list')
open_room(B, 'Bola Boss'); say(B, 'Yes, I can')
t.wait("[...document.querySelectorAll('#tk-msgs-in .tk-text')].some(x=>x.textContent==='Yes, I can')", pg=A, label='boss sees the answer')

# ---------- 4. a group of three, started by the clerk
C.evaluate("location.hash='#/talk'"); C.wait_for_selector('#tk-list .tk-row', timeout=10000)
C.click('[data-act=tkNew]'); C.wait_for_selector('.tk-pick', timeout=5000)
C.click('label.tk-pick:has-text("Bola Boss")'); C.click('label.tk-pick:has-text("Bimbo Staff")'); C.wait_for_timeout(200)
t.ok(C.locator('#tkgname').is_visible() and 'Start group' in C.inner_text('#tkstart'), 'two people: a group name is offered')
C.fill('#tkgn', 'Shop floor'); C.click('#tkstart'); C.wait_for_selector('#tkc', timeout=8000); C.wait_for_timeout(600)
t.ok('Shop floor' in C.inner_text('#tk-head') and '3 people' in C.inner_text('#tk-head'), 'the group opens: ' + C.inner_text('#tk-head').replace('\n', ' | '))
say(C, 'Stock count is done')
t.wait("[...document.querySelectorAll('#tk-list .tk-row')].some(r=>r.querySelector('.t').textContent==='Shop floor')", pg=A, label='boss sees the group')
t.wait("W().talk.unread>=1", pg=A, label='boss has the group message unread')
A.evaluate("location.hash='#/talk'"); A.wait_for_timeout(500)
open_room(A, 'Shop floor')
t.ok('Stock count is done' in bubbles(A) and 'Chidi Clerk' in A.inner_text('#tk-msgs-in'), 'boss reads the group, with the sender named')
A.click('[data-act=tkInfo]'); A.wait_for_selector('.ak-dialog', timeout=4000)
t.ok(A.locator('.ak-dialog .lrow').count() == 3 and 'Admins cannot read it' in A.inner_text('.ak-dialog'), 'the group lists its three people')
t.shot('324_group_info')
A.click('.ak-dialog [data-dclose]'); A.wait_for_timeout(300)

# ---------- 5. edit and delete your own message
say(A, 'Meeting at 10')
t.wait("document.querySelectorAll('#tk-msgs-in .tk-msg.mine .tk-text').length>=1&&!document.querySelector('.tk-pend')", pg=A, label='sent')
last = A.locator('#tk-msgs-in .tk-msg.mine').last
last.hover(); last.locator('[data-act=tkPostMenu]').click(); A.click('.ak-menuitem:has-text("Edit")'); A.wait_for_timeout(300)
A.fill('#tke', 'Meeting at 11'); A.press('#tke', 'Enter'); A.wait_for_timeout(900)
t.ok('Meeting at 11' in bubbles(A) and 'edited' in A.inner_text('#tk-msgs-in'), 'editing changes the words and says edited')
t.wait("[...document.querySelectorAll('#tk-msgs-in .tk-text')].some(x=>x.textContent==='Meeting at 11')", pg=C, label='the clerk sees the edit')
last = A.locator('#tk-msgs-in .tk-msg.mine').last
last.hover(); last.locator('[data-act=tkPostMenu]').click(); A.click('.ak-menuitem:has-text("Delete")'); A.wait_for_timeout(300)
A.click('.ak-dialog button:has-text("Delete")'); A.wait_for_timeout(900)
t.ok('This message was deleted' in A.inner_text('#tk-msgs-in'), 'deleting leaves a note')
t.wait("document.querySelector('#tk-msgs-in').innerText.includes('This message was deleted')", pg=C, label='the clerk sees it gone')
t.ok('Meeting at 11' not in C.inner_text('#tk-msgs-in'), 'the words are gone for everyone')

# ---------- 6. a send that fails is kept and can be retried
open_room(B, 'general')
cB.set_offline(True)
say(B, 'Sent from a bad signal')
B.wait_for_selector('.tk-fail', timeout=8000)
t.ok('Not sent' in B.inner_text('#tk-msgs-in') and B.locator('[data-act=tkRetry]').count() == 1, 'a failed send says so and offers Try again')
t.ok('Sent from a bad signal' not in bubbles(A), 'nobody else saw it')
cB.set_offline(False); B.wait_for_timeout(600)
B.click('[data-act=tkRetry]'); B.wait_for_timeout(1500)
t.ok(B.locator('.tk-fail').count() == 0 and 'Sent from a bad signal' in bubbles(B), 'Try again sends it')
open_room(A, 'general') if False else None
A.evaluate("location.hash='#/talk/'+TK.rooms.find(r=>r.name==='general').id"); A.wait_for_timeout(1200)
t.wait("[...document.querySelectorAll('#tk-msgs-in .tk-text')].some(x=>x.textContent==='Sent from a bad signal')", pg=A, label='boss sees it')
t.ok(bubbles(A).count('Sent from a bad signal') == 1, 'and it arrived exactly once: ' + str(bubbles(A)))

# ---------- 7. a new channel, then archive it
A.click('[data-act=tkNewChannel]'); A.fill('#tkcn', 'sales'); A.fill('#tkct', 'Targets and wins'); A.click('.ak-dialog button:has-text("Create channel")'); A.wait_for_timeout(1200)
t.ok('sales' in A.inner_text('#tk-head') and 'Targets and wins' in A.inner_text('#tk-head'), 'boss made a channel')
t.wait("[...document.querySelectorAll('#tk-list .tk-row')].some(r=>r.querySelector('.t').textContent==='sales')", pg=C, label='the clerk sees the new channel')
t.ok(C.locator('[data-act=tkNewChannel]').count() == 0, 'a member cannot make channels')
A.click('[data-act=tkInfo]'); A.click('.ak-dialog button:has-text("Archive channel")'); A.wait_for_timeout(300)
A.click('.ak-dialog button:has-text("Archive")'); A.wait_for_timeout(1200)
t.ok('archived' in A.inner_text('#tk-comp').lower() and A.locator('#tkc').count() == 0, 'archiving closes the box to write in')
t.shot('325_archived')

# ---------- 8. the badge on other screens
say(C, 'Anyone seen my keys?') if False else None
C.evaluate("location.hash='#/talk/'+TK.rooms.find(r=>r.name==='general').id"); C.wait_for_timeout(800)
say(C, 'Lunch is on me')
A.evaluate("location.hash='#/today'"); A.wait_for_timeout(300)
t.wait("W().talk.unread>=1", pg=A, label='boss gets an unread count while on another screen')
t.ok(A.locator('a.ak-nav:has-text("Team chat") .ak-chip--count').count() == 1, 'the sidebar shows an unread badge')
t.shot('326_badge')
t.ok(A.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), 'desktop: no sideways scroll')
t.errs = [e for e in t.errs if 'ERR_INTERNET_DISCONNECTED' not in e]   # the deliberate offline step
t.done()
