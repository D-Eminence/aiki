"""A Gmail connection made with a broader Google permission than Aiki now asks for: the Apps page says "Reconnect to use the narrower
permission", and reconnecting revokes the old token at Google before sending the person to Google's screen.
(The stand-in Google in serve.py hands out the old read permissions on purpose, so a fresh connection counts as an old one.)"""
from lib import *
from urllib.parse import urlparse, parse_qs
tag = str(int(time.time()))
t = T(); pg = t.pg
t.open(); t.signup('Dee Narrow', f'dee{tag}@example.com'); t.onboard('shop')
seen = {}


def google(route):
    q = parse_qs(urlparse(route.request.url).query); seen['scope'] = q['scope'][0]
    route.fulfill(status=302, headers={'location': f"{BASE}/api/apps/google/callback?code=goodcode&state={q['state'][0]}"})


pg.route('https://accounts.google.com/**', google)
pg.evaluate("location.hash='#/apps'"); pg.wait_for_timeout(700)
pg.evaluate("document.querySelector('[data-act=appConnect][data-id=gmail]')?.click()"); pg.wait_for_timeout(500)
pg.click('text=Continue to Google'); pg.wait_for_timeout(2500)
t.ok('gmail.send' in seen['scope'] and 'readonly' not in seen['scope'], 'first connect asks Google only to send: ' + seen['scope'][:120])

pg.evaluate("location.hash='#/apps'"); pg.wait_for_timeout(800)
card = pg.evaluate("[...document.querySelectorAll('.ak-card')].find(c=>/Gmail/.test(c.innerText)).innerText")
t.ok('Reconnect to use the narrower permission' in card, 'card offers the narrower permission: ' + card.replace('\n', ' | '))

pg.evaluate("document.querySelector('[data-act=appManage][data-id=gmail]')?.click()"); pg.wait_for_timeout(600)
dlg = pg.inner_text('#layer')
t.ok('Reconnect to use the narrower permission' in dlg and 'Aiki does not use the extra permission' in dlg, 'manage dialog explains it')
t.shot('241_reconnect_narrow')
before = len([c for c in jget('/__e2e/google') if 'revoke' in c]) if isinstance(jget('/__e2e/google'), list) else 0
pg.locator('#layer button', has_text='Reconnect').last.click(); pg.wait_for_timeout(700)
dlg2 = pg.inner_text('#layer')
t.ok('WHAT AIKI ASKS GOOGLE FOR' in dlg2.upper() and 'ends the old permission with Google' in dlg2 and 'Limited Use requirements' in dlg2, 'reconnect opens the connect screen with the same words, before Google')
pg.click('text=Continue to Google'); pg.wait_for_timeout(2500)
calls = jget('/__e2e/google')
revokes = [c for c in calls if 'oauth2.googleapis.com/revoke' in c]
t.ok(len(revokes) > before, f'the old token was revoked at Google ({len(revokes)} revoke call(s))')
t.ok('gmail.send' in seen['scope'] and 'readonly' not in seen['scope'], 'Google is then asked only for the narrow permission')
t.done()
