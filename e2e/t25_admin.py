"""The /admin dashboard and the speed headers. Run against a server started with ADMIN_EMAILS=e2e.admin@example.com (a fixed address the test signs in with through the stand-in Google)."""
from lib import *
import re
from urllib.parse import urlparse, parse_qs
tag = str(int(time.time()))
t = T(); pg = t.pg


def fake_google(page):
    def route(r):
        q = parse_qs(urlparse(r.request.url).query)
        r.fulfill(status=302, headers={'location': f"{BASE}/api/auth/google/callback?code=goodcode&state={q['state'][0]}"})
    page.route('https://accounts.google.com/**', route)


# 1. not signed in: the page is a sign-in (no sign-up), and the numbers are not served
jpost('/__e2e/gsign', {"sub": "g-e2e-admin-fixed", "email": "e2e.admin@example.com", "email_verified": True, "name": "Gina Google"})
pg.goto(BASE + '/admin'); pg.wait_for_timeout(1200)
low = t.text().lower()
t.ok('admin sign in' in low and 'forgot password' in low, 'signed out: the page asks for a sign-in')
t.ok('sign up' not in low and 'create an account' not in low and 'create account' not in low, 'there is no way to sign up here')
t.ok(pg.evaluate("fetch('/api/admin/overview').then(r=>r.status)") == 401, 'signed out: no numbers')

# 2. a signed-in person who is not on the list is told so, and gets nothing
t.open(); t.signup('Plain Person', f'plain{tag}@example.com'); t.onboard('shop')
pg.goto(BASE + '/admin'); pg.wait_for_timeout(1500)
t.ok('is not an admin' in t.text() and f'plain{tag}@example.com' not in pg.inner_text('#out'), 'not an admin: asked to sign in with the admin account')
t.ok(pg.evaluate("fetch('/api/admin/overview').then(r=>r.status)") == 404, 'not an admin: the API says 404')

# 3. a "choose a new password" link works even though this browser is already signed in
jpost('/api/auth/forgot', {"email": f'plain{tag}@example.com'}); pg.wait_for_timeout(500)
tok = re.search(r'#/reset/([\w-]+)', [m for m in jget('/__e2e/outbox') if m['to'] == f'plain{tag}@example.com' and 'reset' in m['text']][-1]['text']).group(1)
pg.goto(BASE + f'/#/reset/{tok}'); pg.wait_for_timeout(2500)
t.ok('Choose a new password' in t.text(), 'signed in already: the reset link still asks for the new password: ' + t.text()[:80].replace('\n', ' '))
pg.fill('#au_p', 'another good pass 91'); pg.click('text=Save password'); pg.wait_for_timeout(1500)
t.ok('Your password is changed' in t.text(), 'and saves it')
pg.fill('#au_e', f'plain{tag}@example.com'); pg.fill('#au_p', 'another good pass 91'); pg.click('form [type=submit]'); pg.wait_for_timeout(2500)
t.ok(pg.evaluate("fetch('/api/auth/me').then(r=>r.status)") == 200, 'the new password signs in')
pg.evaluate("fetch('/api/auth/logout',{method:'POST',headers:{'X-Requested-With':'aiki-web'}})"); pg.wait_for_timeout(400)

# 4. the admin: "Forgot password?" on /admin, the link comes back to /admin, then sign in there
fake_google(pg)
t.open(); pg.click('[data-act=authGoogle]'); pg.wait_for_timeout(2500)   # makes the confirmed admin account
pg.goto(BASE + '/admin'); pg.wait_for_timeout(1500)
pg.click('#out-btn'); pg.wait_for_timeout(700)
pg.click('text=Forgot password?'); pg.fill('#login input[type=email]', 'e2e.admin@example.com'); pg.click('text=Send reset link'); pg.wait_for_timeout(900)
t.ok('reset link is on its way' in t.text(), 'a reset link is sent')
link = re.search(r'/admin#reset/[\w-]+', [m for m in jget('/__e2e/outbox') if m['to'] == 'e2e.admin@example.com'][-1]['text']).group(0)
pg.goto(BASE + link); pg.wait_for_timeout(900)
t.ok('Choose a new password' in t.text(), 'the link opens the new-password form on /admin')
pg.fill('#login input[type=password]', 'boss password 4417'); pg.click('text=Save password'); pg.wait_for_timeout(1200)
t.ok('password is changed' in t.text(), 'saved')
pg.fill('#login input[type=email]', 'e2e.admin@example.com'); pg.fill('#login input[type=password]', 'wrong one'); pg.click('#login [type=submit]'); pg.wait_for_timeout(900)
t.ok('do not match' in t.text(), 'a wrong password is refused')
pg.fill('#login input[type=password]', 'boss password 4417'); pg.click('#login [type=submit]'); pg.wait_for_timeout(2500)
low = t.text().lower()
t.ok(all(x in low for x in ('active now', 'active this month', 'uptime', 'api response', 'growth and activity', 'what people do most', 'new sign-ups')), 'signed in: the overview is there: ' + low[:160].replace('\n', ' '))
t.shot('251_admin')
pg.click('text=Monthly'); pg.wait_for_timeout(400); t.ok(pg.locator('.chart').first.locator('.col').count() == 12, 'monthly shows 12 months')
pg.click('#t-system'); pg.wait_for_timeout(1500)
low = t.text().lower()
t.ok('speed (this server instance only)' in low and 'database round trip' in low and 'google connections' in low and 'database up to date' in low, 'system tab')
pg.click('#t-people'); pg.wait_for_timeout(900)
t.ok('newest first' in t.text() and f'plain{tag}@example.com' in t.text(), 'admin sees the people who signed up')
pg.fill('#q', f'plain{tag}'); pg.wait_for_timeout(900)
t.ok('1 found' in t.text(), 'search by email finds one person')
pg.click('text=Manage'); pg.locator('label.sw', has_text='Applications').locator('input').click(); pg.wait_for_timeout(900)
t.ok('1 switched off' in t.text() and pg.locator('label.sw', has_text='To-dos').locator('input').is_checked(), 'applications off leaves to-dos on')
card = pg.locator('#list .card').first
card.locator('select').select_option('own'); card.locator('input[type=number]').fill('250000'); card.locator('text=Save').click(); pg.wait_for_timeout(1000)
t.ok('of 250k tokens' in t.text(), 'a limit for one person')
card.locator('text=+500k').click(); pg.wait_for_timeout(900); t.ok('of 750k tokens' in t.text(), 'and it can be increased')
card.locator('select').select_option('unlimited'); pg.wait_for_timeout(900); t.ok('of 750k' not in t.text() and card.locator('select').input_value() == 'unlimited', 'unlimited')
card.locator('select').select_option('off'); pg.wait_for_timeout(900); t.ok('AI off' in t.text() and not pg.locator('label.sw', has_text='AI chat').locator('input').is_checked(), 'off')
card.locator('select').select_option('all'); pg.wait_for_timeout(900); t.ok('AI off' not in t.text(), 'back to the same as everybody')
pg.click('#all >> text=Set a limit'); pg.locator('#all input[type=number]').fill('1000000'); pg.click('#all >> text=Save'); pg.wait_for_timeout(1000)
t.ok('1,000,000 tokens a month each' in t.text() and 'of 1M tokens' in t.text(), 'a limit for everybody')
pg.set_viewport_size({'width': 320, 'height': 640}); pg.wait_for_timeout(400)
t.ok(pg.evaluate('document.documentElement.scrollWidth') <= 321, 'the controls fit a small phone'); t.shot('252_admin_allowance')
pg.set_viewport_size({'width': 1366, 'height': 768})
pg.locator('#all button', has_text='Change').last.click(); pg.click('#all >> text=Remove the limit'); pg.wait_for_timeout(900)
pg.click('text=Delete account'); pg.wait_for_timeout(300)
t.ok('cannot be undone' in t.text(), 'deleting asks first')
pg.click('text=Yes, delete for good'); pg.wait_for_timeout(1200)
t.ok('0 found' in t.text(), 'and then the account is gone')
pg.fill('#q', ''); pg.wait_for_timeout(900)
pg.click('#t-overview'); pg.wait_for_timeout(1500)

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
