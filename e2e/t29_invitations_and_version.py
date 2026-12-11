"""A person who signed up without the invitation link still finds the invitation (after confirming the address), joins from the
workspace list, and then sees both workspaces. A page that is older than the server says so and offers a refresh."""
from lib import *
import re
tag = str(int(time.time()))
oe, be = f'owner{tag}@example.com', f'later{tag}@example.com'

t = T(); A = t.pg
t.open(); t.signup('Olu Owner', oe); t.onboard('shop')
owner_ws = A.evaluate('db.cur')
upgrade(t, A, 'plus')
A.evaluate("location.hash='#/settings/members'"); A.wait_for_timeout(800)
A.click('[data-act=invite]'); A.wait_for_timeout(300)
A.fill('#iv2', be); A.click('button:has-text("Send invitation")'); A.wait_for_timeout(1200)
A.click('button:has-text("Done")'); A.wait_for_timeout(300)

# ---------- B opens the site on their own and signs up: no link was used
cB, B = t.ctx2(1280, 800)
B.goto(BASE + '/?app=1'); B.wait_for_timeout(600)
B.click('text=Create an account'); B.fill('#au_n', 'Bola Later'); B.fill('#au_e', be); B.fill('#au_p', 'another good pass 77'); B.click('button[type=submit]'); B.wait_for_timeout(1500)
B.click('button[data-v=blank]'); B.click('text=Continue'); B.click('text=Open my workspace'); B.wait_for_timeout(1200)
own = B.evaluate('db.cur')
t.ok(own != owner_ws and B.evaluate('SRV.workspaces.length') == 1, 'Bola has only her own workspace so far')
t.ok(B.evaluate("W().todos.length") == 0, 'her new workspace has no to-dos in it')

B.evaluate("location.hash='#/spaces'"); B.wait_for_selector('#wslist', timeout=6000)
t.wait("WB.invKey!==''", pg=B, label='invitations were asked for')
txt = B.inner_text('#wslist')
t.ok('Someone invited your email address' in txt and B.locator('#wslist [data-act=invJoin]').count() == 0, f'unconfirmed address: told there is an invitation, but cannot join yet ({txt[:90]!r})')
t.ok('Second' not in txt and owner_ws not in B.inner_html('#wslist'), 'no workspace name is shown before the address is confirmed')

# confirm the address with the code the server sent (the e2e server has no mail service, so read it from its outbox)
B.evaluate("POST('/api/invites/mine/confirm')")
mail = [m for m in jget('/__e2e/outbox') if m['to'] == be][-1]
code = re.search(r'\b(\d{6})\b', mail['text']).group(1)
B.evaluate(f"POST('/api/auth/verify-code',{{email:{be!r},code:{code!r}}})")
B.evaluate("invLoad(true)"); t.wait("WB.inv.length===1", pg=B, label='the invitation shows up')
row = B.inner_text('#wslist .wsrow.inv')
t.ok('Olu' in row and 'Member' in row and B.locator('#wslist [data-act=invJoin]').count() == 1, f'invitation row names who invited her and offers Join ({row!r})')
t.ok(B.locator('.ak-ws .wsb').inner_text().strip() == '1', 'the workspace button carries 1 for the waiting invitation')
B.screenshot(path=SH + '290_invitation_desktop.png')

# the same on a phone
B.set_viewport_size({'width': 390, 'height': 844}); B.wait_for_timeout(500)
t.ok(B.evaluate("document.documentElement.scrollWidth<=window.innerWidth+1"), 'the invitation row fits a 390px phone')
t.ok(B.evaluate("[...document.querySelectorAll('#wslist .wsrow.inv button')].every(b=>b.getBoundingClientRect().height>=36&&b.getBoundingClientRect().right<=window.innerWidth)"), 'Join and Decline are reachable on a phone')
B.screenshot(path=SH + '291_invitation_phone.png')
B.set_viewport_size({'width': 1280, 'height': 800}); B.wait_for_timeout(300)

# ---------- join from the list
B.click('#wslist [data-act=invJoin]'); t.wait(f"db.cur=={owner_ws!r}&&SRV.ready", pg=B, label='joined and opened the invited workspace')
t.ok(B.evaluate('SRV.workspaces.length') == 2, 'Bola now belongs to two workspaces')
B.evaluate("location.hash='#/spaces'"); B.wait_for_selector('#wslist .wsrow', timeout=6000); B.wait_for_timeout(500)
rows = B.evaluate("[...document.querySelectorAll('#wslist .wsrow')].map(r=>r.innerText.replace(/\\s+/g,' ').trim())")
t.ok(len(rows) == 2 and not B.locator('#wslist [data-act=invJoin]').count(), f'both workspaces are listed and the invitation is gone ({rows})')
t.wait("W().members.some(m=>m.name==='Bola Later')", pg=A, label='owner sees Bola as a member')

# ---------- a page older than the server
t.ok(B.locator('#newver').count() == 0, 'no version notice while the page is the newest copy')
real = B.evaluate("fetch('/api/config').then(r=>r.json())")
real['build'] = 'ffffffffffff'
B.route('**/api/config', lambda r: r.fulfill(status=200, content_type='application/json', body=json.dumps(real)))
B.evaluate("buildCheck()"); t.wait("!!document.querySelector('#newver')", pg=B, label='the notice appears when the server has a newer build')
t.ok('newer version' in B.inner_text('#newver') and B.locator('#newver [data-act=reloadApp]').count() == 1, 'it says so and offers Refresh')
B.screenshot(path=SH + '292_new_version.png')
B.click('#newver [data-act=newVerHide]'); B.wait_for_timeout(200)
t.ok(B.locator('#newver').count() == 0, 'it can be dismissed')
B.unroute('**/api/config')
t.done()
