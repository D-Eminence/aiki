"""Browser test: Aiki never sits on a blank screen when it starts, even when the device's storage or the server does not answer."""
from lib import *
tag = str(int(time.time()))
HUNG = "IDBFactory.prototype.open=function(){return {}};"   # storage that never answers, as iPhones sometimes do

t = T(vw=390, vh=844, mobile=True); pg = t.pg
html = urllib.request.urlopen(BASE + '/?app=1').read().decode()
t.ok('id="boot"' in html and 'Opening Aiki' in html, 'the page draws something before any script has run')
t.open(); t.signup('Start Person', f'start{tag}@example.com'); t.onboard('shop')
t.open(); pg.wait_for_timeout(2500)
t.ok(pg.locator('.app').count() == 1 and pg.locator('#boot').count() == 0, 'a returning device opens into the app')
pg.add_init_script(HUNG); t0 = time.time(); t.open()
t.wait("!!document.querySelector('.app')", timeout=12, label='app drawn with storage hung')
t.ok('Good ' in t.text(), f'it still opens when storage never answers ({time.time()-t0:.1f}s)')
pg.evaluate("location.hash='#/applications'"); pg.wait_for_timeout(5500)
t.ok('New application' in t.text() or 'Add applications' in t.text() or 'Nothing here yet' in t.text(), 'and Applications still loads')
t.done()

# a first visit while the server is not answering: a clear message and a way to try again, not a white screen
t = T(vw=390, vh=844, mobile=True)
ctx = t.b.new_context(viewport={'width': 390, 'height': 844}, service_workers='block'); pg = ctx.new_page(); t.pg = pg
held = []
pg.route('**/api/config', lambda r: held.append(r))
pg.goto(BASE + '/?app=1', wait_until='domcontentloaded'); pg.wait_for_timeout(1000)
t.ok('Opening Aiki' in t.text(), 'while waiting it says it is opening')
pg.wait_for_timeout(9500)
txt = t.text()
t.ok('taking longer' in txt and 'Waiting for: the Aiki server' in txt and 'Try again' in txt, 'after a while it says what it is waiting for, with a Try again button: ' + txt.replace('\n', ' | ')[:200])
t.shot('481_slow_start')
before = len(held); pg.click('#boot-slow button'); pg.wait_for_timeout(2500)
t.ok(len(held) > before and 'Opening Aiki' in t.text(), 'Try again starts over')
for r in held[before:]: r.continue_()
pg.unroute('**/api/config'); pg.wait_for_timeout(3000)
t.ok(pg.locator('#au_e').count() == 1, 'once the server answers, the sign-in screen opens')
assert t.done()
