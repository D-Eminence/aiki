"""Install and offline: the manifest and icons, the service worker, opening Aiki with no connection, working offline, and
syncing when the connection returns."""
from lib import *
tag = str(int(time.time()))
t = T(); pg = t.pg; ctx = t.ctx
t.open(); t.signup('Ngozi Offline', f'ngozi{tag}@example.com'); t.onboard('shop')


def add_todo(title):
    pg.evaluate("location.hash='#/todos'"); pg.wait_for_timeout(500)
    pg.locator('[data-act=newTodo]').first.click(); pg.fill('#nt1', title); pg.click('text=Add to-do'); pg.wait_for_timeout(400)


# ---------- installable ----------
m = pg.evaluate("fetch('/manifest.webmanifest').then(r=>r.json().then(j=>({j,ct:r.headers.get('content-type')})))")
j = m['j']
t.ok('manifest+json' in m['ct'], 'manifest has the right content type')
t.ok(j['display'] == 'standalone' and j['start_url'] == '/?app=1' and j['scope'] == '/' and j['name'] == 'Aiki', 'manifest: standalone, starts in the app, covers the whole site')
sizes = {(i['sizes'], i['purpose']) for i in j['icons']}
t.ok(('192x192', 'any') in sizes and ('512x512', 'any') in sizes and ('512x512', 'maskable') in sizes, 'manifest lists 192, 512 and maskable icons')
for i in j['icons'] + [{'src': '/icons/apple-touch-icon.png'}]:
    r = pg.evaluate("src=>fetch(src).then(r=>({ok:r.ok,ct:r.headers.get('content-type')}))", i['src'])
    t.ok(r['ok'] and r['ct'] == 'image/png', 'icon loads: ' + i['src'])
t.ok(pg.evaluate("!!document.querySelector('link[rel=manifest]')&&!!document.querySelector('link[rel=apple-touch-icon]')"), 'page links the manifest and the Apple icon')
t.ok(pg.evaluate("document.querySelector('meta[name=apple-mobile-web-app-capable]')?.content")== 'yes', 'iPhone full-screen tag is present')
t.ok(pg.evaluate("document.querySelector('meta[name=viewport]').content").find('viewport-fit=cover') > -1, 'viewport covers notches')

# ---------- the service worker keeps the app ----------
t.wait("navigator.serviceWorker.getRegistration().then(r=>!!(r&&r.active))", timeout=20, label='service worker active')
t.wait("caches.keys().then(async ks=>{for(const k of ks){const c=await caches.open(k);if(await c.match('/__app'))return true}return false})", timeout=20, label='app saved by the worker')
t.ok(True, 'service worker installed and the app is saved on the device')
sw_src = pg.evaluate("fetch('/sw.js').then(r=>({cc:r.headers.get('cache-control'),allowed:r.headers.get('service-worker-allowed'),ct:r.headers.get('content-type')}))")
t.ok('max-age=0' in sw_src['cc'] and sw_src['allowed'] == '/' and 'javascript' in sw_src['ct'], 'sw.js is never cached and covers the whole site')

# ---------- a copy of the data is kept ----------
add_todo('Online task')
t.wait("Sync.pendingCount()===0", label='sync flush')
t.wait("kv.get('offline:copy').then(d=>!!d&&d.includes('Online task'))", timeout=15, label='copy of the workspace kept')
t.ok(True, 'a copy of the workspace is kept on the device')

# ---------- offline ----------
ctx.set_offline(True)
sw = ctx.service_workers[0] if ctx.service_workers else None
if sw:
    t.ok(sw.evaluate("fetch('/healthz').then(()=>'online',()=>'offline')") == 'offline', 'the worker really has no network in this test')
n_err = len(t.errs)
pg.reload()
t.wait("SRV.ready&&W().todos.some(x=>x.title==='Online task')", timeout=20, label='app opens offline with its data')
t.ok(True, 'with no connection the app opens and shows the saved workspace')
t.ok(pg.evaluate('SRV.fromCopy') is True and pg.evaluate('SRV.online') is False, 'it knows it is working from the saved copy')
t.ok('Offline. Changes are kept here' in t.text(), 'an offline notice is shown')
t.shot('95_offline_today')
add_todo('Offline task')
t.ok(pg.evaluate("W().todos.some(x=>x.title==='Offline task')"), 'a to-do can be added offline')
t.ok(pg.evaluate('Sync.pendingCount()') >= 1, 'the change waits to be sent')
pg.reload()
t.wait("SRV.ready&&W().todos.some(x=>x.title==='Offline task')", timeout=20, label='offline change survives a reload')
t.ok(True, 'the offline change is still there after reloading while offline')
# pages that were visited before still open; ones never visited say so plainly
pg.goto(BASE + '/privacy'); pg.wait_for_timeout(400)
t.ok('Privacy Policy' in t.text(), 'the privacy page opens offline')
pg.goto(BASE + '/'); pg.wait_for_timeout(1500)
t.ok(pg.evaluate("typeof SRV!=='undefined'&&SRV.ready===true"), 'the home address opens the saved app offline')
pg.goto(BASE + '/never-visited'); pg.wait_for_timeout(400)
t.ok('You are offline' in t.text(), 'an unvisited page gets a clear offline message')

# ---------- back online ----------
pg.goto(BASE + '/?app=1'); pg.wait_for_timeout(1500)
ctx.set_offline(False)
t.wait("Sync.pendingCount()===0", timeout=40, label='offline change sent')
srv = pg.evaluate("fetch('/api/w/'+db.cur+'/snapshot').then(r=>r.json()).then(j=>j.todos.map(x=>x.title))")
t.ok('Offline task' in srv and 'Online task' in srv, 'the offline change reached the server: ' + str(srv))
t.wait("SRV.fromCopy===false&&SRV.online===true", timeout=20, label='back to normal')
t.ok('Offline. Changes are kept here' not in t.text(), 'the offline notice goes away')

# ---------- signing out removes the saved copy ----------
pg.evaluate("A.signOut()"); pg.wait_for_timeout(1500)
t.ok(pg.evaluate("kv.get('offline:copy').then(d=>d===null)"), 'signing out removes the copy from the device')
real = [e for e in t.errs[n_err:] if 'net::ERR' not in e and 'Failed to load resource' not in e and 'Failed to fetch' not in e]
t.errs = [e for e in t.errs if e not in t.errs[n_err:]] + real
t.done()
