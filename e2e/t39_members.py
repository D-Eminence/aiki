"""The Members page: everyone in the workspace, streaks, invite / role / pause / remove for admins, comments with an audience, and Scores under it."""
from lib import *
tag = str(int(time.time()))
oe, be, ce = f'mem_boss{tag}@example.com', f'mem_bimbo{tag}@example.com', f'mem_chidi{tag}@example.com'
t = T(); A = t.pg
t.open(); t.signup('Ola Boss', oe); t.onboard('shop')
WID = A.evaluate('db.cur')
upgrade(t, A, 'plus')

def invite(mail):
    A.evaluate("location.hash='#/settings/members'"); A.wait_for_timeout(800)
    A.click('[data-act=invite]'); A.wait_for_timeout(300)
    A.fill('#iv2', mail); A.click('button:has-text("Send invitation")'); A.wait_for_timeout(1200)
    link = A.input_value('#lk1'); A.click('button:has-text("Done")'); A.wait_for_timeout(300)
    return link
def join(link, name):
    c, pg = t.ctx2(1280, 800)
    pg.goto(link); pg.wait_for_timeout(1200)
    pg.fill('#au_n', name); pg.fill('#au_p', 'another good pass 77'); pg.click('button[type=submit]'); pg.wait_for_timeout(2500)
    return c, pg
cB, B = join(invite(be), 'Bimbo Staff')
cC, C = join(invite(ce), 'Chidi Staff')
t.ok(B.evaluate('SRV.ready') and C.evaluate('SRV.ready'), 'both staff joined the workspace')
t.wait("W().members.filter(m=>m.status==='active').length===3", pg=A, label='boss sees three people')
uB, uC = B.evaluate('SRV.user.id'), C.evaluate('SRV.user.id')
def goto(pg, h): pg.evaluate(f"location.hash='{h}'"); pg.wait_for_timeout(900)
def drawer(pg): return pg.inner_text('#drawer-root') if pg.query_selector('#drawer-root') else ''
def open_person(pg, uid):
    pg.click(f'[data-act=memOpen][data-id="{uid}"]'); pg.wait_for_selector('#drawer-root .mem-note, #drawer-root #mn_t, #drawer-root #mem-ch', timeout=8000); pg.wait_for_timeout(700)
def reload_notes(pg, uid): pg.evaluate(f"memLoad('{uid}',true)"); pg.wait_for_timeout(900)

# ---------- 1. in the sidebar, Members replaces Scores; everyone can see everyone
t.ok(A.query_selector('nav a[href="#/members"], .sidebar a[href="#/members"], a.ak-nav[href="#/members"]') is not None, 'the sidebar has Members')
t.ok(A.query_selector('a.ak-nav[href="#/scores"]') is None, 'and no longer has Scores')
goto(A, '#/members'); goto(B, '#/members'); goto(C, '#/members')
t.ok(A.locator('.mem-row').count() == 3 and B.locator('.mem-row').count() == 3 and C.locator('.mem-row').count() == 3, 'every member sees all three people')
names = B.inner_text('.members')
t.ok('Ola Boss' in names and 'Chidi Staff' in names and 'Bimbo Staff' in names, 'with their names')
t.ok('No streak yet' in names, 'and their streaks')
t.ok(A.query_selector('[data-act=invite]') is not None and B.query_selector('[data-act=invite]') is None, 'only an admin sees Invite people')
t.ok(A.query_selector('[data-act=memMenu]') is not None and B.query_selector('[data-act=memMenu]') is None, 'only an admin gets the row actions')
A.screenshot(path=SH + '390_members_admin.png'); B.screenshot(path=SH + '391_members_member.png')

# search
A.fill('input[data-in=memSearch]', 'chid'); A.wait_for_timeout(300)
t.ok(A.locator('.mem-row:not([hidden])').count() == 1 and 'Chidi' in A.inner_text('.mem-row:not([hidden])'), 'search narrows the list')
A.fill('input[data-in=memSearch]', 'zzzz'); A.wait_for_timeout(300)
t.ok(A.is_visible('#mem-none'), 'and says when nobody matches')
A.fill('input[data-in=memSearch]', ''); A.wait_for_timeout(300)

# the row menu
A.click(f'[data-act=memMenu][data-id="{uB}"]'); A.wait_for_timeout(300)
m = A.inner_text('.ak-menu')
t.ok('Pause access' in m and 'Remove from workspace' in m and 'Member' in m, f'the row menu has role, pause and remove ({m!r})')
A.keyboard.press('Escape'); A.wait_for_timeout(200)

# ---------- 2. Scores live under Members
goto(A, '#/scores')
t.ok(A.evaluate("route.name==='members'&&route.params[0]==='scores'") and A.get_attribute('#mem-tab-scores', 'aria-selected') == 'true', 'the old Scores address opens the Scores tab under Members')
t.ok('Leaderboard' in A.inner_text('#main') and 'How scores work' in A.inner_text('#main'), 'with the leaderboard and the rules under it')
A.click('#mem-tab-people'); A.wait_for_timeout(500)
t.ok(A.evaluate("location.hash")=='#/members', 'the People tab goes back')

# ---------- 3. comments: only that person, or everyone
open_person(A, uB)
t.ok('Manage access' in drawer(A) and 'Comment about Bimbo Staff' in drawer(A), 'the boss sees the person, their access controls and a comment box')
t.ok(A.is_checked('input[name=mn_a][value=person]'), 'the comment is private to that person unless the boss chooses otherwise')
A.fill('#mn_t', 'Please send the stock sheet by Friday.'); A.click('[data-act=memNoteSend]'); A.wait_for_timeout(900)
t.ok('Please send the stock sheet' in drawer(A) and 'Only Bimbo' in drawer(A), 'a private comment is posted and labelled')
A.click('input[name=mn_a][value=everyone]'); A.fill('#mn_t', 'Great work on the audit, Bimbo!'); A.click('[data-act=memNoteSend]'); A.wait_for_timeout(900)
t.ok('Great work on the audit' in drawer(A) and 'Everyone' in drawer(A), 'a comment for everyone is posted and labelled')
A.screenshot(path=SH + '392_member_drawer.png')

# Bimbo reads both on his own page, and has no box to comment on himself
open_person(B, uB)
d = drawer(B)
t.ok('Comments about you' in d and 'Please send the stock sheet' in d and 'Great work on the audit' in d, 'the person reads both comments about them')
t.ok(B.query_selector('#drawer-root #mn_t') is None, 'and cannot comment on themselves')
t.ok(B.query_selector('#drawer-root [data-act=memPause]') is None, 'and has no access controls')
B.screenshot(path=SH + '393_member_self.png')
# Chidi reads only the public one
open_person(C, uB)
d = drawer(C)
t.ok('Great work on the audit' in d and 'Please send the stock sheet' not in d, 'a third person reads only the comment meant for everyone')
t.ok('Manage access' not in d and C.query_selector('#drawer-root #mn_t') is not None, 'and can comment, but has no access controls')
C.fill('#mn_t', 'Thanks for covering my shift.'); C.click('[data-act=memNoteSend]'); C.wait_for_timeout(900)
t.ok('Thanks for covering' in drawer(C), 'Chidi sends a private comment to Bimbo')
reload_notes(B, uB)
t.ok('Thanks for covering my shift' in drawer(B), 'Bimbo can read it')
reload_notes(A, uB)
t.ok('Thanks for covering' not in drawer(A) and 'Great work on the audit' in drawer(A), 'but the boss cannot read it')
inbox = B.evaluate("W().inbox.filter(i=>/commented on you/.test(i.title)).length")
t.ok(inbox >= 2, f'Bimbo was told about the comments in the Inbox ({inbox})')
# the writer can delete their own comment; others cannot
t.ok(C.locator('#drawer-root [data-act=memNoteDel]').count() == 1, 'Chidi can delete only the comment he wrote')
C.click('#drawer-root [data-act=memNoteDel]'); C.wait_for_timeout(800)
t.ok('Thanks for covering' not in drawer(C), 'and it is gone')
for pg in (A, B, C): pg.evaluate("closeDrawer()")

# ---------- 4. the boss changes a role from the person's panel
open_person(A, uC)
A.select_option('#mem_role', 'Guest'); A.wait_for_timeout(1500)
t.ok(A.evaluate(f"W().members.find(m=>m.uid==='{uC}').role")=='Guest', 'the role changes to Guest')
A.select_option('#mem_role', 'Member'); A.wait_for_timeout(1500)
t.ok(A.evaluate(f"W().members.find(m=>m.uid==='{uC}').role")=='Member', 'and back to Member')

# ---------- 5. pause: Chidi is moved out; the boss sees Paused; resume brings him back
A.click('#drawer-root [data-act=memPause][data-on="1"]'); A.wait_for_timeout(400)
A.screenshot(path=SH + '394_pause_confirm.png')
A.click('.ak-dialog button:has-text("Pause access")'); A.wait_for_timeout(1500)
t.ok(A.evaluate(f"W().members.find(m=>m.uid==='{uC}').status")=='suspended', 'the boss sees Chidi as paused')
A.evaluate("closeDrawer()"); A.wait_for_timeout(300)
t.ok('Paused' in A.inner_text(f'.mem-row:has([data-id="{uC}"])'), 'the list says Paused')
t.wait(f"db.cur!=={WID!r}||!SRV.ready", pg=C, timeout=40, label='Chidi is moved out of the paused workspace')
C.wait_for_timeout(2500)
t.ok(C.evaluate(f"db.cur!=={WID!r}") and C.evaluate(f"(SRV.workspaces.find(w=>w.id==={WID!r})||{{}}).suspended===true"), 'he lands in another workspace and the paused one is flagged')
t.ok(C.evaluate(f"GET('/api/w/{WID}/snapshot').then(()=>'open',e=>e.code)")=='suspended', 'the paused workspace refuses to open for him')
C.screenshot(path=SH + '395_paused_person.png')
goto(A, '#/members'); open_person(A, uC)
t.ok('Resume access' in drawer(A) and 'paused by an admin' in drawer(A), 'the boss can resume him')
A.click('#drawer-root [data-act=memPause][data-on="0"]'); A.wait_for_timeout(1800)
t.ok(A.evaluate(f"W().members.find(m=>m.uid==='{uC}').status")=='active', 'resumed')
C.evaluate(f"switchWs({WID!r})"); t.wait(f"db.cur==={WID!r}&&SRV.ready", pg=C, timeout=20, label='Chidi opens the workspace again')
A.evaluate("closeDrawer()")

# ---------- 6. remove
open_person(A, uC)
A.click('#drawer-root [data-act=memRemove]'); A.wait_for_timeout(400)
A.click('.ak-dialog button:has-text("Remove")'); A.wait_for_timeout(1800)
t.ok(A.locator('.mem-row').count() == 2 and 'Chidi' not in A.inner_text('.members'), 'removing takes Chidi off the list')

# ---------- 7. phone: Members is in the More sheet and nothing runs off the screen
A.set_viewport_size({'width': 390, 'height': 844}); goto(A, '#/today'); A.wait_for_timeout(600)
A.click('[data-act=moreSheet]'); A.wait_for_timeout(500)
t.ok(A.query_selector('.sheet a[href="#/members"], .ak-dialog a[href="#/members"]') is not None, 'Members is in the More sheet on a phone')
A.keyboard.press('Escape'); A.wait_for_timeout(300)
goto(A, '#/members'); A.wait_for_timeout(600)
t.ok(A.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), 'the list fits a phone screen')
A.screenshot(path=SH + '396_members_phone.png')
A.click(f'[data-act=memOpen][data-id="{uB}"]'); A.wait_for_timeout(1200)
t.ok(A.evaluate("(()=>{const d=document.querySelector('#drawer-root .drawer');return !!d&&d.scrollWidth<=d.clientWidth+1})()"), "a person's panel fits a phone screen")
A.screenshot(path=SH + '397_member_drawer_phone.png')
goto(A, '#/scores'); A.wait_for_timeout(600)
t.ok(A.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), 'the Scores tab fits a phone screen')
t.done()
