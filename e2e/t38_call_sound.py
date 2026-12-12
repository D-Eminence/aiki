"""The sound of a call must reach the person even when the browser only plays sound after a tap (phones, Safari). The browser here is run with the
strict rule. A person who joins with no tap at all sees the notice, and any tap anywhere clears it by itself; a person who joins with a tap hears
everyone at once, with no notice."""
import os
os.environ['E2E_CHROME_ARGS'] = '--use-fake-device-for-media-stream --use-fake-ui-for-media-stream --allow-loopback-in-peer-connection --autoplay-policy=document-user-activation-required'
from lib import *
tag = str(int(time.time()))
oe, be = f'snd_boss{tag}@example.com', f'snd_staff{tag}@example.com'
t = T(); A = t.pg
t.open(); t.signup('Sade Boss', oe); t.onboard('shop')
wid = A.evaluate('db.cur')
upgrade(t, A, 'plus')
A.evaluate("location.hash='#/settings/members'"); A.wait_for_timeout(800)
A.click('[data-act=invite]'); A.wait_for_timeout(300)
A.fill('#iv2', be); A.click('button:has-text("Send invitation")'); A.wait_for_timeout(1200)
link = A.input_value('#lk1'); A.click('button:has-text("Done")'); A.wait_for_timeout(300)
cB, B = t.ctx2(390, 844)
B.goto(link); B.wait_for_timeout(1200)
B.fill('#au_n', 'Seyi Staff'); B.fill('#au_p', 'another good pass 77'); B.click('button[type=submit]'); B.wait_for_timeout(2500)
t.ok(B.evaluate('SRV.ready') and B.evaluate('db.cur') == wid, 'staff joined the workspace')
t.wait("W().members.filter(m=>m.status==='active').length===2", pg=A, label='boss sees staff')
uidB = B.evaluate('SRV.user.id')
def goto(pg, h): pg.evaluate(f"location.hash='{h}'"); pg.wait_for_timeout(400)
CONN = "(()=>{const o=Object.values(CL.s.peers);return o.length===1&&o[0].pc.connectionState==='connected'})()"
def audio_in(pg):
    return pg.evaluate("""async()=>{let b=0;for(const p of Object.values(CL.s.peers)){const st=await p.pc.getStats();st.forEach(r=>{if(r.type==='inbound-rtp'&&r.kind==='audio')b+=r.bytesReceived})}return b}""")
def playing(pg):
    return pg.evaluate("Object.values(CL.s.peers).map(p=>({paused:p.audioEl.paused,tracks:p.stream.getAudioTracks().length,live:p.audioEl.srcObject===p.stream}))")

A.evaluate("POST(WU('/talk/rooms'),{kind:'dm',members:['%s']}).then(r=>{window.__dm=r.room.id})" % uidB); t.wait('!!window.__dm', pg=A)
dm = A.evaluate('window.__dm')
goto(A, '#/talk/' + dm); A.wait_for_timeout(1500); A.wait_for_selector('[data-act=clStart][data-kind=audio]', timeout=15000)
A.click('[data-act=clStart][data-kind=audio]')
t.wait("location.hash.startsWith('#/call/')&&!!document.querySelector('#cl-grid .cl-tile')", pg=A, label='boss in the audio call')
t.wait("W().calls.live.length===1", pg=B, label='staff hears about the call')
cid = A.evaluate('CL.s.id')

# ---------- 1. joining with NO tap at all: the browser holds the sound back, the notice shows
STRICT = """(()=>{const real=HTMLMediaElement.prototype.play;window.__tap=false;
  for(const ev of ['pointerdown','touchend','click','keydown'])addEventListener(ev,()=>{window.__tap=true;setTimeout(()=>{window.__tap=false},0)},true);
  HTMLMediaElement.prototype.play=function(){
    if(this.tagName==='AUDIO'&&!this.__ok&&!window.__tap){const e=new Error('play() needs a tap first');e.name='NotAllowedError';return Promise.reject(e)}
    if(this.tagName==='AUDIO')this.__ok=true;return real.call(this)}})()"""
url = B.url; B.close(); B = cB.new_page(); B.set_viewport_size({'width': 390, 'height': 844}); B.add_init_script(STRICT); B.goto(url)   # a new page, strict about sound
t.wait('typeof SRV!=="undefined"&&SRV.ready&&!!W()', pg=B, timeout=25, label='staff page loaded again, nothing tapped yet')
B.evaluate(f"clEnter({{joinId:'{cid}',callKind:'audio'}})")
t.wait("!!CL.s", pg=B, label='staff in the call without a tap')
t.wait(CONN, timeout=25, pg=A, label='boss connected'); t.wait(CONN, timeout=25, pg=B, label='staff connected')
t.wait("CL.s.needTap===true", pg=B, timeout=15, label='the browser held the sound back')
B.screenshot(path=SH + '380_sound_held.png')
t.ok(B.query_selector('.cl-ban[data-act=clTap]') is not None, 'the notice is on screen, and the whole notice is tappable')

# ---------- 2. any tap anywhere clears it, with no need to find the button
B.mouse.click(8, 8)
t.wait("CL.s.needTap===false", pg=B, timeout=10, label='one tap anywhere and the notice goes')
st = playing(B)
t.ok(st and all((not x['paused']) and x['tracks'] == 1 and x['live'] for x in st), f'every voice is playing now ({st})')
t.ok(B.query_selector('.cl-ban[data-act=clTap]') is None, 'the notice is gone')
a0 = audio_in(B); B.wait_for_timeout(1500); a1 = audio_in(B)
t.ok(a1 > a0, f'sound keeps arriving ({a0} -> {a1} bytes)')

# ---------- 3. leave, then join WITH a tap: no notice at all, and the pooled audio elements are used
B.evaluate("clLeave(CL.s)"); t.wait("!CL.s||CL.s.over", pg=B, label='staff left')
t.wait("W().calls.live.length===1", pg=B, label='the call is still going')
goto(B, '#/talk/' + dm); B.wait_for_selector('.tk-head .cl-joinbtn', timeout=10000)
B.click('.tk-head .cl-joinbtn')
t.wait("location.hash.startsWith('#/call/')&&!!document.querySelector('#cl-grid .cl-tile')", pg=B, label='staff back in the call with a tap')
t.wait(CONN, timeout=25, pg=B, label='staff connected again')
B.wait_for_timeout(2500)
t.ok(B.evaluate('CL.s.needTap') is not True, 'joining with a tap shows no notice')
st = playing(B)
t.ok(st and all((not x['paused']) and x['tracks'] == 1 for x in st), f'the voice plays at once ({st})')
t.ok(B.evaluate("CLA.pool.length>=6&&CLA.pool.filter(a=>a._busy).length===1"), 'the voice uses one of the audio elements made at the tap')
B.screenshot(path=SH + '381_sound_ok.png')

# ---------- 3b. a line that delivers the voice late or with gaps: the player holds back more of it, and relaxes again afterwards
if B.evaluate("'jitterBufferTarget' in RTCRtpReceiver.prototype"):
    FAKE = """(j,l,g)=>{const p=Object.values(CL.s.peers)[0];window.__fake={j,l,g};if(!p.__real){p.__real=p.pc.getStats.bind(p.pc);
      p.pc.getStats=async()=>{const m=new Map();const f=window.__fake;m.set('x',{type:'inbound-rtp',kind:'audio',jitter:f.j,packetsLost:f.l,packetsReceived:f.g});return m}}}"""
    def tgt(): return B.evaluate("(async()=>{await clJitter(CL.s);const p=Object.values(CL.s.peers)[0];return p.pc.getReceivers().find(r=>r.track&&r.track.kind==='audio').jitterBufferTarget})()")
    B.evaluate("(" + FAKE + ")(0.0,0,1000)"); tgt()
    B.evaluate("window.__fake={j:0.12,l:0,g:2000}"); v = tgt()
    t.ok(v == 600, f'late voice packets: the player holds 600 ms ({v})')
    B.evaluate("window.__fake={j:0.05,l:0,g:3000}"); v = tgt()
    t.ok(v == 600, f'it does not drop back the moment one reading is better ({v})')
    for i in range(4): B.evaluate(f"window.__fake={{j:0.005,l:0,g:{4000+i*1000}}}"); v = tgt()
    t.ok(not v, f'after a good stretch it goes back to normal ({v})')
    B.evaluate("window.__fake={j:0.01,l:300,g:1100}"); v = tgt()
    t.ok(v == 600, f'many lost packets in a row also raise it ({v})')
    B.evaluate("(()=>{const p=Object.values(CL.s.peers)[0];p.pc.getStats=p.__real;p.__real=null})()")

# ---------- 4. the pool is given back when the call ends
B.evaluate("clLeave(CL.s)"); t.wait("!CL.s||CL.s.over", pg=B, label='staff left again')
t.ok(B.evaluate("CLA.pool.every(a=>!a._busy)"), 'the audio elements are free again after the call')
A.evaluate("clLeave(CL.s)")
t.done()
