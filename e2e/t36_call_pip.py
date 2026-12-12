"""Picture-in-picture: the call floats over other windows and apps. It shows the other person's camera, switches to a name card when nobody has a camera on,
floats by itself when the person shares their screen, answers the browser's own mic/camera/hang-up buttons, and is gone when the call ends."""
import os
os.environ['E2E_CHROME_ARGS'] = '--use-fake-device-for-media-stream --use-fake-ui-for-media-stream --allow-loopback-in-peer-connection --autoplay-policy=no-user-gesture-required'
from lib import *
tag = str(int(time.time()))
oe, be = f'pip_boss{tag}@example.com', f'pip_staff{tag}@example.com'
t = T(); A = t.pg
t.open(); t.signup('Bola Boss', oe); t.onboard('shop')
wid = A.evaluate('db.cur')
upgrade(t, A, 'plus')
A.evaluate("location.hash='#/settings/members'"); A.wait_for_timeout(800)
A.click('[data-act=invite]'); A.wait_for_timeout(300)
A.fill('#iv2', be); A.click('button:has-text("Send invitation")'); A.wait_for_timeout(1200)
link = A.input_value('#lk1'); A.click('button:has-text("Done")'); A.wait_for_timeout(300)
cB, B = t.ctx2(390, 844)
B.goto(link); B.wait_for_timeout(1200)
B.fill('#au_n', 'Bimbo Staff'); B.fill('#au_p', 'another good pass 77'); B.click('button[type=submit]'); B.wait_for_timeout(2500)
t.ok(B.evaluate('SRV.ready') and B.evaluate('db.cur') == wid, 'staff joined the workspace')
t.wait("W().members.filter(m=>m.status==='active').length===2", pg=A, label='boss sees staff')
uidB = B.evaluate('SRV.user.id')

def goto(pg, h): pg.evaluate(f"location.hash='{h}'"); pg.wait_for_timeout(400)
def connected(pg): return pg.evaluate("(()=>{const o=Object.values(CL.s.peers);return o.length===1&&o[0].pc.connectionState==='connected'})()")
def audio_in(pg):
    return pg.evaluate("""async()=>{let b=0;for(const p of Object.values(CL.s.peers)){const st=await p.pc.getStats();st.forEach(r=>{if(r.type==='inbound-rtp'&&r.kind==='audio')b+=r.bytesReceived})}return b}""")
def b_state(): return A.evaluate(f"(CL.s.people.find(p=>p.uid==={uidB!r})||{{}})")

STUB = """(()=>{
  window.__ms={};
  const real=navigator.mediaSession&&navigator.mediaSession.setActionHandler.bind(navigator.mediaSession);
  if(navigator.mediaSession)navigator.mediaSession.setActionHandler=(a,f)=>{window.__ms[a]=f;try{real(a,f)}catch(e){}};
  Object.defineProperty(document,'pictureInPictureEnabled',{get:()=>true,configurable:true});
  Object.defineProperty(document,'pictureInPictureElement',{get:()=>window.__pipEl||null,configurable:true});
  window.__pipMode='ok';
  HTMLVideoElement.prototype.requestPictureInPicture=async function(){
    if(window.__pipMode==='deny'){const e=new Error('needs a tap');e.name='NotAllowedError';throw e}
    window.__pipEl=this;this.dispatchEvent(new Event('enterpictureinpicture'));return {}};
  document.exitPictureInPicture=async()=>{const e=window.__pipEl;window.__pipEl=null;e&&e.dispatchEvent(new Event('leavepictureinpicture'))};
  const c=document.createElement('canvas');c.width=320;c.height=180;const g=c.getContext('2d');let n=0;setInterval(()=>{g.fillStyle='hsl('+(n++*20%360)+' 60% 50%)';g.fillRect(0,0,320,180)},100);
  navigator.mediaDevices.getDisplayMedia=async()=>c.captureStream(10);
})()"""
for pg in (A, B): pg.evaluate(STUB)
t.ok(A.evaluate('document.pictureInPictureEnabled'), 'picture-in-picture is available (stubbed so the test does not depend on a real window)')

def pip(): return A.evaluate("(()=>{const P=CL.s.pip;return P?{key:P.key,floating:!!window.__pipEl&&window.__pipEl===P.v,tracks:P.v.srcObject?P.v.srcObject.getVideoTracks().length:0}:null})()")
A.evaluate("POST(WU('/talk/rooms'),{kind:'dm',members:['%s']}).then(r=>{window.__dm=r.room.id})" % uidB); t.wait('!!window.__dm', pg=A)
dm = A.evaluate('window.__dm')
goto(A, '#/talk/' + dm); A.wait_for_timeout(1500); A.wait_for_selector('[data-act=clStart][data-kind=video]', timeout=15000)
A.click('[data-act=clStart][data-kind=video]')
t.wait("location.hash.startsWith('#/call/')&&!!document.querySelector('#cl-grid .cl-tile')", pg=A, label='call screen opens')
t.wait("W().calls.live.length===1", pg=B, label='staff hears about the call')
goto(B, '#/talk/' + dm); B.wait_for_selector('.cl-joinbtn', timeout=8000); B.click('.tk-head .cl-joinbtn')
t.wait("location.hash.startsWith('#/call/')&&!!document.querySelector('#cl-grid .cl-tile')", pg=B, label='staff in the call')
CONN = "(()=>{const o=Object.values(CL.s.peers);return o.length===1&&o[0].pc.connectionState==='connected'})()"
t.wait(CONN, timeout=25, pg=A, label='boss connected'); t.wait(CONN, timeout=25, pg=B, label='staff connected')
t.wait("(()=>{const p=Object.values(CL.s.peers)[0];const c=p.pc.getTransceivers().find(x=>x.receiver.track&&x.receiver.track.kind==='video');return !!c&&!c.receiver.track.muted})()", pg=A, timeout=20, label='the staff camera reaches the boss')
t.wait("(CL.s.people.find(p=>p.uid!==tkMe())||{}).state&&CL.s.people.find(p=>p.uid!==tkMe()).state.cam===true", pg=A, label='boss sees the staff camera is on')

# ---------- 1. the Float button floats the other person's camera
t.ok(A.query_selector('[data-act=clPip]') is not None, 'the call controls have a Float button')
A.screenshot(path=SH + '360_float_button.png')
A.click('[data-act=clPip]'); A.wait_for_timeout(800)
p = pip()
t.ok(p and p['floating'] and p['key'].startswith('cam:') and p['tracks'] == 1, f'the floating window shows the other person\'s camera ({p})')
t.ok(A.get_attribute('[data-act=clPip]', 'aria-pressed') == 'true' and 'Dock' in A.inner_text('[data-act=clPip]'), 'the button now says Dock')

# ---------- 2. nobody has a camera on: a card with names instead, in the same window
B.click('[data-act=clCam]'); B.wait_for_timeout(500)
t.wait("CL.s.pip&&CL.s.pip.key==='card'", pg=A, timeout=15, label='the window switches to the name card')
p = pip()
t.ok(p and p['floating'] and p['tracks'] == 1, f'the same floating window stays open ({p})')
px = A.evaluate("(()=>{const g=CL.s.pip.cv.getContext('2d');const d=g.getImageData(0,0,480,270).data;let bright=0;for(let i=0;i<d.length;i+=4)if(d[i]>200&&d[i+1]>200&&d[i+2]>200)bright++;return bright})()")
t.ok(px > 200, f'the card is drawn with names and initials ({px} bright pixels)')
open(SH + '361_pip_card.png', 'wb').write(__import__('base64').b64decode(A.evaluate("CL.s.pip.cv.toDataURL('image/png')").split(',')[1]))
B.click('[data-act=clCam]'); B.wait_for_timeout(500)
t.wait("CL.s.pip&&CL.s.pip.key.startsWith('cam:')", pg=A, timeout=20, label='and back to the camera when they turn it on again')

# ---------- 3. docking: the button again, or closing the floating window
A.click('[data-act=clPip]'); A.wait_for_timeout(500)
t.ok(pip() is None and A.evaluate('!window.__pipEl') and A.evaluate("[...document.querySelectorAll('video')].filter(v=>v.style.left==='-9999px').length")==0, 'Dock closes the floating window and leaves nothing behind')
A.click('[data-act=clPip]'); A.wait_for_timeout(800)
t.ok(pip() is not None, 'float again')
A.evaluate("window.__pipEl.dispatchEvent(new Event('leavepictureinpicture'));0"); A.wait_for_timeout(400)
t.ok(pip() is None and A.get_attribute('[data-act=clPip]', 'aria-pressed') == 'false', 'closing the floating window with its own close button is noticed')

# ---------- 4. sharing the screen floats the call by itself
A.click('[data-act=clShare]'); A.wait_for_timeout(1500)
t.ok(A.evaluate('CL.s.sharing'), 'sharing started')
p = pip()
t.ok(p and p['floating'], f'the call floated by itself when sharing started ({p})')
A.click('[data-act=clShare]'); A.wait_for_timeout(600)
A.click('[data-act=clPip]'); A.wait_for_timeout(500)
# a browser that wants a tap first: the call tells the person what to do instead of failing quietly
A.evaluate("window.__pipMode='deny';0")
A.click('[data-act=clShare]'); A.wait_for_timeout(1500)
t.ok(pip() is None, 'a browser that refuses to float without a tap leaves the call as it is')
t.ok('tap Float' in A.evaluate("[...document.querySelectorAll('.ak-toast,[role=status],[role=alert],#toasts *')].map(x=>x.innerText).join(' ')"), 'and shows a tip about the Float button')
A.click('[data-act=clShare]'); A.wait_for_timeout(600)
A.evaluate("window.__pipMode='ok';0")

# ---------- 5. the browser's own buttons in the floating window
h = A.evaluate("Object.keys(window.__ms).sort().join(',')")
t.ok(all(k in h for k in ('enterpictureinpicture', 'hangup', 'togglecamera', 'togglemicrophone')), f'mute, camera, hang up and float are wired to the browser\'s call controls ({h})')
m0 = A.evaluate('CL.s.mic'); A.evaluate("window.__ms.togglemicrophone();0"); A.wait_for_timeout(300)
t.ok(A.evaluate('CL.s.mic') is (not m0), 'the browser\'s mute button mutes the call')
A.evaluate("window.__ms.togglemicrophone();0"); A.wait_for_timeout(300)
A.evaluate("window.__ms.enterpictureinpicture();0"); A.wait_for_timeout(800)
t.ok(pip() is not None, 'when the person switches to another app the browser floats the call itself')

# ---------- 6. the call ends: the floating window goes with it
A.evaluate("window.__ms.hangup();0"); A.wait_for_timeout(1500)
t.ok(A.evaluate('!CL.s||CL.s.over') and A.evaluate('!window.__pipEl'), 'leaving the call closes the floating window')
t.ok(A.evaluate("[...document.querySelectorAll('video')].filter(v=>v.style.left==='-9999px').length")==0, 'nothing is left behind on the page')
t.done()
