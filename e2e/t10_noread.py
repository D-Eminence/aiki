from lib import *
from urllib.parse import urlparse, parse_qs
tag = str(int(time.time()))
t = T(); pg = t.pg
t.open(); t.signup('Seun Read', f'seun{tag}@example.com'); t.onboard('shop')
seen = {}
def google(route):
    q = parse_qs(urlparse(route.request.url).query); seen['scope'] = q['scope'][0]
    route.fulfill(status=302, headers={'location': f"{BASE}/api/apps/google/callback?error=access_denied&state={q['state'][0]}"})
pg.route('https://accounts.google.com/**', google)
pg.evaluate("location.hash='#/apps'"); pg.wait_for_timeout(700)
t.ok('Gmail (sending) and Google Calendar connect' in t.text(), 'banner no longer promises Drive')
card = pg.evaluate("[...document.querySelectorAll('.ak-card')].find(c=>/Google Drive/.test(c.innerText)).innerText")
t.ok('Coming soon' in card, 'Drive shows as coming soon: ' + card.replace('\n', ' | '))
pg.evaluate("document.querySelector('[data-act=appConnect][data-id=gmail]')?.click()"); pg.wait_for_timeout(500); t.shot('91_gmail_sendonly')
dlg = pg.inner_text('#layer')
t.ok('Send email, only after you approve each one' in dlg and 'Search and read' not in dlg, 'Gmail dialog lists only sending')
pg.click('text=Continue to Google'); pg.wait_for_timeout(1500)
t.ok('gmail.send' in seen.get('scope', '') and 'readonly' not in seen.get('scope', ''), 'Google is asked only for send: ' + seen.get('scope', '')[:150])
t.done()
