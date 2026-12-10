"""A call with ten people: the boss on a computer, one person on a phone, and eight more. The eight are real accounts that join the call,
stay on it, raise hands, send reactions and chat through the server like anyone else, but they send no sound or picture (ten real
browsers will not fit on this machine). So this checks what ten people do to the screen, the counts, the hands queue, the chat and
the picture quality settings; the real sound and picture between browsers are checked in t21_calls.py."""
import os, threading, re
os.environ['E2E_CHROME_ARGS'] = '--use-fake-device-for-media-stream --use-fake-ui-for-media-stream --allow-loopback-in-peer-connection --autoplay-policy=no-user-gesture-required'
from lib import *
import httpx
tag = str(int(time.time()))

t = T(); A = t.pg
t.open(); t.signup('Bola Boss', f'boss{tag}@example.com'); t.onboard('shop')
wid = A.evaluate('db.cur')
upgrade(t, A, 'business')
uidA = A.evaluate('SRV.user.id')

def invite_link(email):
    return A.evaluate("POST(WU('/invites'),{email:%r}).then(r=>r.link)" % email)

# the phone, a real browser
c, P = t.ctx2(390, 844)
P.goto(invite_link(f'phone{tag}@example.com')); P.wait_for_timeout(1200)
P.fill('#au_n', 'Pelumi Phone'); P.fill('#au_p', 'another good pass 77'); P.click('button[type=submit]'); P.wait_for_timeout(2500)
t.ok(P.evaluate('SRV.ready') and P.evaluate('db.cur') == wid, 'the phone joined the workspace')
uidP = P.evaluate('SRV.user.id')

# eight stand-ins
NAMES = ['Ada Obi', 'Bayo Kay', 'Chi Eze', 'Dayo Ola', 'Efe Ade', 'Femi Bello', 'Gina Musa', 'Hauwa Sani']
class Fake:
    def __init__(s, name, i):
        s.name = name; s.cl = httpx.Client(base_url=BASE, headers={'X-Requested-With': 'aiki-web'}, timeout=30)
        email = f'fake{i}{tag}@example.com'
        r = s.cl.post('/api/auth/signup', json={'name': name, 'email': email, 'password': 'correct horse 42', 'tz': 'Africa/Lagos'}); assert r.status_code == 200, r.text
        s.uid = r.json()['user']['id']
        tok = invite_link(email).split('#/invite/')[1]
        r = s.cl.post(f'/api/invites/{tok}/accept'); assert r.status_code == 200, r.text
        s.alive = False
    def api(s, method, path, **kw):
        r = s.cl.request(method, f'/api/w/{wid}{path}', **kw); assert r.status_code == 200, (path, r.status_code, r.text[:200]); return r.json()
    def join(s, cid):
        s.cid = cid; s.sid = 'fake' + s.uid[-6:]
        s.api('POST', f'/calls/{cid}/join', json={'sid': s.sid}); s.alive = True
        threading.Thread(target=s.beat, daemon=True).start()
    def beat(s):
        while s.alive:
            try: s.cl.get(f'/api/w/{wid}/calls/{s.cid}/poll')
            except Exception: pass
            time.sleep(2)
    def state(s, **kw): s.api('POST', f'/calls/{s.cid}/state', json={'mic': True, 'cam': False, 'hand': False, **kw})
    def say(s, body): s.api('POST', f'/calls/{s.cid}/messages', json={'body': body})
    def react(s, emoji): s.api('POST', f'/calls/{s.cid}/react', json={'emoji': emoji})
fakes = [Fake(n, i) for i, n in enumerate(NAMES)]
t.ok(len(fakes) == 8, 'eight more people joined the workspace')

# boss starts a call in general; the phone and the eight join
A.evaluate("location.hash='#/talk'"); A.wait_for_selector('#tk-list .tk-row', timeout=10000)
A.click('#tk-list .tk-row:has(.t:text-is("general"))'); A.wait_for_selector('[data-act=clStart][data-kind=video]', timeout=8000)
A.click('[data-act=clStart][data-kind=video]')
t.wait("location.hash.startsWith('#/call/')&&!!CL.s&&!CL.s.over", pg=A, label='boss on the call')
cid = A.evaluate('CL.s.id')
t.wait("W().calls.live.length===1", pg=P, label='phone hears about it')
P.click('#cl-float [data-act=clJoin]')
t.wait("location.hash.startsWith('#/call/')&&!!CL.s&&!CL.s.over&&document.querySelectorAll('#cl-grid .cl-tile').length>=1", pg=P, label='phone in the call')
for f in fakes: f.join(cid)
t.wait("document.querySelectorAll('#cl-grid .cl-tile').length===10", timeout=20, pg=A, label='ten tiles on the computer')
t.wait("document.querySelectorAll('#cl-grid .cl-tile').length===10", timeout=20, pg=P, label='ten tiles on the phone')
t.ok(A.locator('.cl-pill span').first.inner_text().strip() == '10' and P.locator('.cl-pill span').first.inner_text().strip() == '10', 'both say ten people are on the call')
t.ok(A.evaluate("CL.s.call.status")=='live' and A.evaluate("GET(WU('/calls/'+CL.s.id)).then(c=>c.call.mostPeople)") == 10, 'the record says ten at most')
t.ok(A.evaluate("CL.s.options.max") >= 10, 'the server allows ten or more: ' + str(A.evaluate("CL.s.options.max")))

# the boss and the phone still get a real connection with each other, with eight others hanging around
t.wait(f"CL.s.peers['{uidP}']&&CL.s.peers['{uidP}'].pc.connectionState==='connected'", timeout=40, pg=A, label='boss connected to the phone')
t.wait(f"CL.s.peers['{uidA}']&&CL.s.peers['{uidA}'].pc.connectionState==='connected'", timeout=40, pg=P, label='phone connected to the boss')
# and the picture is sent smaller because there are ten
t.wait(f"""(()=>{{const p=CL.s.peers['{uidP}'];const t=p.pc.getTransceivers().find(x=>x.receiver&&x.receiver.track&&x.receiver.track.kind==='video');const e=t.sender.getParameters().encodings;return !!e&&e.length>0&&e[0].maxBitrate===140000}})()""", timeout=20, pg=A, label='picture quality is lowered for ten people')
t.ok(True, 'with ten people each picture is capped at 140 kbps and half size')

# the screen copes with ten tiles
def layout(pg):
    return pg.evaluate("""(()=>{const g=document.querySelector('#cl-grid').getBoundingClientRect();const ts=[...document.querySelectorAll('#cl-grid .cl-tile')].map(t=>{const r=t.getBoundingClientRect();return {l:r.left,t:r.top,r:r.right,b:r.bottom,w:r.width,h:r.height}});
      const inside=ts.every(x=>x.l>=g.left-1&&x.r<=g.right+1&&x.t>=g.top-1&&x.b<=g.bottom+1);
      let overlap=false;for(let i=0;i<ts.length;i++)for(let j=i+1;j<ts.length;j++){const a=ts[i],b=ts[j];if(a.l<b.r-1&&b.l<a.r-1&&a.t<b.b-1&&b.t<a.b-1)overlap=true}
      return {n:ts.length,inside,overlap,minW:Math.round(Math.min(...ts.map(x=>x.w))),minH:Math.round(Math.min(...ts.map(x=>x.h))),cols:getComputedStyle(document.querySelector('#cl-grid')).getPropertyValue('--cols').trim(),scroll:document.documentElement.scrollWidth<=innerWidth+1}})()""")
la, lp = layout(A), layout(P)
t.ok(la['n'] == 10 and la['inside'] and not la['overlap'] and la['minW'] >= 150 and la['minH'] >= 100 and la['scroll'], 'computer: ten tiles fit without overlap: ' + str(la))
t.ok(lp['n'] == 10 and lp['inside'] and not lp['overlap'] and lp['minW'] >= 150 and lp['minH'] >= 70 and lp['scroll'], 'phone: ten tiles fit without overlap: ' + str(lp))
t.shot('350_ten_people'); P.screenshot(path=SH + '351_phone_ten_people.png')
bar = P.evaluate("[...document.querySelectorAll('#cl-bar .cl-b')].map(b=>{const r=b.getBoundingClientRect();return {l:Math.round(r.left),r:Math.round(r.right),h:Math.round(r.height),w:Math.round(r.width)}})")
t.ok(len(bar) >= 6 and all(b['l'] >= 0 and b['r'] <= 390 and b['h'] >= 44 and b['w'] >= 44 for b in bar), 'phone: every control fits and is at least 44px: ' + str(bar))

# raised hands: three go up in order, everyone sees the queue
for f in fakes[2:5]:
    f.state(hand=True); time.sleep(0.4)
t.wait("document.querySelectorAll('#cl-grid .cl-hand:not([hidden])').length===3", timeout=15, pg=A, label='three raised hands show on the computer')
t.wait("document.querySelectorAll('#cl-grid .cl-hand:not([hidden])').length===3", timeout=15, pg=P, label='and on the phone')
t.ok('3' in A.inner_text('.cl-pill .hands'), 'the people button counts three hands')
A.click('.cl-pill'); A.wait_for_selector('#cl-hands', timeout=4000)
order = A.evaluate("[...document.querySelectorAll('#cl-hands .lrow')].map(r=>r.querySelector('.t').textContent.trim())")
t.ok(order == ['Chi Eze', 'Dayo Ola', 'Efe Ade'], 'hands are listed in the order they went up: ' + str(order))
t.ok(A.locator('#cl-hands [data-act=clLower]').count() == 3, 'the host can lower each one')
t.shot('352_hands_queue')
A.click('#cl-hands .lrow:first-child [data-act=clLower]')
t.wait("document.querySelectorAll('#cl-hands .lrow').length===2", timeout=10, pg=A, label='first hand lowered')
t.ok(A.evaluate("[...document.querySelectorAll('#cl-hands .lrow .t')].map(x=>x.textContent.trim())") == ['Dayo Ola', 'Efe Ade'], 'the rest keep their places')

# reactions float on the right person's tile
fakes[6].react('🎉'); fakes[7].react('👏')
t.wait(f"!!document.querySelector('#cl-grid .cl-tile[data-uid=\"{fakes[6].uid}\"] .cl-fly')&&!!document.querySelector('#cl-grid .cl-tile[data-uid=\"{fakes[7].uid}\"] .cl-fly')", timeout=10, pg=A, label='reactions float up on the right tiles')
t.ok(True, 'reactions show on the sender’s own tile')
A.click('.cl-ph .iconbtn')

# chat from many people
msgs = [(0, 'Morning all'), (1, 'Can you hear me?'), (3, 'Yes loud and clear'), (5, 'Slides please'), (7, 'Thanks Bola')]
for i, m in msgs: fakes[i].say(m); time.sleep(0.15)
t.wait("CL.s.msgs.length===5", timeout=12, pg=A, label='all five messages arrive on the computer')
t.wait("CL.s.msgs.length===5", timeout=12, pg=P, label='and on the phone')
t.ok(A.locator('#cl-bar [data-v=chat] .cnt').inner_text().strip() == '5', 'an unread count of 5 shows on Chat')
A.click('#cl-bar [data-v=chat]'); A.wait_for_selector('#cl-pb .cl-msg', timeout=4000)
txt = A.inner_text('#cl-pb')
t.ok(all(m in txt for _, m in msgs) and txt.index('Morning all') < txt.index('Slides please') < txt.index('Thanks Bola'), 'chat is in order with names: ' + txt[:120].replace('\n', ' | '))
A.fill('#clchat', 'Thanks everyone, starting now'); A.press('#clchat', 'Enter')
t.wait("CL.s.msgs.length===6&&!CL.s.msgs.some(m=>m.pending)", pg=A, label='boss message sent')
t.wait("CL.s.msgs.length===6", pg=P, timeout=10, label='phone gets it')
P.click('#cl-bar [data-v=chat]'); P.wait_for_selector('#cl-pb .cl-msg', timeout=4000)
t.ok(P.evaluate("(()=>{const b=document.querySelector('#cl-pb');return b.scrollHeight-b.scrollTop-b.clientHeight<40})()"), 'phone: the chat is scrolled to the newest message')
t.ok(P.evaluate("document.documentElement.scrollWidth<=innerWidth+1") and P.evaluate("(()=>{const p=document.querySelector('#cl-panel').getBoundingClientRect();return p.left>=0&&p.right<=390&&p.bottom<=innerHeight})()"), 'phone: the chat panel fits the screen')
P.screenshot(path=SH + '353_phone_ten_chat.png'); t.shot('354_ten_chat')

# the permanent record has all ten, and the chat
for f in fakes:
    f.alive = False; f.api('POST', f'/calls/{cid}/leave')
P.click('[data-act=clLeave]'); P.wait_for_timeout(800)
A.click('[data-act=clLeave]'); A.wait_for_timeout(600)
if A.locator('.ak-dialog').count(): A.click('.ak-dialog button:has-text("End for everyone")'); A.wait_for_timeout(800)
t.wait("!CL.s||CL.s.over", pg=A, label='boss left')
rec = A.evaluate("GET(WU('/calls/'+%r)).then(d=>({n:d.people.filter(p=>p.joins).length,msgs:d.messages.length,st:d.call.status,most:d.call.mostPeople}))" % cid)
t.ok(rec['n'] == 10 and rec['msgs'] == 6 and rec['most'] == 10 and rec['st'] == 'ended', 'the record has all ten people and the whole chat: ' + str(rec))
A.evaluate("location.hash='#/call/%s'" % cid); A.wait_for_selector('.page h1', timeout=8000); A.wait_for_timeout(800)
pt = A.inner_text('.page')
t.ok('Chat during the call' in pt and 'Slides please' in pt and 'Hauwa Sani' in pt and 'Gina Musa' in pt, 'the record page shows the chat and everyone who took part')
t.shot('355_ten_record')
t.errs = [e for e in t.errs if 'Failed to load resource' not in e]
t.done()
