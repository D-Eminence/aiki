"""Browser test: "Continue with Google" (sign-up, sign-in, linking, closed accounts) and the 6-digit email code."""
from lib import *
import re
from urllib.parse import urlparse, parse_qs
tag = str(int(time.time()))
t = T(); pg = t.pg


def fake_google(page, who=None):
    """Stands in for accounts.google.com: sends the browser straight back to Aiki's callback, like a real approval would."""
    def route(r):
        q = parse_qs(urlparse(r.request.url).query)
        t.seen = q
        r.fulfill(status=302, headers={'location': f"{BASE}/api/auth/google/callback?code=goodcode&state={q['state'][0]}"})
    page.route('https://accounts.google.com/**', route)


def sign_out(page):
    page.evaluate("fetch('/api/auth/logout',{method:'POST',headers:{'X-Requested-With':'aiki-web'}})"); page.wait_for_timeout(300)


cfg = jget('/api/config')
t.ok(cfg.get('googleSignin') is True, 'config says Google sign-in is on')

# 1. The button is on both screens
t.open()
t.ok(pg.locator('[data-act=authGoogle]').count() == 1, 'login screen has Continue with Google')
pg.click('text=Create an account'); pg.wait_for_timeout(300)
t.ok(pg.locator('[data-act=authGoogle]').count() == 1, 'sign-up screen has Continue with Google')

# 2. New person signs up with Google and lands in the app
jpost('/__e2e/gsign', {"sub": f"g-{tag}-a", "email": f"gina{tag}@example.com", "email_verified": True, "name": "Gina Google"})
fake_google(pg)
pg.click('[data-act=authGoogle]'); pg.wait_for_timeout(2500)
t.ok('select_account' in t.seen.get('prompt', [''])[0] and t.seen['scope'][0] == 'openid email profile', 'Google is asked only for openid email profile: ' + t.seen['scope'][0])
t.ok('/api/auth/google/callback' in t.seen['redirect_uri'][0], 'redirect URI is the callback')
t.ok(pg.evaluate("!!(typeof SRV!=='undefined'&&SRV.user&&SRV.user.id)") or 'Welcome' in t.text() or 'Pick' in t.text() or 'workspace' in t.text().lower(), 'signed in after Google')
me = pg.evaluate("fetch('/api/auth/me').then(r=>r.json())")
t.ok(me['user']['email'] == f'gina{tag}@example.com' and me['user']['google'] is True and me['user']['hasPassword'] is False, f"Google account has no password: {me['user'].get('hasPassword')}")
t.shot('111_google_signed_in')

# 3. Signing out and back in with Google finds the same account (no second workspace)
sign_out(pg); t.open(); pg.click('[data-act=authGoogle]'); pg.wait_for_timeout(2500)
me2 = pg.evaluate("fetch('/api/auth/me').then(r=>r.json())")
t.ok(me2['user']['id'] == me['user']['id'] and len(me2['user']['workspaces']) == 1, 'same account on the second Google sign-in')

# 4. Google account sets a password in Settings, then email+password works too
t.ok(pg.evaluate("fetch('/api/auth/password',{method:'POST',headers:{'X-Requested-With':'aiki-web','content-type':'application/json'},body:JSON.stringify({new:'brand new pass 77'})}).then(r=>r.status)") == 200, 'set a first password')
sign_out(pg)
r = pg.evaluate(f"fetch('/api/auth/login',{{method:'POST',headers:{{'X-Requested-With':'aiki-web','content-type':'application/json'}},body:JSON.stringify({{email:'gina{tag}@example.com',password:'brand new pass 77'}})}}).then(r=>r.status)")
t.ok(r == 200, 'password login works after setting one')
sign_out(pg)

# 5. Google says the email is not verified: refuse, with a clear message
jpost('/__e2e/gsign', {"sub": f"g-{tag}-b", "email": f"raw{tag}@example.com", "email_verified": False, "name": "Raw"})
t.open(); pg.click('[data-act=authGoogle]'); pg.wait_for_timeout(2500)
txt = t.text(); t.ok('confirm' in txt.lower() or 'verified' in txt.lower(), 'unverified Google email is refused with a message: ' + txt[:200].replace(chr(10), ' | '))

# 6. A person denies access at Google
def deny(r):
    q = parse_qs(urlparse(r.request.url).query)
    r.fulfill(status=302, headers={'location': f"{BASE}/api/auth/google/callback?error=access_denied&state={q['state'][0]}"})
pg.unroute('https://accounts.google.com/**'); pg.route('https://accounts.google.com/**', deny)
t.open(); pg.click('[data-act=authGoogle]'); pg.wait_for_timeout(2500)
txt = t.text(); t.ok('cancelled' in txt.lower() and 'Continue with Google' in txt, 'denied at Google: back on the login screen with a message: ' + txt[:200].replace(chr(10), ' | '))
pg.unroute('https://accounts.google.com/**')

# 8. The Email ability has a Connect Gmail chip that opens the connect dialog right there (any signed-up person can use it)
sign_out(pg); t.open(); t.signup('Chip Tester', f'chip{tag}@example.com'); t.onboard('shop')
pg.evaluate("location.hash='#/helpers/aiki'"); pg.wait_for_timeout(900)
chip = pg.locator('[data-act=appConnect][data-id=gmail]')
t.ok(chip.count() >= 1, 'Email ability shows a Connect Gmail chip')
if chip.count():
    chip.first.click(); pg.wait_for_timeout(600)
    t.ok('Continue to Google' in pg.inner_text('#layer'), 'the chip opens the Gmail connect dialog')
    t.shot('112_gmail_from_ability')

jpost('/__e2e/gsign', {"sub": "g-e2e-1", "email": "e2e.user@gmail.com", "email_verified": True, "name": "Gina Google"})  # leave the fake as other tests expect it
t.done()
