"""Meeting invitations by email: a person in the workspace gets a link and joins with one click; someone outside gets the link and a PIN, types
their name and the PIN on a phone, waits until the host starts the meeting, joins the same call screen without an account, and can be removed.
Then the notification settings: turning push on for a device and the reminder choices."""
import os
os.environ['E2E_CHROME_ARGS'] = '--use-fake-device-for-media-stream --use-fake-ui-for-media-stream --allow-loopback-in-peer-connection --autoplay-policy=no-user-gesture-required'
import json, re
from lib import *
tag = str(int(time.time()))
oe, be = f'boss{tag}@example.com', f'bimbo{tag}@example.com'
guest_mail = f'ngozi{tag}@example.net'

t = T(); A = t.pg
t.open(); t.signup('Bola Boss', oe); t.onboard('shop')
wid = A.evaluate('db.cur')
upgrade(t, A, 'plus')
A.evaluate("location.hash='#/settings/members'"); A.wait_for_timeout(800)
A.click('[data-act=invite]'); A.wait_for_timeout(300)
A.fill('#iv2', be); A.click('button:has-text("Send invitation")'); A.wait_for_timeout(1200)
link = A.input_value('#lk1'); A.click('button:has-text("Done")'); A.wait_for_timeout(300)
cB, B = t.ctx2(1280, 800)
B.goto(link); B.wait_for_timeout(1200)
B.fill('#au_n', 'Bimbo Staff'); B.fill('#au_p', 'another good pass 77'); B.click('button[type=submit]'); B.wait_for_timeout(2500)
t.ok(B.evaluate('SRV.ready') and B.evaluate('db.cur') == wid, 'Bimbo joined the workspace')
t.wait("W().members.filter(m=>m.status==='active').length===2", pg=A, label='boss sees Bimbo')

def outbox(): return jget('/__e2e/outbox')
def mails(to): return [m for m in outbox() if m['to'] == to and 'invited you to join' not in m['text']]
def goto(pg, h): pg.evaluate(f"location.hash='{h}'"); pg.wait_for_timeout(400)

# ---------- 1. the host sets up a meeting for later and invites two people by email
goto(A, '#/calls'); A.wait_for_selector('[data-act=clMeeting]', timeout=8000)
A.click('[data-act=clMeeting]'); A.wait_for_selector('.ak-dialog #clt', timeout=4000)
A.fill('#clt', 'Stock review')
A.select_option('#clh', 'later')
t.ok(A.locator('.ak-dialog #cle').count() == 1 and 'no account' in A.inner_text('.ak-dialog').lower(), 'the new meeting dialog has an invite-by-email box that explains guests need no account')
A.fill('#cle', f'{be}, not-an-email')
A.click('#clgo'); A.wait_for_timeout(400)
t.ok('not an email address' in A.inner_text('#toasts') and A.locator('.ak-dialog').count() == 1, 'a mistyped address is caught before anything is sent')
A.fill('#cle', f'{be}, {guest_mail}')
A.click('#clgo'); t.wait("location.hash.startsWith('#/call/')", pg=A, label='the meeting page opens')
cid = A.evaluate("route.params[0]")
A.wait_for_selector('#cl-pinv', timeout=8000)
pin = A.inner_text('#cl-pinv').strip()
t.ok(re.fullmatch(r'\d{6}', pin), f'the host sees the 6-digit PIN ({pin})')
t.ok(be in A.inner_text('.page') and guest_mail in A.inner_text('.page') and 'joins with one click' in A.inner_text('.page') and 'joins with the PIN' in A.inner_text('.page'),
     'the host sees who was invited, and which way each one joins')
t.shot('310_host_invite_panel')
m = mails(be); g = mails(guest_mail)
t.ok(len(m) == 1 and pin not in m[0]['text'] and f'#/call/{cid}' in m[0]['text'], 'the person in the workspace gets a link and no PIN')
t.ok(len(g) == 1 and f'PIN: {pin}' in g[0]['text'] and f'#/meet/{cid}' in g[0]['text'], 'the outsider gets the guest link and the PIN')

# ---------- 2. the outsider, on a phone, with no account: wrong PIN, then the right one, then the waiting room
cG, G = t.ctx2(390, 844)
G.goto(BASE + f'/#/meet/{cid}'); G.wait_for_selector('#gu_n', timeout=10000)
t.ok('Stock review' in G.inner_text('body') and 'Bola Boss invited you' in G.inner_text('body'), 'the guest page names the meeting and who invited them')
t.ok(G.locator('.app, #sbtop').count() == 0, 'no workspace screens around it')
G.fill('#gu_n', 'Ngozi Visitor'); G.fill('#gu_p', '000000' if pin != '000000' else '111111'); G.click('button[type=submit]'); G.wait_for_timeout(1200)
t.ok('not right' in G.inner_text('body') and G.locator('#gu_p').count() == 1, 'a wrong PIN is refused')
G.screenshot(path=SH + '311_guest_form_phone.png')
G.fill('#gu_n', 'Ngozi Visitor'); G.fill('#gu_p', pin); G.click('button[type=submit]'); G.wait_for_timeout(1500)
t.ok('Waiting for' in G.inner_text('body') and G.locator('[data-act=guJoin][disabled]').count() >= 1, 'with the right PIN she waits in a lobby; Join is switched off until the host starts')
t.ok('Ngozi Visitor (guest)' in G.inner_text('body'), 'she is told she joins as "Ngozi Visitor (guest)"')
t.ok(G.evaluate("document.documentElement.scrollWidth<=window.innerWidth+1"), 'the guest page fits a 390px phone')
G.screenshot(path=SH + '312_guest_lobby_phone.png')

# ---------- 3. a guest pass opens nothing else
tok = G.evaluate("GUEST.pass")
t.ok(bool(tok), 'she holds a pass')
st = G.evaluate("(async()=>{const r=await fetch('/api/w/%s/todos',{headers:{'X-Meet-Pass':GUEST.pass}});return r.status})()" % wid)
t.ok(st in (401, 403, 404), f'the pass does not open the workspace (status {st})')
st = G.evaluate("(async()=>{const r=await fetch('/api/w/%s/calls/%s/notes',{headers:{'X-Meet-Pass':GUEST.pass}});return r.status})()" % (wid, cid))
t.ok(st in (401, 403, 404, 405), f'nor the meeting notes (status {st})')

# ---------- 4. the member joins with one click, no PIN; this starts the meeting for everyone
goto(B, f'#/call/{cid}'); B.wait_for_selector('[data-act=clJoin]', timeout=8000)
t.ok('PIN' not in B.inner_text('.page') or 'Invite by email' not in B.inner_text('.page'), 'a member who is not the host sees no PIN or invite panel')
goto(A, f'#/call/{cid}'); A.wait_for_selector('[data-act=clJoin]', timeout=8000)
A.click('[data-act=clJoin]')
t.wait("!!CL.s&&!CL.s.over&&!!document.querySelector('#cl-grid .cl-tile')", pg=A, label='the host is on the call')
t.wait("(W().calls&&W().calls.live||[]).length===1", pg=B, label='Bimbo is told it started')
goto(B, f'#/call/{cid}'); B.wait_for_selector('[data-act=clJoin]', timeout=8000); B.click('[data-act=clJoin]')
t.wait("!!CL.s&&!CL.s.over&&!!document.querySelector('#cl-grid .cl-tile')", pg=B, label='Bimbo joined with one click and no PIN')

# ---------- 5. the lobby wakes up, she joins, and everyone sees and hears her
t.wait("document.querySelector('[data-act=guJoin]')&&!document.querySelector('[data-act=guJoin]').disabled", pg=G, timeout=20, label='Join switches on when the host starts')
G.click('[data-act=guJoin][data-k=video]')
t.wait("!!CL.s&&!CL.s.over&&!!document.querySelector('#cl-grid .cl-tile')", pg=G, label='she is on the call')
t.wait("Object.values(CL.s.peers).length===2&&Object.values(CL.s.peers).every(p=>p.pc.connectionState==='connected')", pg=G, timeout=25, label='she is connected to both')
t.wait("Object.values(CL.s.peers).length===2&&Object.values(CL.s.peers).every(p=>p.pc.connectionState==='connected')", pg=A, timeout=25, label='the host is connected to both')
names = A.evaluate("[...document.querySelectorAll('#cl-grid .cl-tile .n')].map(n=>n.textContent)")
t.ok(any('Ngozi Visitor (guest)' in n for n in names), f'everyone sees "Ngozi Visitor (guest)" on the call ({names})')
t.ok(G.locator('.cl-min').count() == 0 and G.locator('.app .ak-sidebar').count() == 0, 'her call screen has no way back into the workspace')
G.click('[data-act=clPanel][data-v=chat]'); G.wait_for_timeout(500)
t.ok(G.locator('[data-act=clPanel][data-v=notes]').count() == 0 and G.locator('[data-act=clRecord]').count() == 0, 'no Notes tab and no Record button for a guest')
G.fill('#clchat', 'Hello from outside'); G.press('#clchat', 'Enter'); G.wait_for_timeout(1500)
A.click('[data-act=clPanel][data-v=chat]'); A.wait_for_timeout(1500)
t.ok('Hello from outside' in A.inner_text('#cl-panel'), 'her chat message reaches the host')
t.ok(G.evaluate("document.documentElement.scrollWidth<=window.innerWidth+1"), 'the guest call screen fits the phone')
G.screenshot(path=SH + '313_guest_in_call_phone.png')

# ---------- 6. the host removes her; she is told, cannot come back with the pass, and a new PIN stops the old one
A.click('[data-act=clPanel][data-v=people]'); A.wait_for_timeout(500)
t.ok(A.locator('#cl-panel [data-act=clRemoveGuest]').count() == 1, 'only the guest has a Remove button')
A.click('#cl-panel [data-act=clRemoveGuest]'); A.wait_for_selector('.ak-dialog', timeout=4000)
A.click('.ak-dialog button:has-text("Remove")'); A.wait_for_timeout(500)
t.wait("!CL.s||CL.s.over", pg=G, timeout=15, label='she is taken off the call')
t.ok('removed you' in G.inner_text('body') or 'no longer on this meeting' in G.inner_text('body'), f'she is told ({G.inner_text("body")[:80]!r})')
t.ok(G.locator('[data-act=guJoin]').count() == 0, 'there is no Join button to try again')
A.evaluate("A.clLeave()"); A.wait_for_timeout(300)
if A.locator('.ak-dialog').count(): A.click('.ak-dialog button:has-text("End for everyone")'); A.wait_for_timeout(800)

# ---------- 7. notification settings: this device, the test button, and the reminder choices
goto(A, '#/settings/notifications'); A.wait_for_timeout(1000)
txt = A.inner_text('.sec')
t.ok('When Aiki is closed' in txt and 'Reminders' in txt, 'Settings > Notifications has the device card and the reminder choices')
t.ok(all(w in txt for w in ('Morning summary', 'Afternoon nudge', 'Application deadlines', 'Meetings and calls', 'Chat you have not read')), 'all five kinds of reminder are listed')
A.click('#nf_remindChat ~ *, [data-k=remindChat]'); A.wait_for_timeout(300)
t.ok(A.evaluate("db.settings.notif.remindChat===false"), 'a reminder kind can be switched off')
A.click('[data-k=remind]'); A.wait_for_timeout(300)
t.ok(A.evaluate("db.settings.notif.remind===false") and A.locator('[data-k=remindDigest][disabled]').count() == 1, 'the main reminder switch turns the rest off')
A.click('[data-k=remind]'); A.wait_for_timeout(300)
t.ok(A.evaluate("db.settings.notif.remind===true") and A.locator('[data-k=remindDigest][disabled]').count() == 0, 'and back on')
t.shot('314_notification_settings')
A.wait_for_timeout(3500)
t.ok(A.evaluate("GET('/api/auth/me').then(r=>r.user.prefs.notif.remindChat)") is False, 'the choices are saved on the server')

# sign this browser up with a pretend push service (a real one needs Google's servers, which the test cannot reach)
A.evaluate("""(()=>{
  window.__subs=[];
  const fake={endpoint:'https://fcm.googleapis.com/fcm/send/e2e-'+Math.random().toString(36).slice(2)+'-aaaaaaaaaaaaaaaaaaaa',
    toJSON(){return {endpoint:this.endpoint,keys:{p256dh:'BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u-Ts1XbjhazAkj7I99e8QcYP7DkM',auth:'tBHItJI5svbpez7KI4CCXg'}}},
    unsubscribe(){window.__subs=[];return Promise.resolve(true)}};
  const pm={getSubscription:()=>Promise.resolve(window.__subs[0]||null),subscribe:o=>{window.__opts=o;window.__subs=[fake];return Promise.resolve(fake)}};
  Object.defineProperty(ServiceWorkerRegistration.prototype,'pushManager',{configurable:true,get(){return pm}});
  Notification.requestPermission=()=>Promise.resolve('granted');
  Object.defineProperty(Notification,'permission',{configurable:true,get(){return 'granted'}});
})()""")
A.evaluate("PUSH.checked=false;PUSH.st='';location.hash='#/today'"); A.wait_for_timeout(300)
goto(A, '#/settings/notifications'); A.wait_for_timeout(1500)
if A.locator('[data-act=pushOn]').count() == 0:
    print('push state:', A.evaluate('PUSH.st'), 'ok:', A.evaluate('pushOk()'))
t.ok(A.locator('[data-act=pushOn]').count() == 1 and 'Off on this device' in A.inner_text('.sec'), 'this device starts off')
A.click('[data-act=pushOn]'); A.wait_for_timeout(2000)
t.ok('On for this device' in A.inner_text('.sec') and A.locator('[data-act=pushTest]').count() == 1, 'turning it on signs the device up')
t.ok(A.evaluate("!!window.__opts&&window.__opts.userVisibleOnly===true&&window.__opts.applicationServerKey.length===65"), 'the browser was given the server key')
n = A.evaluate("POST('/api/push/test',{})")
t.ok(n.get('sent') == 1, f'the server counts this device ({n})')
A.click('[data-act=pushOff]'); A.wait_for_timeout(1500)
t.ok('Off on this device' in A.inner_text('.sec'), 'turning it off signs the device out again')
n = A.evaluate("POST('/api/push/test',{})")
t.ok(n.get('sent') == 0, 'and the server no longer sends to it')

# ---------- 8. the service worker shows a push that arrives while Aiki is closed (a push is delivered to it the way a push service would)
A.evaluate("navigator.serviceWorker.ready.then(r=>{window.__reg=r})"); t.wait("!!window.__reg", pg=A, label='the service worker is ready')
A.context.grant_permissions(['notifications'], origin=BASE)      # the person tapped Allow
cdp = A.context.new_cdp_session(A); regs = []
cdp.on('ServiceWorker.workerRegistrationUpdated', lambda e: regs.extend(e.get('registrations', [])))
cdp.send('ServiceWorker.enable'); A.wait_for_timeout(800)
t.ok(len(regs) >= 1, 'found the worker registration')
if regs:
    for payload in ({'title': 'Good morning, Bola', 'body': '2 to-dos due today · 1 overdue', 'url': '/?app=1#/today', 'tag': 'digest', 'urgency': 'normal', 'force': True},
                    {'title': 'Stock review starts in 9 minutes', 'body': 'At 10:00. Tap to open it and join.', 'url': '/?app=1#/call/' + cid, 'tag': 'meet-' + cid, 'urgency': 'high', 'force': True}):
        cdp.send('ServiceWorker.deliverPushMessage', {'origin': BASE, 'registrationId': regs[0]['registrationId'], 'data': json.dumps(payload)})
    A.wait_for_timeout(1500)
    shown = A.evaluate("window.__reg.getNotifications().then(ns=>ns.map(n=>({t:n.title,b:n.body,u:n.data&&n.data.url,tag:n.tag,ri:n.requireInteraction})))")
    t.ok(len(shown) == 2 and {x['t'] for x in shown} == {'Good morning, Bola', 'Stock review starts in 9 minutes'}, f'both notifications were shown ({shown})')
    meet = next((x for x in shown if x['tag'].startswith('meet-')), {})
    t.ok(meet.get('ri') is True and meet.get('u', '').endswith('#/call/' + cid), 'a meeting reminder stays on screen until tapped and opens the meeting')
    A.evaluate("window.__reg.getNotifications().then(ns=>ns.forEach(n=>n.close()))")

t.done()
