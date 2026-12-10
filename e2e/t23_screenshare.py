"""Sharing a screen in a call, with three real browsers (the boss, a second computer, a phone) and a fake camera and microphone.
The browser's own "choose a screen" window cannot be opened here, so getDisplayMedia is replaced by a moving picture drawn on a canvas;
everything after that is real: the picture travels over the real peer connections, is decoded by the others and shown big."""
import os
os.environ['E2E_CHROME_ARGS'] = '--use-fake-device-for-media-stream --use-fake-ui-for-media-stream --allow-loopback-in-peer-connection --autoplay-policy=no-user-gesture-required'
from lib import *
tag = str(int(time.time()))
t = T(); A = t.pg
t.open(); t.signup('Bola Boss', f'boss{tag}@example.com'); t.onboard('shop')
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
cB, B = join(invite(f'bimbo{tag}@example.com'), 'Bimbo Staff')
cC, C = join(invite(f'chidi{tag}@example.com'), 'Chidi Phone', 390, 844)
t.wait("W().members.filter(m=>m.status==='active').length===3", pg=A, label='boss sees everyone')
uidA, uidB, uidC = A.evaluate('SRV.user.id'), B.evaluate('SRV.user.id'), C.evaluate('SRV.user.id')

STUB = """(()=>{navigator.mediaDevices.getDisplayMedia=async()=>{
  const cv=document.createElement('canvas');cv.width=1280;cv.height=720;const g=cv.getContext('2d');let n=0;
  const draw=()=>{n++;g.fillStyle=n%2?'#0a8':'#06c';g.fillRect(0,0,1280,720);g.fillStyle='#fff';g.font='90px sans-serif';g.fillText('SHARED '+n,120,320)};
  draw();setInterval(draw,100);const st=cv.captureStream(10);window.__shareTrack=st.getVideoTracks()[0];return st}})()"""

# a channel call with all three
A.evaluate("location.hash='#/talk'"); A.wait_for_selector('#tk-list .tk-row', timeout=10000)
A.click('#tk-list .tk-row:has(.t:text-is("general"))'); A.wait_for_selector('[data-act=clStart][data-kind=video]', timeout=8000)
A.click('[data-act=clStart][data-kind=video]')
t.wait("location.hash.startsWith('#/call/')&&!!CL.s&&!CL.s.over", pg=A, label='boss on the call')
cid = A.evaluate('CL.s.id')
for pg in (B, C):
    t.wait("W().calls.live.length===1", pg=pg, label='they hear about the call')
    pg.click('#cl-float [data-act=clJoin]')
    t.wait("location.hash.startsWith('#/call/')&&!!CL.s&&!CL.s.over", pg=pg, label='joined')
def peers_ok(pg): return pg.evaluate("Object.values(CL.s.peers).length===2&&Object.values(CL.s.peers).every(p=>p.pc.connectionState==='connected')")
for pg in (A, B, C): t.wait("Object.values(CL.s.peers).length===2&&Object.values(CL.s.peers).every(p=>p.pc.connectionState==='connected')", timeout=40, pg=pg, label='all connected')
t.ok(all(peers_ok(p) for p in (A, B, C)), 'three people are connected to each other')
t.ok(all(p.evaluate("Object.values(CL.s.peers).every(x=>x.pc.getTransceivers().filter(t=>t.receiver.track.kind==='video').length===2)") for p in (A, B, C)), 'every connection has a camera line and a screen line ready')
for pg in (A, B, C): pg.evaluate(STUB)
t.ok(A.locator('[data-act=clShare]').count() == 1 and C.locator('[data-act=clShare]').count() == 1, 'the controls have a Share button')
t.ok(A.evaluate("document.querySelector('#cl-stage').hidden") and not A.evaluate("document.querySelector('.cl-body').classList.contains('sharing')"), 'no stage before anyone shares')

# ---------- Bimbo shares
B.click('[data-act=clShare]')
t.wait("CL.s.sharing===true", pg=B, label='Bimbo is sharing')
t.ok(B.locator('#cl-stage .cl-mine').count() == 1 and 'You are sharing' in B.inner_text('#cl-stage'), 'the sharer sees a "you are sharing" card, not a mirror of themselves')
t.ok(B.locator('[data-act=clShare][aria-pressed=true]').count() == 1, 'the Share button shows it is on')
for name, pg in (('boss', A), ('phone', C)):
    t.wait(f"!document.querySelector('#cl-stage').hidden&&document.querySelector('#cl-stage video')&&document.querySelector('#cl-stage video').videoWidth>0", timeout=30, pg=pg, label=name + ' sees the screen')
    v1 = pg.evaluate("document.querySelector('#cl-stage video').getVideoPlaybackQuality().totalVideoFrames"); time.sleep(1.5)
    v2 = pg.evaluate("document.querySelector('#cl-stage video').getVideoPlaybackQuality().totalVideoFrames")
    t.ok(v2 > v1 + 3, f'{name}: the shared screen is moving ({v1} to {v2} frames)')
    t.ok(pg.evaluate("document.querySelector('#cl-stage video').videoWidth") >= 640, f'{name}: the picture is large enough to read')
    px = pg.evaluate("""(()=>{const v=document.querySelector('#cl-stage video'),c=document.createElement('canvas');c.width=64;c.height=36;const g=c.getContext('2d');g.drawImage(v,0,0,64,36);const d=g.getImageData(4,4,1,1).data;return [d[0],d[1],d[2]]})()""")
    t.ok(px[0] + px[1] + px[2] > 100 and px[1] + px[2] > px[0], f'{name}: it is the shared picture (colour {px})')
    t.ok(pg.evaluate("document.querySelector('.cl-body').classList.contains('sharing')") and 'Bimbo Staff is sharing their screen' in pg.inner_text('#cl-stage'), f'{name}: the stage says who is sharing')
    t.ok(pg.evaluate("document.querySelectorAll('#cl-grid .cl-tile').length") == 3, f'{name}: everyone is still in the strip of faces')
# the camera pictures are not mixed up with the screen
t.ok(A.evaluate("Object.values(CL.s.peers).every(p=>p.stream.getVideoTracks().length<=1)"), 'the camera picture and the screen picture are kept apart')
# layout: desktop has the faces in a column beside the screen, the phone has them in a row under it
la = A.evaluate("(()=>{const s=document.querySelector('#cl-stage').getBoundingClientRect(),g=document.querySelector('#cl-grid').getBoundingClientRect();return {sw:Math.round(s.width),sh:Math.round(s.height),gw:Math.round(g.width),gh:Math.round(g.height),side:g.left>=s.right-1,over:document.documentElement.scrollWidth>innerWidth+1}})()")
t.ok(la['side'] and la['sw'] > 700 and la['gw'] < 260 and not la['over'], 'computer: the screen is big with the faces in a column beside it: ' + str(la))
lc = C.evaluate("(()=>{const s=document.querySelector('#cl-stage').getBoundingClientRect(),g=document.querySelector('#cl-grid').getBoundingClientRect();return {sw:Math.round(s.width),sh:Math.round(s.height),gh:Math.round(g.height),under:g.top>=s.bottom-1,inside:g.right<=innerWidth+1&&s.right<=innerWidth+1,over:document.documentElement.scrollWidth>innerWidth+1}})()")
t.ok(lc['under'] and lc['inside'] and not lc['over'] and lc['sh'] > 250 and lc['gh'] <= 120, 'phone: the screen is on top and the faces are in a row under it: ' + str(lc))
bar = C.evaluate("[...document.querySelectorAll('#cl-bar .cl-b')].map(b=>{const r=b.getBoundingClientRect();return [Math.round(r.left),Math.round(r.right),Math.round(r.height),Math.round(r.width)]})")
t.ok(len(bar) >= 8 and all(b[0] >= 0 and b[1] <= 390 and b[2] >= 44 and b[3] >= 44 for b in bar), 'phone: eight controls with Share all fit and can be tapped: ' + str(bar))
t.shot('360_screen_shared_computer'); C.screenshot(path=SH + '361_screen_shared_phone.png')
t.ok(A.evaluate("[...document.querySelectorAll('#cl-live')].map(e=>e.textContent).join('')").find('sharing their screen') >= 0, 'a screen reader is told that Bimbo started sharing')

# ---------- only one at a time
A.click('[data-act=clShare]'); A.wait_for_timeout(1500)
t.ok(A.evaluate("!CL.s.sharing") and 'already sharing' in A.inner_text('#toasts'), 'the boss cannot share at the same time: they are told who is sharing')
t.ok(A.evaluate("!CL.s.screenTrack&&!window.__shareTrack"), 'the boss’s browser was not even asked to capture the screen')
r = A.evaluate("POST(clU(CL.s,'/calls/'+CL.s.id+'/state'),{mic:true,cam:false,hand:false,share:true}).then(()=>'allowed',e=>e.status+' '+e.message)")   # two people pressing at the same moment: the server still lets only one
t.ok(str(r).startswith('409') and 'already sharing' in str(r), 'the server refuses a second share even if the page did not know yet: ' + str(r))
t.ok(A.evaluate("!(CL.s.people||[]).find(p=>p.uid===tkMe()).state.share"), 'and the boss is not marked as sharing')
C.click('[data-act=clShare]'); C.wait_for_timeout(1500)
t.ok(C.evaluate("!CL.s.sharing"), 'the phone cannot share at the same time either')

# ---------- the boss (host) stops Bimbo's share
t.ok(A.locator('#cl-stage [data-act=clStopShare]').count() == 1 and C.locator('#cl-stage [data-act=clStopShare]').count() == 0, 'only the host gets a Stop sharing button for someone else')
A.click('#cl-stage [data-act=clStopShare]')
t.wait("CL.s.sharing===false", timeout=12, pg=B, label='Bimbo’s share stops')
t.ok(B.evaluate("window.__shareTrack.readyState==='ended'"), 'Bimbo’s screen capture really stopped')
for name, pg in (('boss', A), ('phone', C), ('Bimbo', B)):
    t.wait("document.querySelector('#cl-stage').hidden", timeout=12, pg=pg, label=name + ' stage gone')
t.ok(A.evaluate("document.querySelectorAll('#cl-grid .cl-tile').length") == 3 and not A.evaluate("document.querySelector('#cl-grid').classList.contains('strip')"), 'the normal grid of faces is back')

# ---------- the phone shares, and stops with the browser's own stop button
C.click('[data-act=clShare]'); t.wait("CL.s.sharing===true", pg=C, label='phone is sharing')
t.wait("!document.querySelector('#cl-stage').hidden&&document.querySelector('#cl-stage video')&&document.querySelector('#cl-stage video').videoWidth>0", timeout=30, pg=B, label='Bimbo sees the phone’s screen')
t.ok('Chidi Phone is sharing their screen' in B.inner_text('#cl-stage'), 'the others are told who')
C.evaluate("window.__shareTrack.dispatchEvent(new Event('ended'))")   # the browser's own "Stop sharing" bar
t.wait("CL.s.sharing===false", pg=C, label='phone stopped')
t.wait("document.querySelector('#cl-stage').hidden", timeout=12, pg=B, label='Bimbo’s stage clears')

# ---------- recording a call with a shared screen
B.click('[data-act=clShare]'); t.wait("CL.s.sharing===true", pg=B, label='Bimbo shares again')
t.wait("!document.querySelector('#cl-stage').hidden&&document.querySelector('#cl-stage video')&&document.querySelector('#cl-stage video').videoWidth>0", timeout=30, pg=A, label='boss sees it again')
A.click('[data-act=clRecord]'); A.wait_for_selector('.ak-dialog button:has-text("Start recording")', timeout=5000); A.click('.ak-dialog button:has-text("Start recording")')
t.wait("!!CL.s.rec", pg=A, label='recording')
t.ok(A.evaluate("!!CL.s.mix&&!!(()=>{try{clDrawFrame(CL.s);return 1}catch(e){return 0}})()"), 'the recording picture draws the shared screen without errors')
px = A.evaluate("""(()=>{const c=CL.s.mix.cv,g=c.getContext('2d'),d=g.getImageData(Math.round(c.width*.3),Math.round(c.height*.5),1,1).data;return [d[0],d[1],d[2]]})()""")
t.ok(px[1] + px[2] > px[0] + 60, f'the recorded picture has the screen big in it (colour {px})')
time.sleep(10)
A.click('[data-act=clRecord]'); A.wait_for_selector('.ak-dialog button:has-text("Stop recording")', timeout=5000); A.click('.ak-dialog button:has-text("Stop recording")')
t.wait("!CL.s.rec", timeout=20, pg=A, label='recording stopped')

# ---------- Bimbo leaves while sharing: the share goes with them
B.click('[data-act=clLeave]'); B.wait_for_timeout(1200)
t.wait("!(CL.s.people||[]).some(p=>p.state&&p.state.share)&&document.querySelector('#cl-stage').hidden", timeout=15, pg=A, label='share ends when the sharer leaves')

# ---------- the record
for pg in (A, C): pg.click('[data-act=clLeave]'); pg.wait_for_timeout(800)
d = A.evaluate("GET(WU('/calls/%s')).then(d=>d.notes.map(n=>n.body))" % cid)
t.ok(any('Bimbo Staff started sharing their screen' in n for n in d) and sum('started sharing' in n for n in d) == 3, 'the record says who started sharing: ' + str(d))
t.ok(any('Bimbo Staff stopped sharing their screen' in n and 'by Bola Boss' in n for n in d), 'the record says the boss stopped Bimbo’s share')
t.ok(any('Chidi Phone stopped sharing their screen' in n for n in d), 'the record says the phone stopped')
t.ok(any('Bimbo Staff stopped sharing their screen' in n and 'when they left' in n for n in d), 'the record says Bimbo’s second share ended when they left')
recs = A.evaluate("GET(WU('/calls/%s')).then(d=>d.recordings.map(r=>[r.parts,r.size]))" % cid)
t.ok(recs and recs[0][0] >= 1 and recs[0][1] > 5000, 'the recording was saved: ' + str(recs))
t.errs = [e for e in t.errs if 'Failed to load resource' not in e]
t.done()
