"""Groups in team chat: a plain member (not an admin) starts a group from the Groups button, other members find it there and join it
themselves, a private group stays out of sight, and the starter can open or close a group. Two people in two browsers, one on a phone."""
from lib import *
tag = str(int(time.time()))
oe, be = f'boss{tag}@example.com', f'bimbo{tag}@example.com'

t = T(); A = t.pg
t.open(); t.signup('Bola Boss', oe); t.onboard('shop')
wid = A.evaluate('db.cur')
upgrade(t, A, 'plus')
A.evaluate("location.hash='#/settings/members'"); A.wait_for_timeout(800)
A.click('[data-act=invite]'); A.wait_for_timeout(300)
A.fill('#iv2', be); A.click('button:has-text("Send invitation")'); A.wait_for_timeout(1200)
link = A.input_value('#lk1'); A.click('button:has-text("Done")'); A.wait_for_timeout(300)
cB, B = t.ctx2(390, 844)       # Bimbo is a plain member, on a phone
B.goto(link); B.wait_for_timeout(1200)
B.fill('#au_n', 'Bimbo Staff'); B.fill('#au_p', 'another good pass 77'); B.click('button[type=submit]'); B.wait_for_timeout(2500)
t.ok(B.evaluate('SRV.ready') and B.evaluate('db.cur') == wid, 'Bimbo joined as a member')
t.wait("W().members.filter(m=>m.status==='active').length===2", pg=A, label='boss sees Bimbo')

def rows(pg): return pg.evaluate("[...document.querySelectorAll('#tk-list .tk-row')].map(r=>r.querySelector('.t').textContent)")
def go_talk(pg):
    pg.evaluate("location.hash='#/talk'"); pg.wait_for_selector('#tk-list .tk-row', timeout=8000); pg.wait_for_timeout(300)

# ---------- 1. a member (not an admin) has the Groups button, and the dialog says there is nothing to join yet
go_talk(B)
t.ok(B.locator('[data-act=tkNewChannel]').count() == 0, 'Bimbo is not an admin: no New channel button')
t.ok(B.locator('.tk-top [data-act=tkGroups]').count() == 1, 'but she has the Groups button')
B.click('.tk-top [data-act=tkGroups]'); B.wait_for_selector('.ak-dialog', timeout=5000); B.wait_for_timeout(500)
t.ok('no open groups' in B.inner_text('.ak-dialog').lower(), 'the Groups dialog says there is nothing to join yet')
B.wait_for_timeout(400); B.screenshot(path=SH + '300_groups_empty_phone.png')

# ---------- 2. she starts an open group on her own: a name, nobody else yet
B.click('.ak-dialog button:has-text("New group")'); B.wait_for_selector('#tkgn2', timeout=5000)
t.ok(B.locator('.ak-dialog #tkgo').is_checked(), 'open to the workspace is on by default')
B.click('.ak-dialog button:has-text("Create group")'); B.wait_for_timeout(300)
t.ok('Give the group a name' in B.inner_text('#toasts') and B.locator('#tkgn2').count() == 1, 'an open group needs a name')
B.fill('#tkgn2', 'Rota swaps'); B.fill('#tkgt2', 'Trade shifts here')
B.screenshot(path=SH + '301_new_group_phone.png')
t.ok(B.evaluate("document.documentElement.scrollWidth<=window.innerWidth+1"), 'the New group dialog fits a 390px phone')
B.click('.ak-dialog button:has-text("Create group")'); B.wait_for_timeout(1200)
gid = B.evaluate("route.params[0]")
t.ok(gid and 'Rota swaps' in B.inner_text('#tk-head') and 'Open group' in B.inner_text('#tk-head'), 'her group opened, marked as an open group')
B.fill('#tkc', 'Who can swap Saturday?'); B.press('#tkc', 'Enter'); B.wait_for_timeout(600)

# ---------- 3. the boss finds it under Groups, it is not in her list, she joins from the dialog
go_talk(A)
t.ok('Rota swaps' not in rows(A), 'the group is not in the boss list before joining')
A.click('.tk-top [data-act=tkGroups]'); A.wait_for_selector('.ak-dialog [data-act=tkJoin]', timeout=5000)
txt = A.inner_text('.ak-dialog')
t.ok('Rota swaps' in txt and 'Trade shifts here' in txt and 'started by Bimbo Staff' in txt and '1 person' in txt, f'Groups lists it with who started it ({txt[:120]!r})')
A.wait_for_timeout(400); A.screenshot(path=SH + '302_groups_list_desktop.png')
A.click('.ak-dialog [data-act=tkJoin]'); t.wait(f"route.name==='talk'&&route.params[0]=={gid!r}", pg=A, label='joining opened the group')
A.wait_for_timeout(800)
t.ok('Rota swaps' in rows(A), 'now the group is in her list')
t.ok('Who can swap Saturday?' in A.inner_text('#tk-msgs-in') and 'joined the group' in A.inner_text('#tk-msgs-in'), 'she can read it and sees the line that she joined')
t.wait("(W().talk&&W().talk.unread>=0)", pg=B, label='phone is in sync')
t.wait(f"[...document.querySelectorAll('#tk-msgs-in .tk-sys')].some(x=>x.textContent.includes('Bola Boss joined the group'))", pg=B, label='Bimbo sees the join line live')

# ---------- 4. a private group stays out of the list, and the starter can open it
A.evaluate("location.hash='#/talk'"); A.wait_for_selector('#tk-list .tk-row', timeout=8000)
A.click('.tk-top [data-act=tkGroups]'); A.wait_for_selector('.ak-dialog', timeout=5000)
A.click('.ak-dialog button:has-text("New group")'); A.wait_for_selector('#tkgn2', timeout=5000)
A.fill('#tkgn2', 'Planning'); A.uncheck('#tkgo'); A.click('.ak-dialog button:has-text("Create group")'); A.wait_for_timeout(500)
t.ok('Pick at least one person' in A.inner_text('#toasts'), 'a private group needs someone in it')
A.click('.ak-dialog [name=who] >> nth=0'); A.click('.ak-dialog button:has-text("Create group")'); A.wait_for_timeout(1200)
pid = A.evaluate("route.params[0]")
t.ok(pid and pid != gid, 'the private group was made')
B.evaluate("location.hash='#/talk'"); t.wait("TK.loaded", pg=B, label='phone loaded rooms'); B.evaluate("tkSync()"); B.wait_for_timeout(1000)
t.ok('Planning' in rows(B), 'Bimbo was added to it, so it is in her list')
A.click('[data-act=tkInfo]'); A.wait_for_selector('.ak-dialog', timeout=5000)
t.ok('Only the people below can see this group' in A.inner_text('.ak-dialog') and A.locator('.ak-dialog button:has-text("Open to the workspace")').count() == 1, 'a private group says so and offers to open it')
A.click('.ak-dialog button:has-text("Open to the workspace")'); A.wait_for_timeout(1200)
t.ok('Open group' in A.inner_text('#tk-head'), 'after opening, the header says Open group')
A.click('[data-act=tkInfo]'); A.wait_for_selector('.ak-dialog', timeout=5000)
t.ok('Anyone in this workspace can find this group' in A.inner_text('.ak-dialog') and A.locator('.ak-dialog button:has-text("Make private")').count() == 1, 'and offers Make private')
A.screenshot(path=SH + '303_group_info_desktop.png')
A.click('.ak-dialog button:has-text("Close")')

# ---------- 5. phone: the list with the Groups link fits
go_talk(B)
B.screenshot(path=SH + '304_talk_list_phone.png')
t.ok(B.evaluate("document.documentElement.scrollWidth<=window.innerWidth+1"), 'team chat with the Groups link fits the phone')
t.ok(B.locator('#tk-list [data-act=tkGroups]').count() == 1, 'the list has a Find or start a group link')
t.done()
