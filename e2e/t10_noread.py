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
t.ok('Send email from your Gmail, only after you approve each one' in dlg and 'Search and read' not in dlg and 'never reads, searches or lists your inbox' in dlg, 'Gmail dialog lists only sending')
t.ok('Aiki\'s use and transfer to any other app of information received from Google APIs will adhere to Google API Services User Data Policy, including the Limited Use requirements.' in dlg, 'Gmail dialog carries the Limited Use sentence')
t.ok(pg.locator('#layer a[href="/privacy"]').count() == 1 and pg.locator('#layer a[href="/terms"]').count() == 1, 'Gmail dialog links to the Privacy Policy and Terms')
pg.click('text=Continue to Google'); pg.wait_for_timeout(1500)
t.ok('gmail.send' in seen.get('scope', '') and 'readonly' not in seen.get('scope', ''), 'Google is asked only for send: ' + seen.get('scope', '')[:150])
t.done()
