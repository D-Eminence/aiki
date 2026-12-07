from lib import *
from urllib.parse import urlparse, parse_qs
tag = str(int(time.time())); email = f'bola{tag}@example.com'
t = T(); pg = t.pg
t.open(); t.signup('Bola Ade', email); t.onboard('shop')

def google(route):
    q = parse_qs(urlparse(route.request.url).query)
    route.fulfill(status=302, headers={'location': f"{BASE}/api/apps/google/callback?code=abc&state={q['state'][0]}"})
pg.route('https://accounts.google.com/**', google)

# helper drafts an email; sending needs Gmail
pg.evaluate("location.hash='#/chat'"); pg.wait_for_timeout(400)
pg.fill('#cmp', 'Please email Tunde about the rice'); pg.press('#cmp', 'Enter')
t.wait("document.querySelectorAll('.ak-approval').length>0", label='approval card')
t.ok('Rice order' in t.text() and 'tunde@example.com' in t.text(), 'approval card shows the drafted email')
t.shot('20_approval')
pg.click('[data-act=apSend]'); pg.wait_for_timeout(900)
t.ok('Connect Gmail' in t.text(), 'sending without Gmail opens the connect dialog')
t.shot('21_connect_dialog')
pg.click('text=Continue to Google'); pg.wait_for_timeout(1800)
t.ok('#/apps' in pg.url and 'connected' not in pg.url, 'came back to Apps and cleaned the URL: ' + pg.url)
t.ok(pg.evaluate("W().apps.gmail&&W().apps.gmail.account")=='e2e.user@gmail.com', 'Gmail shows as connected as e2e.user@gmail.com')
t.ok('Gmail is connected' in t.text() or pg.evaluate("!!document.querySelector('.ak-toast, [role=status]')"), 'toast on return')
t.shot('22_apps')

# send for real (mock Google)
pg.evaluate("location.hash='#/chat/'+W().chats[0].id"); pg.wait_for_timeout(700)
t.ok(pg.locator('[data-act=apSend]').count() == 1, 'approval is still waiting')
pg.click('[data-act=apSend]')
t.wait("/Sent to tunde/.test(document.body.innerText)", label='sent state')
t.ok('POST https://gmail.googleapis.com/gmail/v1/users/me/messages/send' in jget('/__e2e/google'), 'server called Gmail send')
t.shot('23_sent')

# disconnect
pg.evaluate("location.hash='#/apps'"); pg.wait_for_timeout(500)
pg.click('[data-act=appManage] >> nth=0'); pg.wait_for_timeout(400); t.shot('24_manage')
pg.click('text=Disconnect'); pg.wait_for_timeout(1200)
t.ok(not pg.evaluate("!!(W().apps.gmail)"), 'disconnect removes the connection')

# a denied consent shows a clear message
pg.unroute('https://accounts.google.com/**')
pg.route('https://accounts.google.com/**', lambda r: r.fulfill(status=302, headers={'location': f"{BASE}/api/apps/google/callback?error=access_denied&state={parse_qs(urlparse(r.request.url).query)['state'][0]}"}))
pg.evaluate("location.hash='#/apps'"); pg.wait_for_timeout(300)
pg.click('[data-act=appConnect] >> nth=0'); pg.wait_for_timeout(500)
if pg.locator('text=Continue to Google').count(): pg.click('text=Continue to Google')
pg.wait_for_timeout(1800)
t.ok('did not allow' in t.text() or 'not connected' in t.text(), 'denied consent explained')
t.shot('25_denied')
t.done()
