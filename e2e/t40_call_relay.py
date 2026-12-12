"""Through a relay server the picture is made lighter and the voice stays clear (a free relay has a monthly allowance). The route is faked in the page."""
import os
os.environ['E2E_CHROME_ARGS'] = '--use-fake-device-for-media-stream --use-fake-ui-for-media-stream --allow-loopback-in-peer-connection'
from lib import *
tag = str(int(time.time()))
oe, be = f'rly_boss{tag}@example.com', f'rly_staff{tag}@example.com'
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
goto(A, '#/talk/' + dm); A.wait_for_timeout(1500); A.wait_for_selector('[data-act=clStart][data-kind=video]', timeout=15000)
A.click('[data-act=clStart][data-kind=video]')
t.wait("location.hash.startsWith('#/call/')&&!!document.querySelector('#cl-grid .cl-tile')", pg=A, label='boss in the audio call')
t.wait("W().calls.live.length===1", pg=B, label='staff hears about the call')
cid = A.evaluate('CL.s.id')


B.evaluate(f"clEnter({{joinId:'{cid}',callKind:'video'}})")
t.wait("!!CL.s", pg=B, label='staff in the call')
t.wait(CONN, timeout=25, pg=A, label='boss connected'); t.wait(CONN, timeout=25, pg=B, label='staff connected')
B.wait_for_timeout(2500)
def senders(pg):
    return pg.evaluate("""(()=>{const p=Object.values(CL.s.peers)[0],o={};for(const t of p.pc.getTransceivers()){let k=t.receiver&&t.receiver.track&&t.receiver.track.kind;if(!k||!t.sender)continue;if(k==='video'&&o.video)k='screen';const e=(t.sender.getParameters().encodings||[{}])[0];o[k]={max:e.maxBitrate||0,fps:e.maxFramerate||0,scale:e.scaleResolutionDownBy||1}}
      return {o,via:p.viaRelay,flag:CL.s.viaRelay}})()""")
d = senders(B)
t.ok(d['via'] is False and not d['flag'], f'a direct connection is not treated as a relay ({d})')
t.ok(d['o']['video']['max'] >= 400000 and d['o']['audio']['max'] >= 40000, f'and sends the normal picture and voice ({d["o"]})')
t.ok(B.query_selector('.cl-ban:has-text("relay")') is None, 'with no relay notice')
B.evaluate("""(()=>{const p=Object.values(CL.s.peers)[0];p.__real=p.pc.getStats.bind(p.pc);
  p.pc.getStats=async()=>{const m=new Map();m.set('T',{id:'T',type:'transport',selectedCandidatePairId:'P'});m.set('P',{id:'P',type:'candidate-pair',nominated:true,state:'succeeded',localCandidateId:'L',remoteCandidateId:'R'});
    m.set('L',{id:'L',type:'local-candidate',candidateType:'relay'});m.set('R',{id:'R',type:'remote-candidate',candidateType:'host'});return m};
  p.viaRelay=undefined;p.tuned=null;return clTunePeer(CL.s,p)})()""")
B.wait_for_timeout(800)
d = senders(B)
t.ok(d['via'] is True and d['flag'] is True, f'a relayed route is noticed ({d})')
t.ok(d['o']['video']['max'] <= 120000 and d['o']['video']['fps'] <= 12, f'the picture is lighter through a relay ({d["o"]["video"]})')
t.ok(d['o']['audio']['max'] == 32000, f'the voice stays clear, a bit lighter ({d["o"]["audio"]})')
t.ok(B.query_selector('.cl-ban:has-text("relay")') is not None, 'and the person is told why')
B.screenshot(path=SH + '400_relay_notice.png')
B.evaluate("""(()=>{const p=Object.values(CL.s.peers)[0];p.pc.getStats=p.__real;p.viaRelay=undefined;p.tuned=null;return clTunePeer(CL.s,p)})()""")
B.wait_for_timeout(800)
d = senders(B)
t.ok(d['via'] is False and d['o']['video']['max'] >= 400000, f'a direct route gets the normal picture back ({d["o"]["video"]})')
B.evaluate("clLeave(CL.s)"); A.evaluate("clLeave(CL.s)")
t.done()
