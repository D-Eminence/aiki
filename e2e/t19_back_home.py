"""Going Back after "Continue with Google", and getting back to the home page:
- the sign-in and onboarding screens have a link to the home page, and it works for people who signed in before
- an old Google link replayed by the Back button does not show an "expired" error to someone who is already signed in
- Skip for now gets out of onboarding with an empty workspace."""
from lib import *
from urllib.parse import urlparse, parse_qs
tag = str(int(time.time()))
t = T(); pg = t.pg
seen = {}

def fake_google(page):
    def route(r):
        q = parse_qs(urlparse(r.request.url).query); seen['state'] = q['state'][0]
        r.fulfill(status=302, headers={'location': f"{BASE}/api/auth/google/callback?code=goodcode&state={q['state'][0]}"})
    page.route('https://accounts.google.com/**', route)

# ---------- 1. the sign-in screen links to the home page
t.open()
link = pg.locator('.onb-home')
t.ok(link.count() == 1 and link.get_attribute('href') == '/home', 'the sign-in screen has a link to the home page: ' + (link.inner_text() if link.count() else 'none'))
t.shot('310_login_home_link')
link.click(); pg.wait_for_load_state(); pg.wait_for_timeout(400)
t.ok(urlparse(pg.url).path == '/home' and 'Start free' in t.text(), 'it opens the welcome page: ' + pg.url)
pg.click('a.btn.p.sm'); pg.wait_for_timeout(700)
t.ok(pg.locator('#au_e').count() == 1 or pg.locator('[data-act=authGoogle]').count() == 1, 'and Start free leads back into the app')

# ---------- 2. sign up with Google, land on the template screen
jpost('/__e2e/gsign', {"sub": f"g-{tag}-b", "email": f"bola{tag}@example.com", "email_verified": True, "name": "Bola Back"})
fake_google(pg)
pg.click('text=Create an account') if pg.locator('text=Create an account').count() else None
pg.wait_for_timeout(300)
pg.click('[data-act=authGoogle]'); pg.wait_for_timeout(2500)
t.wait("typeof SRV!=='undefined'&&SRV.user&&SRV.user.id", label='signed in with Google')
t.ok('What will you use Aiki for?' in t.text(), 'a new person lands on the template screen')
home = pg.locator('.onb-card .onb-home')
t.ok(home.count() == 1 and home.get_attribute('href') == '/home' and 'home page' in home.inner_text().lower(), 'the template screen has Back to home page')
t.ok(pg.locator('[data-act=onbSkip]').count() == 1, 'and Skip for now')
t.shot('311_onboarding_home_link')

# ---------- 3. the Back button replays Google's old link: signed in, so no "expired" error
old = f"{BASE}/api/auth/google/callback?code=goodcode&state={seen['state']}"
pg.goto(old); pg.wait_for_timeout(1800)
body = t.text()
t.ok('expired' not in body.lower() and 'different browser' not in body.lower(), 'no "expired" message after replaying the old link')
t.ok(pg.url.endswith('#/today') and 'What will you use Aiki for?' in body, 'the person is simply back where they were: ' + pg.url)
t.shot('312_after_replay')
pg.go_back(); pg.wait_for_timeout(1500)
body = t.text()
t.ok('expired' not in body.lower() and 'different browser' not in body.lower(), 'and none after the real Back button either')

# ---------- 4. from onboarding, the home link works, and Open/Start free comes back to onboarding
pg.goto(BASE + '/?app=1#/today'); pg.wait_for_timeout(1200)
pg.click('.onb-card .onb-home'); pg.wait_for_load_state(); pg.wait_for_timeout(500)
t.ok(urlparse(pg.url).path == '/home' and 'Start free' in t.text(), 'Back to home page opens the welcome page even though they are signed in')
pg.click('a.btn.p.sm'); pg.wait_for_timeout(1500)
t.ok('What will you use Aiki for?' in t.text(), 'and Start free returns to where they left off (still signed in)')

# ---------- 5. someone NOT signed in who replays a Google link still gets a clear reason, with the way home
c2, pg2 = t.ctx2()
pg2.goto(old); pg2.wait_for_timeout(1500)
b2 = pg2.inner_text('body')
t.ok('expired' in b2.lower() or 'already used' in b2.lower(), 'a signed-out browser is told the link is no longer good')
t.ok(pg2.locator('.onb-home').count() == 1 and pg2.locator('[data-act=authGoogle]').count() == 1, 'with Continue with Google to try again and a link home')
c2.close()

# ---------- 6. Skip for now
pg.click('[data-act=onbSkip]'); pg.wait_for_timeout(1500)
t.wait("W().template==='blank'&&W().todos.length===0&&db.user.onboarded", label='skipped to an empty workspace')
t.ok('Today' in t.text() or pg.url.endswith('#/today'), 'Skip for now opens the workspace: ' + pg.url)
t.shot('313_after_skip')
t.done()
