"""The /admin dashboard and the speed headers. Run against a server started with ADMIN_EMAILS=e2e.admin@example.com (a fixed address the test signs in with through the stand-in Google)."""
from lib import *
from urllib.parse import urlparse, parse_qs
tag = str(int(time.time()))
t = T(); pg = t.pg


def fake_google(page):
    def route(r):
        q = parse_qs(urlparse(r.request.url).query)
        r.fulfill(status=302, headers={'location': f"{BASE}/api/auth/google/callback?code=goodcode&state={q['state'][0]}"})
    page.route('https://accounts.google.com/**', route)


# 1. not signed in: the page asks for a sign-in, and the numbers are not served
jpost('/__e2e/gsign', {"sub": "g-e2e-admin-fixed", "email": "e2e.admin@example.com", "email_verified": True, "name": "Gina Google"})
pg.goto(BASE + '/admin'); pg.wait_for_timeout(1200)
t.ok('Sign in to Aiki first' in t.text(), 'signed out: the page says to sign in first')
t.ok(pg.evaluate("fetch('/api/admin/overview').then(r=>r.status)") == 401, 'signed out: no numbers')

# 2. a signed-in person who is not on the list gets "Not found"
t.open(); t.signup('Plain Person', f'plain{tag}@example.com'); t.onboard('shop')
pg.goto(BASE + '/admin'); pg.wait_for_timeout(1200)
t.ok('Not found' in t.text() and 'Aiki admin' in t.text(), 'not an admin: Not found: ' + t.text()[:80].replace('\n', ' '))
t.ok(pg.evaluate("fetch('/api/admin/overview').then(r=>r.status)") == 404, 'not an admin: the API says 404')
pg.evaluate("fetch('/api/auth/logout',{method:'POST',headers:{'X-Requested-With':'aiki-web'}})"); pg.wait_for_timeout(400)

# 3. the admin signs in with Google (a confirmed address) and sees the dashboard
fake_google(pg)
t.open(); pg.click('[data-act=authGoogle]'); pg.wait_for_timeout(2500)
pg.goto(BASE + '/admin'); pg.wait_for_timeout(2000)
t.ok('newest first' in t.text() and f'plain{tag}@example.com' in t.text(), 'admin sees the people who signed up')
pg.fill('#q', f'plain{tag}'); pg.wait_for_timeout(900)
t.ok('1 found' in t.text(), 'search by email finds one person')
pg.click('text=Manage'); pg.locator('label.sw', has_text='To-dos').locator('input').click(); pg.wait_for_timeout(900)
t.ok('1 switched off' in t.text(), 'a part can be switched off for that person')
pg.click('#t-numbers'); pg.wait_for_timeout(1500)
txt = t.text(); low = txt.lower()  # the headings are drawn in capitals
t.ok('people' in low and 'workspaces' in low and 'speed (this server instance only)' in low and 'database round trip' in low, 'admin sees the dashboard: ' + txt[:120].replace('\n', ' '))
t.ok('google connections' in low and 'server and settings' in low and 'database up to date' in low, 'google, server and settings cards are there')
t.shot('251_admin')
pg.click('#t-people'); pg.wait_for_timeout(900)

# 4. it fits every screen size
for name, w, h in (('phone-320', 320, 568), ('phone', 390, 844), ('tablet', 820, 1180), ('laptop', 1366, 768), ('wide', 2560, 1300)):
    pg.set_viewport_size({'width': w, 'height': h}); pg.wait_for_timeout(400)
    over = pg.evaluate("(()=>{const w=innerWidth;const bad=[...document.querySelectorAll('main *, header *')].filter(e=>{const r=e.getBoundingClientRect();return r.width>0&&(r.right>w+1||r.left<-1)&&getComputedStyle(e).position!=='fixed'}).map(e=>e.tagName+'.'+e.className).slice(0,5);return {sw:document.documentElement.scrollWidth,w,bad}})()")
    t.ok(over['sw'] <= over['w'] + 1 and not over['bad'], f"{name}: nothing wider than the screen {over}")
pg.set_viewport_size({'width': 1366, 'height': 768})

# 5. speed headers and the app page's 304
h = pg.evaluate("fetch('/api/config').then(r=>r.headers.get('server-timing'))")
t.ok(h and h.startswith('app;dur=') and 'queries' in h, 'API answers carry Server-Timing: ' + str(h))
r = pg.evaluate("""(async()=>{const a=await fetch('/?app=1');const e=a.headers.get('etag');const b=await fetch('/?app=1',{headers:{'If-None-Match':e},cache:'no-store'});return {etag:e,status:b.status,enc:a.headers.get('content-encoding')}})()""")
t.ok(r['etag'] and r['status'] == 304, f"the app page answers 304 when nothing changed: {r}")
t.done()
