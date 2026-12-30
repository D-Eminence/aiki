"""Opening at once: a device that has used Aiki shows its copy before the server answers, documents opened or recent are kept
and open with no connection, and all of it goes on sign-out."""
from lib import *
tag = str(int(time.time()))
t = T(); pg = t.pg; ctx = t.ctx
t.open(); t.signup('Ada Quick', f'ada{tag}@example.com'); t.onboard('shop')
t.wait("navigator.serviceWorker.getRegistration().then(r=>!!(r&&r.active))", timeout=20, label='service worker active')

fid = pg.evaluate("""async()=>{const b=new Blob(['name,qty\\nrice,4\\n'],{type:'text/csv'});await uploadMany([new File([b],'stock-kept.csv',{type:'text/csv'})]);return W().files.find(f=>f.name==='stock-kept.csv').id}""")
t.wait("kv.get('offline:copy').then(d=>!!d&&d.includes('stock-kept.csv'))", timeout=20, label='workspace copy kept')
t.wait("KEEP.meta(KEEP.key(W().files.find(f=>f.name==='stock-kept.csv').id)).then(m=>!!m)", timeout=30, label='recent file fetched ahead')
t.ok(True, 'a recent document is fetched before anyone opens it')

# ---------- the copy shows while the server is still thinking ----------
held = []
def hold(route):
    held.append(route)
ctx.route('**/api/auth/me', hold); ctx.route('**/api/w/*/snapshot', hold); ctx.route('**/api/config', hold)
t0 = time.time(); pg.reload()
t.wait("typeof SRV!=='undefined'&&SRV.ready&&W().files.some(f=>f.name==='stock-kept.csv')", timeout=10, label='copy drawn with the server silent')
took = time.time() - t0
t.ok(took < 5, f'the workspace is on screen before the server has answered anything ({took:.1f}s)')
t.ok(pg.evaluate('SRV.checking') is True, 'it knows the server has not confirmed yet')
t.ok('Offline. Changes are kept here' not in t.text(), 'it does not claim to be offline')
pg.evaluate("location.hash='#/todos'"); pg.wait_for_timeout(400)
pg.locator('[data-act=newTodo]').first.click(); pg.fill('#nt1', 'Added while checking'); pg.click('text=Add to-do'); pg.wait_for_timeout(600)
t.ok(pg.evaluate("Sync.pendingCount()") >= 1, 'a change made meanwhile waits, it is not sent unconfirmed')
ctx.unroute('**/api/auth/me'); ctx.unroute('**/api/w/*/snapshot'); ctx.unroute('**/api/config')
for r in held:
    try: r.continue_()
    except Exception: pass
t.wait("!SRV.checking&&Sync.pendingCount()===0", timeout=20, label='confirmed and sent')
t.ok(True, 'once the server confirms, the change is sent')
pg.reload(); t.wait("SRV.ready&&!SRV.checking&&W().todos.some(x=>x.title==='Added while checking')", timeout=20)
t.ok(True, 'and it is there after the next start')

# ---------- kept documents open with no connection ----------
ctx.set_offline(True)
pg.reload(); t.wait("typeof SRV!=='undefined'&&SRV.ready", timeout=20)
pg.evaluate("id=>location.hash='#/files/open/'+id", fid); pg.wait_for_timeout(900)
t.ok('rice' in pg.inner_text('#main'), 'a kept document opens with no connection')
t.ok('Offline. Changes are kept here' in t.text(), 'and the offline notice is shown')
t.shot('96_offline_document')
ctx.set_offline(False); pg.evaluate("dispatchEvent(new Event('online'))")
t.wait("!SRV.checking&&SRV.online&&!SRV.fromCopy", timeout=25, label='back online')
t.ok(True, 'it catches up when the connection returns')

# ---------- the Applications page as it was ----------
pg.evaluate("location.hash='#/applications'"); t.wait("!!AP.data", timeout=15)
t.wait("KEEP.data('applications').then(d=>!!d)", timeout=10, label='applications kept')
ctx.set_offline(True); pg.reload(); t.wait("typeof SRV!=='undefined'&&SRV.ready", timeout=20)
pg.evaluate("location.hash='#/applications'"); t.wait("!!AP.data", timeout=10, label='applications from the device')
t.ok('Loading' not in pg.inner_text('#main'), 'Applications shows the last list offline')
ctx.set_offline(False); pg.evaluate("dispatchEvent(new Event('online'))"); t.wait("!SRV.checking&&SRV.online", timeout=25)

# ---------- catching up from an older copy keeps a chat's messages ----------
pg.evaluate("location.hash='#/todos'"); pg.wait_for_timeout(2500)
old = pg.evaluate("kv.get('offline:copy')")
pg.evaluate("location.hash='#/chat'"); pg.wait_for_timeout(500)
pg.fill('#cmp', 'Please add a to-do to call the supplier'); pg.press('#cmp', 'Enter')
t.wait("(()=>{const m=document.querySelectorAll('.ak-msg--helper');return m.length>0&&/All done/.test(m[m.length-1].innerText)})()", timeout=30, label='helper replied')
pg.wait_for_timeout(2500)
pg.evaluate("d=>{Sync.saveCopy=()=>{};clearTimeout(Sync.offT);return kv.put(OFFLINE_KEY,d)}", old)
pg.reload(); t.wait("typeof SRV!=='undefined'&&SRV.ready&&!SRV.checking", timeout=20)
t.wait("W().chats.some(c=>c.msgs.some(m=>/All done/.test(m.text||''))&&c.msgs.some(m=>m.role==='user'))", timeout=15, label='both messages caught up')
t.ok(True, 'an older copy catches up with the whole chat')

# ---------- signing out removes what was kept ----------
pg.evaluate("serverSignOut()"); t.wait("!SRV.user", timeout=15)
pg.wait_for_timeout(800)
left = pg.evaluate("""async()=>{const o=await KEEP.tx('readonly',(b,m)=>({b:b.count(),m:m.count()}));return [o.b.result,o.m.result,!!(await kv.get('offline:copy'))]}""")
t.ok(left == [0, 0, False], f'sign-out leaves nothing on the device {left}')
pg.reload(); pg.wait_for_timeout(2000)
t.ok(pg.evaluate('!SRV.ready') and 'stock-kept.csv' not in t.text(), 'the next start shows the sign-in page, not the old copy')

# ---------- a session that ended elsewhere ----------
t.open(); pg.wait_for_timeout(500)
t.open('/?app=1'); pg.wait_for_timeout(500)
pg.click('text=Sign in') if pg.locator('#au_e').count() == 0 else None
pg.fill('#au_e', f'ada{tag}@example.com'); pg.fill('#au_p', 'correct horse 42'); pg.click('button[type=submit]')
t.wait("SRV.ready&&!SRV.checking", timeout=20, label='signed in again')
t.wait("kv.get('offline:copy').then(d=>!!d)", timeout=20)
pg.wait_for_timeout(5500)
ctx.clear_cookies()
pg.reload(); t.wait("typeof SRV!=='undefined'&&!SRV.user&&!SRV.ready&&!!document.querySelector('#au_e')", timeout=20, label='sign-in page after ended session')
pg.wait_for_timeout(600)
left = pg.evaluate("""async()=>{const o=await KEEP.tx('readonly',(b,m)=>({b:b.count()}));return [o.b.result,!!(await kv.get('offline:copy'))]}""")
t.ok(left == [0, False], f'a session that ended removes the copy too {left}')
ok = t.done()
raise SystemExit(0 if ok else 1)
