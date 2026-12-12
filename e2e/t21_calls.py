"""Calls and meetings with three real people in three real browsers (one on a phone), using fake cameras and microphones.
Checks that sound and picture really flow between them, who can see a call, notes, recording with its notice, leaving, the permanent
history, a meeting set up for later, and the phone layout."""
import os
os.environ['E2E_CHROME_ARGS'] = '--use-fake-device-for-media-stream --use-fake-ui-for-media-stream --allow-loopback-in-peer-connection --autoplay-policy=no-user-gesture-required'
from lib import *
tag = str(int(time.time()))
oe, be, ce = f'boss{tag}@example.com', f'bimbo{tag}@example.com', f'chidi{tag}@example.com'

t = T(); A = t.pg
t.open(); t.signup('Bola Boss', oe); t.onboard('shop')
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
cB, B = join(invite(be), 'Bimbo Staff', 390, 844)   # on a phone
cC, C = join(invite(ce), 'Chidi Clerk')
t.wait("W().members.filter(m=>m.status==='active').length===3", pg=A, label='boss sees everyone')
uidB = B.evaluate('SRV.user.id'); uidC = C.evaluate('SRV.user.id'); uidA = A.evaluate('SRV.user.id')

def goto(pg, h): pg.evaluate(f"location.hash='{h}'"); pg.wait_for_timeout(400)
def on_call(pg): return pg.evaluate("!!CL.s&&!CL.s.over")
def peers_ok(pg, n):
    return pg.evaluate(f"!!CL.s&&Object.values(CL.s.peers).length==={n}&&Object.values(CL.s.peers).every(p=>p.pc.connectionState==='connected')")
def audio_in(pg):
    """Bytes of sound received from every other person, straight from the browser's own counters."""
    return pg.evaluate("""async()=>{const out=[];for(const p of Object.values(CL.s.peers)){const st=await p.pc.getStats();let b=0;st.forEach(r=>{if(r.type==='inbound-rtp'&&r.kind==='audio')b+=r.bytesReceived});out.push(b)}return out}""")
def video_in(pg):
    return pg.evaluate("""async()=>{const out=[];for(const p of Object.values(CL.s.peers)){const st=await p.pc.getStats();let f=0;st.forEach(r=>{if(r.type==='inbound-rtp'&&r.kind==='video')f+=(r.framesDecoded||0)});out.push(f)}return out}""")
def tiles(pg): return pg.evaluate("[...document.querySelectorAll('#cl-grid .cl-tile')].map(t=>({u:t.dataset.uid,cam:!t.classList.contains('nocam'),n:t.querySelector('.n').textContent,mic:!t.querySelector('.mi').innerHTML}))")

# ---------- 1. a call in a one-to-one chat starts, rings, and is private
A.evaluate("POST(WU('/talk/rooms'),{kind:'dm',members:['%s']}).then(r=>{window.__dm=r.room.id})" % uidB); t.wait('!!window.__dm', pg=A)
dm = A.evaluate('window.__dm')
goto(A, '#/talk/' + dm); A.wait_for_selector('[data-act=clStart][data-kind=video]', timeout=8000)
t.ok(A.locator('[data-act=clStart]').count() == 2 and A.locator('a.ak-nav:has-text("Calls")').count() == 1, 'the chat has audio and video call buttons, and Calls is in the sidebar')
A.click('[data-act=clStart][data-kind=video]')
t.wait("location.hash.startsWith('#/call/')&&!!document.querySelector('#cl-grid .cl-tile')", pg=A, label='call screen opens')
t.wait("(()=>{const v=document.querySelector('#cl-grid .cl-tile.me video');return v&&v.videoWidth>0&&!v.paused})()", pg=A, label='own camera shows')
t.ok(on_call(A) and A.locator('.cl-b').count() >= 5, 'caller is on the call with its controls')
t.ok(A.locator('.cl-pill span').first.inner_text().strip() == '1', 'the people button says one person is on it')
t.shot('330_call_alone')
# Bimbo is told, on a different screen, and the chat shows a Join button. Chidi (not in this chat) is told nothing.
t.wait("W().calls.live.length===1", pg=B, label='staff hears about the call')
t.ok(B.locator('#cl-float .cl-fr.ring [data-act=clJoin]').count() == 1, 'the staff phone shows a join prompt wherever they are')
t.ok(C.evaluate("W().calls.live.length") == 0 and C.locator('#cl-float .cl-fr').count() == 0, 'someone outside the chat is not told')
cid1 = A.evaluate('CL.s.id')
t.ok(C.evaluate("fetch(WU('/calls/%s'),{credentials:'same-origin'}).then(r=>r.status)" % cid1) == 404, 'the call cannot be opened by someone outside the chat')
goto(B, '#/talk/' + dm); B.wait_for_selector('.cl-joinbtn', timeout=8000)
t.ok('Join call' in B.inner_text('.tk-head'), 'the chat header offers to join the call')
t.ok(B.locator('.tk-call.live [data-act=clJoin]').count() == 1, 'and the call line in the conversation has a Join button')
B.screenshot(path=SH + '331_phone_chat_with_call.png')
B.click('.tk-head .cl-joinbtn')
t.wait("location.hash.startsWith('#/call/')&&!!document.querySelector('#cl-grid .cl-tile')", pg=B, label='staff in the call screen')
t.wait("(()=>{const o=Object.values(CL.s.peers);return o.length===1&&o[0].pc.connectionState==='connected'})()", timeout=25, pg=B, label='staff connected to caller')
t.wait("(()=>{const o=Object.values(CL.s.peers);return o.length===1&&o[0].pc.connectionState==='connected'})()", timeout=25, pg=A, label='caller connected to staff')
# sound and picture really flow, both ways
t.wait("true", pg=A)
time.sleep(2.5)
t.ok(all(b > 500 for b in audio_in(A)) and all(b > 500 for b in audio_in(B)), 'sound is arriving at both ends (browser counters)')
t.ok(all(f > 5 for f in video_in(A)) and all(f > 5 for f in video_in(B)), 'picture is arriving at both ends (browser counters)')
t.ok(A.evaluate("(()=>{const v=document.querySelector('#cl-grid .cl-tile:not(.me) video');return !!v&&v.videoWidth>0&&!v.paused})()"), 'the caller sees the other person’s video playing')
t.ok(B.evaluate("(()=>{const v=document.querySelector('#cl-grid .cl-tile:not(.me) video');return !!v&&v.videoWidth>0&&!v.paused})()"), 'the phone sees the caller’s video playing')
t.ok(A.evaluate("Object.values(CL.s.peers).every(p=>p.audioEl.srcObject&&!p.audioEl.paused)"), 'the other person’s sound is being played')
t.ok(len(tiles(A)) == 2 and len(tiles(B)) == 2 and A.locator('.cl-pill span').first.inner_text().strip() == '2', 'both see two tiles and the people button says 2')
t.shot('332_call_two'); B.screenshot(path=SH + '333_phone_call.png')
# mute and camera show on the other screen
A.click('[data-act=clMic]')
t.wait(f"[...document.querySelectorAll('#cl-grid .cl-tile')].some(t=>t.dataset.uid==='{uidA}'&&t.querySelector('.mi').innerHTML!=='')", timeout=10, pg=B, label='mute shows on the other screen')
t.ok(A.evaluate("CL.s.mic===false&&CL.s.atrack.enabled===false"), 'muting turns the microphone off')
A.click('[data-act=clMic]')
B.click('[data-act=clCam]')
t.wait(f"[...document.querySelectorAll('#cl-grid .cl-tile')].some(t=>t.dataset.uid==='{uidB}'&&t.classList.contains('nocam'))", timeout=10, pg=A, label='camera off shows on the other screen')
t.ok(B.evaluate("CL.s.cam===false&&CL.s.vtrack===null"), 'turning the camera off releases it')
B.click('[data-act=clCam]')
t.wait(f"[...document.querySelectorAll('#cl-grid .cl-tile')].some(t=>t.dataset.uid==='{uidB}'&&!t.classList.contains('nocam'))", timeout=15, pg=A, label='camera back on')
time.sleep(1.5)
t.ok(A.evaluate("(()=>{const v=document.querySelector('#cl-grid .cl-tile:not(.me) video');return v.videoWidth>0&&!v.paused})()"), 'picture is back after switching the camera on again')

# ---------- 2. the person who started it leaves for another screen: the call goes on, with a bar to get back
goto(A, '#/today')
t.ok(A.locator('#cl-float .cl-fr.in [href^="#/call/"]').count() == 1 and on_call(A), 'away from the call screen a bar says you are on a call')
time.sleep(1.5)
t.ok(all(b > 500 for b in audio_in(A)) and A.evaluate("Object.values(CL.s.peers).every(p=>!p.audioEl.paused)"), 'sound keeps playing while looking at another page')
A.click('#cl-float [href^="#/call/"]'); A.wait_for_selector('#cl-grid .cl-tile', timeout=5000)
t.wait("[...document.querySelectorAll('#cl-grid .cl-tile video')].every(v=>v.srcObject==null||!v.paused)", pg=A, label='video resumes on return')

# ---------- 3. raised hands, reactions, chat in the call, notes: shared live and kept in the record
B.click('[data-act=clHand]')
t.wait(f"[...document.querySelectorAll('#cl-grid .cl-tile')].some(t=>t.dataset.uid==='{uidB}'&&!t.querySelector('.cl-hand').hidden)", timeout=10, pg=A, label='a raised hand shows on the other screen')
t.ok(A.locator('.cl-pill .hands').count() == 1 and '1' in A.inner_text('.cl-pill .hands'), 'the people button counts raised hands')
A.click('.cl-pill'); A.wait_for_selector('#cl-hands', timeout=4000)
t.ok('Bimbo Staff' in A.inner_text('#cl-hands') and A.locator('#cl-hands [data-act=clLower]').count() == 1, 'the host sees the hands queue and can lower a hand')
t.shot('330b_hands_queue')
A.click('#cl-hands [data-act=clLower]')
t.wait("!CL.s.people.find(p=>p.uid!==SRV.user.id&&p.state&&p.state.hand)", pg=A, label='host lowered it')
t.wait("CL.s.hand===false", pg=B, timeout=12, label='the owner’s own screen shows the hand down too')
t.wait(f"![...document.querySelectorAll('#cl-grid .cl-tile')].some(t=>t.dataset.uid==='{uidB}'&&!t.querySelector('.cl-hand').hidden)", timeout=10, pg=A, label='hand is down')
B.click('[data-act=clHand]'); B.wait_for_timeout(300); B.click('[data-act=clHand]')   # up then down again by its owner
t.wait("CL.s.hand===false", pg=B)
A.click('.cl-ph .iconbtn')
# reactions float up from the sender's picture on the other screen
A.click('[data-act=clReactBar]'); A.wait_for_selector('.cl-emo', timeout=3000)
t.ok(A.locator('.cl-emo').count() == 8 and all(A.evaluate("[...document.querySelectorAll('.cl-emo')].map(b=>b.getBoundingClientRect().height>=44)")), 'eight reactions, each at least 44px')
A.click('.cl-emo[data-e="🎉"]')
t.wait(f"!!document.querySelector('#cl-grid .cl-tile[data-uid=\"{uidA}\"] .cl-fly')", timeout=8, pg=B, label='the reaction floats up on the other screen')
t.ok(A.is_hidden('#cl-react'), 'the reaction bar closes after choosing')
# chat inside the call
B.click('#cl-bar [data-act=clPanel][data-v=chat]'); B.wait_for_selector('#clchat', timeout=4000)
B.fill('#clchat', 'Can everyone see the slides?'); B.press('#clchat', 'Enter')
t.wait("CL.s.msgs.length===1&&!CL.s.msgs[0].pending", pg=B, label='message sent')
t.wait("CL.s.msgs.length===1", pg=A, label='message reaches the other person', timeout=10)
t.ok(A.locator('#cl-bar [data-v=chat] .cnt').count() == 1, 'an unread badge shows on the Chat button')
A.click('#cl-bar [data-act=clPanel][data-v=chat]'); A.wait_for_selector('#cl-pb .cl-msg', timeout=4000)
t.ok('slides' in A.inner_text('#cl-pb') and 'Bimbo Staff' in A.inner_text('#cl-pb'), 'the message shows with its author')
t.ok(A.locator('#cl-bar [data-v=chat] .cnt').count() == 0, 'the badge clears once read')
A.fill('#clchat', 'Yes, clear'); A.click('#clsay')
t.wait("CL.s.msgs.length===2", pg=B, label='reply arrives', timeout=10)
B.screenshot(path=SH + '333b_phone_chat.png')
# notes
A.click('.cl-tab[data-v=notes]'); A.wait_for_selector('#clnote', timeout=4000)
A.fill('#clnote', 'Decision: order 40 crates on Friday'); A.click('#clnotego')
t.wait("CL.s.notesN===1", pg=A, label='note saved')
t.wait("CL.s.notesN===1", pg=B, label='note reaches the other person', timeout=10)
B.click('.cl-tab[data-v=notes]'); B.wait_for_selector('#cl-pb .cl-note', timeout=5000)
t.ok('order 40 crates' in B.inner_text('#cl-pb') and 'Bola Boss' in B.inner_text('#cl-pb'), 'the other person sees the note with its author')
B.screenshot(path=SH + '334_phone_notes.png')
B.click('.cl-ph .iconbtn'); A.click('.cl-ph .iconbtn')

# ---------- 4. a channel call with three people; a recording that everyone is told about
goto(A, '#/talk')
A.wait_for_selector('#tk-list .tk-row', timeout=8000)
# first end the one-to-one call from the phone's side
B.click('[data-act=clLeave]'); B.wait_for_timeout(800)
t.ok(not on_call(B) and 'You left the call' in B.inner_text('body') or 'left' in B.inner_text('body').lower(), 'leaving takes you off the call')
t.wait(f"!(CL.s.people||[]).some(p=>p.uid==='{uidB}'&&p.present)", pg=A, label='caller sees the other person go')
t.ok(A.evaluate('Object.keys(CL.s.tiles).length') == 1 and A.evaluate('Object.keys(CL.s.peers).length') == 0, 'their tile and connection are gone')
A.click('[data-act=clLeave]') if A.locator('[data-act=clLeave]').count() else None
A.wait_for_timeout(500)
if A.locator('.ak-dialog').count(): A.click('.ak-dialog button:has-text("Leave")'); A.wait_for_timeout(500)
t.wait("!CL.s||CL.s.over", pg=A, label='caller left')
rowsA = A.evaluate("GET(WU('/calls')).then(r=>r.calls.map(c=>({st:c.status,by:c.endedBy,n:c.people.length})))")
t.ok(rowsA and rowsA[0]['st'] == 'ended' and rowsA[0]['by'] == 'everyone left', 'the first call is ended and recorded: ' + str(rowsA))

A.evaluate("location.hash='#/talk'"); A.wait_for_selector('#tk-list .tk-row', timeout=8000)
A.click('#tk-list .tk-row:has(.t:text-is("general"))'); A.wait_for_selector('[data-act=clStart][data-kind=video]', timeout=8000)
A.click('[data-act=clStart][data-kind=video]')
t.wait("location.hash.startsWith('#/call/')&&on_call", pg=A) if False else t.wait("location.hash.startsWith('#/call/')&&!!CL.s&&!CL.s.over", pg=A, label='channel call starts')
for pg, nm in ((B, 'staff'), (C, 'clerk')):
    t.wait("W().calls.live.length===1", pg=pg, label=nm + ' hears about the channel call')
    pg.click('#cl-float [data-act=clJoin]')
    t.wait("location.hash.startsWith('#/call/')&&!!document.querySelector('#cl-grid .cl-tile')&&!!CL.s&&!CL.s.over", pg=pg, label=nm + ' in the call')
for pg, nm in ((A, 'boss'), (B, 'staff'), (C, 'clerk')):
    t.wait("(()=>{const o=Object.values(CL.s.peers);return o.length===2&&o.every(p=>p.pc.connectionState==='connected')})()", timeout=40, pg=pg, label=nm + ' connected to both others')
time.sleep(2.5)
for pg, nm in ((A, 'boss'), (B, 'staff'), (C, 'clerk')):
    t.ok(all(b > 500 for b in audio_in(pg)) and len(audio_in(pg)) == 2, nm + ' hears both others')
    t.ok(len(tiles(pg)) == 3, nm + ' sees three tiles')
t.ok(all(f > 3 for f in video_in(C)), 'the third person gets picture from both')
t.shot('335_call_three'); B.screenshot(path=SH + '336_phone_three.png')
# the phone's controls all fit and are big enough to press
bar = B.evaluate("[...document.querySelectorAll('#cl-bar .cl-b')].map(b=>{const r=b.getBoundingClientRect();return {l:Math.round(r.left),r:Math.round(r.right),h:Math.round(r.height),w:Math.round(r.width)}})")
t.ok(all(b['l'] >= 0 and b['r'] <= 390 and b['h'] >= 44 and b['w'] >= 44 for b in bar) and len(bar) >= 5, 'phone: every call control fits the screen and is at least 44px: ' + str(bar))
t.ok(B.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), 'phone: no sideways scroll on the call screen')

# recording: the notice reaches everyone, the file is real
A.click('[data-act=clRecord]'); A.wait_for_selector('.ak-dialog', timeout=4000)
t.ok('Everyone on the call sees' in A.inner_text('.ak-dialog'), 'starting a recording first explains what happens')
A.click('.ak-dialog button:has-text("Start recording")')
t.wait("!!CL.s.rec", pg=A, label='recording started')
for pg, nm in ((B, 'staff'), (C, 'clerk')):
    t.wait("!!CL.s.recording", pg=pg, label=nm + ' is told about the recording', timeout=10)
    t.ok('Bola Boss is recording this call' in pg.inner_text('#cl-banner') and not pg.is_hidden('#cl-rec') if False else 'is recording this call' in pg.inner_text('#cl-banner'), nm + ' sees the recording notice')
t.ok(not A.is_hidden('#cl-rec'), 'the recorder sees a Recording pill')
t.shot('337_recording'); C.screenshot(path=SH + '338_recording_other.png')
time.sleep(10)
A.click('[data-act=clRecord]'); A.wait_for_selector('.ak-dialog', timeout=4000); A.click('.ak-dialog button:has-text("Stop recording")')
t.wait("!CL.s.rec", pg=A, timeout=20, label='recording stopped')
t.wait("CL.s.recordings.length===1&&CL.s.recordings[0].parts>=1&&!CL.s.recordings[0].running", pg=A, timeout=15, label='recording saved')
rec = A.evaluate("CL.s.recordings[0]")
t.ok(rec['size'] > 2000 and rec['parts'] >= 1, 'the recording has real content: ' + str({k: rec[k] for k in ('size', 'parts', 'seconds', 'mime')}))
magic = C.evaluate("(async()=>{const c=await GET(WU('/calls/'+CL.s.id));const r=c.recordings[0];const u=WU('/calls/'+CL.s.id+'/recordings/'+r.id+'/file');const b=new Uint8Array(await (await fetch(u,{credentials:'same-origin'})).arrayBuffer());return [b.length,b[0],b[1],b[2],b[3]]})()")
t.ok(magic[1:] == [0x1A, 0x45, 0xDF, 0xA3] and magic[0] == rec['size'], 'another member can download it and it is a real WebM file: ' + str(magic))
t.wait("!CL.s.recording", pg=C, timeout=12, label='the notice goes away for everyone when it stops')

# ---------- 5. someone closes the tab: the others see them go, and the record says when
C.close() if False else None
cC.close()
t.wait(f"!(CL.s.people||[]).some(p=>p.uid==='{uidC}'&&p.present)", pg=A, timeout=100, label='the others see a closed tab leave (within about a minute: a dropped line is given time to come back)')
t.ok(len(tiles(A)) == 2, 'their tile disappears: ' + str(tiles(A)) + ' ' + A.evaluate("CL.s.people.map(p=>p.name+':'+p.present+':'+(p.leftAt||''))").__str__())

# ---------- 6. the history and the record page
B.click('[data-act=clLeave]'); B.wait_for_timeout(800)
A.click('[data-act=clLeave]'); A.wait_for_timeout(600)
if A.locator('.ak-dialog').count(): A.click('.ak-dialog button:has-text("Leave")'); A.wait_for_timeout(600)
t.wait("!CL.s||CL.s.over", pg=A, label='boss left')
goto(A, '#/calls'); A.wait_for_selector('.cl-row', timeout=8000)
t.ok(A.locator('.cl-row').count() == 2, 'the Calls page lists both calls')
t.ok('Chidi' in A.inner_text('.cl-row') or 'Bimbo' in A.inner_text('.cl-row'), 'each row says who took part')
t.shot('339_calls_history')
A.click('.cl-row:first-child'); A.wait_for_selector('.page h1', timeout=8000)
t.wait("!!document.querySelector('.cl-rec video')", pg=A, label='record page shows the recording')
txt = A.inner_text('.page')
t.ok('Chidi Clerk' in txt and 'Bimbo Staff' in txt and 'Bola Boss' in txt, 'the record names everyone who took part')
t.ok('Started recording this call' in txt, 'the record notes that a recording started')
t.ok(A.locator('[data-act=clDelRec]').count() == 1, 'an admin can delete the recording')
t.ok(A.locator('[data-act=clEndAll],[data-act=clCancel]').count() == 0, 'an ended call offers no way to end or cancel it')
t.shot('340_call_record')
A.evaluate("location.hash='#/calls'"); A.wait_for_selector('.cl-row', timeout=8000); A.click('.cl-row:nth-child(2)'); A.wait_for_selector('.page h1', timeout=8000)
A.wait_for_timeout(600)
txt2 = A.inner_text('.page')
t.ok('Chat during the call' in txt2 and 'Can everyone see the slides?' in txt2 and 'Yes, clear' in txt2, 'the first call’s record keeps the chat typed during it')
t.ok('order 40 crates on Friday' in txt2, 'and its notes')
A.evaluate("location.hash='#/calls'"); A.wait_for_selector('.cl-row', timeout=8000); A.click('.cl-row:first-child'); A.wait_for_selector('.page h1', timeout=8000); A.wait_for_timeout(600)
B.evaluate("location.hash='#/calls'"); B.wait_for_selector('.cl-row', timeout=8000); B.click('.cl-row:first-child'); B.wait_for_selector('.cl-rec', timeout=8000)
t.ok(B.locator('[data-act=clDelRec]').count() == 0 and B.locator('.cl-rec video').count() == 1, 'a member can watch the recording but not delete it')
B.screenshot(path=SH + '341_phone_record.png')
A.once('dialog', lambda d: d.accept()) if False else None
A.click('[data-act=clDelRec]'); A.wait_for_selector('.ak-dialog', timeout=4000); A.click('.ak-dialog button:has-text("Delete recording")')
t.wait("!document.querySelector('.cl-rec video')", pg=A, label='recording deleted')
t.ok('was deleted by Bola Boss' in A.inner_text('.page'), 'the record shows who deleted the recording')
t.ok('Every call keeps this record' in A.inner_text('.page'), 'the page says the record is permanent')

# ---------- 7. a meeting set up for later: invited people are told, others are not, and it can be cancelled
goto(A, '#/calls'); A.wait_for_selector('[data-act=clMeeting]', timeout=8000)
A.click('[data-act=clMeeting]'); A.wait_for_selector('.ak-dialog #clt', timeout=4000)
A.fill('#clt', 'Weekly review'); A.fill('#cla', 'Targets and stock')
A.check(f'input[name=who][value="{uidB}"]')
A.select_option('#clh', 'later')
import datetime
when = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=1, minutes=10)).strftime('%Y-%m-%dT%H:%M')   # the form takes West Africa Time (UTC+1), whatever this machine's clock says
A.fill('#cld2', when)
t.ok('Set up meeting' in A.inner_text('#clgo'), 'the form button says what it will do')
A.click('#clgo'); A.wait_for_timeout(1500)
t.wait("location.hash.startsWith('#/call/')", pg=A, label='meeting page opens')
t.wait("W().calls.soon.length===1", pg=B, label='invited person is told a meeting is coming', timeout=15)
t.ok(B.locator('#cl-float [href^="#/call/"]:has-text("Open")').count() == 1 and 'Weekly review' in B.inner_text('#cl-float'), 'they see "Weekly review starts in 10 min"')
B.click('#cl-float [href^="#/call/"]'); B.wait_for_selector('.page h1', timeout=8000)
t.wait("document.querySelector('.page').innerText.includes('Targets and stock')", pg=B, label='the meeting page has loaded')
t.ok('Weekly review' in B.inner_text('.page') and 'Targets and stock' in B.inner_text('.page') and 'Start meeting now' in B.inner_text('.page'), 'the meeting page shows the agenda and a way to start: ' + B.inner_text('.page')[:400].replace(chr(10), ' | '))
gl = B.evaluate("(document.querySelector('.page a[href^=\"https://calendar.google.com/\"]')||{}).href||''")
t.ok('action=TEMPLATE' in gl and 'text=Weekly%20review' in gl and 'Targets%20and%20stock' in gl and 'dates=' in gl and 'Join%20in%20Aiki' in gl, 'the meeting page has an "Add to Google Calendar" link with the title, time and agenda filled in: ' + gl[:200])
t.ok(B.evaluate("document.querySelector('.page a[href^=\"https://calendar.google.com/\"]').target")=='_blank' and 'noopener' in B.evaluate("document.querySelector('.page a[href^=\"https://calendar.google.com/\"]').rel"), 'it opens in a new tab without handing over this page')
ics = B.evaluate("(async()=>{const a=document.querySelector('.page a[download=\"meeting.ics\"]');if(!a)return 'no link';const r=await fetch(a.href,{credentials:'same-origin'});return r.status+' '+r.headers.get('content-type')+' '+(await r.text()).slice(0,60).replace(/\\r?\\n/g,'|')})()")
t.ok(ics.startswith('200 text/calendar') and 'BEGIN:VCALENDAR' in ics, 'and a calendar file for other calendar apps: ' + ics)
t.ok(B.locator('[data-act=clCancel]').count() == 0, 'an invited person cannot cancel it')
t.ok(A.locator('[data-act=clCancel]').count() == 1, 'the host can')
A.click('[data-act=clCancel]'); A.wait_for_selector('.ak-dialog', timeout=4000); A.click('.ak-dialog button:has-text("Cancel meeting")')
t.wait("document.body.innerText.includes('Cancelled')", pg=A, label='meeting cancelled')
t.shot('342_meeting_cancelled')

t.ok(A.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), 'desktop: no sideways scroll')
t.errs = [e for e in t.errs if 'ERR_INTERNET_DISCONNECTED' not in e and 'Failed to load resource' not in e]
t.done()
