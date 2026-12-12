"""Two people on a call: one puts the page in the background (locks the phone or switches app) and stays on the call, shown as away, even past the
usual 45 seconds of silence, and carries on when back without being counted out and in again. Then a slow line: the picture gets lighter, then
video pauses so voice stays clear, and everything comes back by itself."""
import os
os.environ['E2E_CHROME_ARGS'] = '--use-fake-device-for-media-stream --use-fake-ui-for-media-stream --allow-loopback-in-peer-connection --autoplay-policy=no-user-gesture-required'
from lib import *
tag = str(int(time.time()))
oe, be = f'bg_boss{tag}@example.com', f'bg_staff{tag}@example.com'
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

A.evaluate("POST(WU('/talk/rooms'),{kind:'dm',members:['%s']}).then(r=>{window.__dm=r.room.id})" % uidB); t.wait('!!window.__dm', pg=A)
dm = A.evaluate('window.__dm')
goto(A, '#/talk/' + dm); A.wait_for_selector('[data-act=clStart][data-kind=video]', timeout=8000)
A.click('[data-act=clStart][data-kind=video]')
t.wait("location.hash.startsWith('#/call/')&&!!document.querySelector('#cl-grid .cl-tile')", pg=A, label='call screen opens')
t.wait("W().calls.live.length===1", pg=B, label='staff hears about the call')
goto(B, '#/talk/' + dm); B.wait_for_selector('.cl-joinbtn', timeout=8000); B.click('.tk-head .cl-joinbtn')
t.wait("location.hash.startsWith('#/call/')&&!!document.querySelector('#cl-grid .cl-tile')", pg=B, label='staff in the call')
t.wait("(()=>{const o=Object.values(CL.s.peers);return o.length===1&&o[0].pc.connectionState==='connected'})()", timeout=25, pg=B, label='staff connected')
t.wait("(()=>{const o=Object.values(CL.s.peers);return o.length===1&&o[0].pc.connectionState==='connected'})()", timeout=25, pg=A, label='boss connected')
sid_before = B.evaluate('CL.s.sid')

# ---------- 1. the staff phone goes to the background and stays quiet for longer than the usual window
B.evaluate("window.__poll=clPoll; clPoll=async()=>{}; clearTimeout(CL.s.timer);"
           "Object.defineProperty(document,'hidden',{get:()=>true,configurable:true});Object.defineProperty(document,'visibilityState',{get:()=>'hidden',configurable:true});"
           "document.dispatchEvent(new Event('visibilitychange'));0")
t.wait(f"!!((CL.s.people.find(p=>p.uid==={uidB!r})||{{}}).state||{{}}).away", pg=A, timeout=12, label='the boss sees the staff member as away')
A.screenshot(path=SH + '350_boss_sees_away.png')
time.sleep(55)   # longer than the normal 45 seconds with no sign of life
st = b_state()
t.ok(st.get('present') is True and st.get('state', {}).get('away'), f'still on the call after 55 seconds of silence, shown as away ({st.get("present")})')
t.ok(A.evaluate("CL.s&&!CL.s.over&&CL.s.call.status==='live'"), 'the call is still running for the boss')

# ---------- 2. the staff member comes back: no new join, the away mark clears, sound still flows
B.evaluate("Object.defineProperty(document,'hidden',{get:()=>false,configurable:true});Object.defineProperty(document,'visibilityState',{get:()=>'visible',configurable:true});"
           "clPoll=window.__poll;document.dispatchEvent(new Event('visibilitychange'));0")
t.wait(f"!((CL.s.people.find(p=>p.uid==={uidB!r})||{{}}).state||{{}}).away && (CL.s.people.find(p=>p.uid==={uidB!r})||{{}}).present", pg=A, timeout=15, label='the away mark is cleared for the boss')
t.ok(B.evaluate('CL.s.sid') == sid_before and not B.evaluate('CL.s.over'), 'the staff member never had to rejoin: same session, still on the call')
t.wait("(()=>{const o=Object.values(CL.s.peers);return o.length===1&&o[0].pc.connectionState==='connected'})()", timeout=25, pg=B, label='staff connected again')
a0 = audio_in(A); time.sleep(2.5); a1 = audio_in(A)
t.ok(a1 > a0, f'sound is flowing again ({a0} -> {a1} bytes)')

# ---------- 2b. muted, and the page is completely frozen (no away mark, no heartbeat at all): the boss's connection to the staff member keeps them on the call
B.click('[data-act=clMic]'); B.wait_for_timeout(500)
t.ok(B.evaluate('CL.s.mic') is False, 'the staff member muted the microphone')
B.evaluate("window.__poll=clPoll; clPoll=async()=>{}; clearTimeout(CL.s.timer);0")
time.sleep(55)
st = b_state()
t.ok(st.get('present') is True, f'muted and silent for 55 seconds, still on the call because the boss is still connected to them ({st.get("present")})')
t.ok(A.evaluate("CL.s&&!CL.s.over&&CL.s.call.status==='live'"), 'the call is still running')
t.ok(connected(A) and connected(B), 'both devices are still connected to each other')
B.evaluate("clPoll=window.__poll;CL.s.timer=setTimeout(()=>clPoll(CL.s),50);0"); B.wait_for_timeout(1500)
B.click('[data-act=clMic]'); B.wait_for_timeout(500)
t.ok(B.evaluate('CL.s.mic') is True and B.evaluate('CL.s.sid') == sid_before, 'they unmute and never had to rejoin')
a0 = audio_in(A); time.sleep(2.5); a1 = audio_in(A)
t.ok(a1 > a0, f'sound flows again after unmuting ({a0} -> {a1} bytes)')

# ---------- 3. a slow line: lighter picture, then voice only, then back
def cam_enc():
    return A.evaluate("""(()=>{const p=Object.values(CL.s.peers)[0];const t=p.pc.getTransceivers().filter(x=>x.receiver&&x.receiver.track&&x.receiver.track.kind==='video')[0];const e=t.sender.getParameters().encodings[0]||{};return {active:e.active!==false,maxBitrate:e.maxBitrate||0,scale:e.scaleResolutionDownBy||1}})()""")
def adapt(n, m):
    for _ in range(n):
        A.evaluate("(async()=>{clMeasure=async()=>(%s);await clAdapt(CL.s);return 1})()" % m)
        A.wait_for_timeout(120)
    A.wait_for_timeout(600)
A.evaluate("CL.s.net={level:0,worse:0,better:0};CL.s.cam=true;CL.s.adaptAt=1e15;0")   # the call's own checks wait while this test feeds in readings by hand
normal = cam_enc()
t.ok(normal['active'] and normal['maxBitrate'] >= 500000, f'normal picture to start with ({normal})')
adapt(1, "{loss:.3,rtt:.2,bw:Infinity}")
t.ok(A.evaluate("CL.s.net.level") == 0, 'one bad reading does not change anything')
adapt(1, "{loss:.3,rtt:.2,bw:Infinity}")
t.ok(A.evaluate("CL.s.net.level") == 1, 'two bad readings in a row lighten the picture')
c = cam_enc()
t.ok(c['active'] and 0 < c['maxBitrate'] <= 120000 and c['scale'] >= 2, f'lighter picture: at most 120 kbps and half size ({c})')
banner = lambda: A.evaluate("[...document.querySelectorAll('.cl-ban')].map(x=>x.innerText).join(' | ')")
t.ok('Your connection is weak' in banner(), 'the call screen says so in plain words')
adapt(2, "{loss:.3,rtt:.2,bw:Infinity}")
t.ok(A.evaluate("CL.s.net.level") == 2 and not cam_enc()['active'], 'a very bad line pauses video and keeps the voice')
t.ok('only your voice is sent' in banner(), 'and says that too')
A.screenshot(path=SH + '351_voice_only_notice.png')
a0 = audio_in(B); time.sleep(2.5); a1 = audio_in(B)
t.ok(a1 > a0, 'the other person still hears the voice while video is paused')
adapt(4, "{loss:.0,rtt:.1,bw:Infinity}")
t.ok(A.evaluate("CL.s.net.level") == 2, 'a short calm spell does not bring video back yet')
adapt(1, "{loss:.0,rtt:.1,bw:Infinity}")
t.ok(A.evaluate("CL.s.net.level") == 1 and cam_enc()['active'], 'after about 20 calm seconds the lighter picture is back')
adapt(5, "{loss:.0,rtt:.1,bw:Infinity}")
n = cam_enc()
t.ok(A.evaluate("CL.s.net.level") == 0 and n['active'] and n['maxBitrate'] >= 500000, f'and then the normal picture ({n})')
t.ok('Your connection is' not in banner(), 'the notice goes away')
# the browser can say the line is slow before the call even starts
for conn, want in (("{effectiveType:'2g'}", 2), ("{effectiveType:'slow-2g'}", 2), ("{effectiveType:'3g'}", 1), ("{saveData:true,effectiveType:'4g'}", 1), ("{effectiveType:'4g'}", 0)):
    got = A.evaluate("(()=>{Object.defineProperty(navigator,'connection',{value:%s,configurable:true});const s={};clNetStart(s);return s.net.level})()" % conn)
    t.ok(got == want, f'a browser reporting {conn} starts the call at level {want} (got {got})')
t.done()
