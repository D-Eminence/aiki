"""Browser test: a display name of your own, separate from the name on your Google account."""
from lib import *
from urllib.parse import urlparse, parse_qs
tag = str(int(time.time()))
t = T(); pg = t.pg


def fake_google(page):
    def route(r):
        q = parse_qs(urlparse(r.request.url).query)
        r.fulfill(status=302, headers={'location': f"{BASE}/api/auth/google/callback?code=goodcode&state={q['state'][0]}"})
    page.route('https://accounts.google.com/**', route)


me = lambda: pg.evaluate("fetch('/api/auth/me').then(r=>r.json())")['user']
jpost('/__e2e/gsign', {"sub": f"g-{tag}-n", "email": f"name{tag}@example.com", "email_verified": True, "name": "Ibrahim Test Person"})
fake_google(pg)
t.open(); pg.click('[data-act=authGoogle]'); pg.wait_for_selector('#ob_n', timeout=15000)
t.ok(pg.input_value('#ob_n') == 'Ibrahim Test Person', 'a new Google sign-up is asked what to be called, starting from the Google name')
t.ok('display name' in t.text() and 'different from your Google name' in t.text(), 'the screen says the name can differ from Google')
pg.fill('#ob_n', 'D Tester'); pg.click('text=Continue'); pg.wait_for_timeout(400)
t.shot('471_after_name')
t.onboard('shop'); pg.wait_for_timeout(1500)
u = me()
t.ok(u['name'] == 'D Tester', 'the display name is saved to the account: ' + u['name'])
t.ok([w['name'] for w in u['workspaces']] == ["D Tester's workspace"], 'the new workspace takes the display name: ' + str([w['name'] for w in u['workspaces']]))
t.ok('D Tester' in t.text(), 'Today greets the display name in full, not just the initial')
t.shot('472_today')

pg.evaluate("location.hash='#/settings/profile'"); pg.wait_for_selector('#pf_n')
t.ok('Display name' in t.text() and 'will not change it' in t.text(), 'Settings calls it Display name and explains it')
pg.fill('#pf_n', 'Eminence'); pg.press('#pf_n', 'Tab'); pg.wait_for_timeout(2500)
t.ok(me()['name'] == 'Eminence', 'changing it in Settings saves it')
t.shot('473_settings')

pg.evaluate("fetch('/api/auth/logout',{method:'POST',headers:{'X-Requested-With':'aiki-web'}})"); pg.wait_for_timeout(300)
t.open(); pg.click('[data-act=authGoogle]'); pg.wait_for_timeout(2500)
t.ok(me()['name'] == 'Eminence', 'signing in with Google again keeps the display name, not the Google name')
t.ok(pg.locator('#ob_n').count() == 0, 'and it is not asked again')
assert t.done()
