import os
import json, time, urllib.request
from playwright.sync_api import sync_playwright
BASE = os.environ.get('AIKI_URL', 'http://localhost:8765')
SH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'shots') + '/'
import os; os.makedirs(SH, exist_ok=True)
def jget(path):
    return json.loads(urllib.request.urlopen(BASE + path).read())
def jpost(path, body):
    r = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers={'content-type': 'application/json'}, method='POST')
    return json.loads(urllib.request.urlopen(r).read())
class T:
    def __init__(s, vw=1280, vh=800, mobile=False, ctx=None):
        s.p = sync_playwright().start()
        s.b = s.p.chromium.launch(executable_path=os.environ.get('CHROME') or None, args=['--no-sandbox'] + os.environ.get('E2E_CHROME_ARGS', '').split())
        kw = dict(viewport={'width': vw, 'height': vh}, accept_downloads=True)
        if mobile: kw.update(is_mobile=True, has_touch=True, device_scale_factor=2)
        s.ctx = s.b.new_context(**kw); s.errs = []; s.fails = []
        s.pg = s.page()
    def page(s):
        pg = s.ctx.new_page()
        pg.on('pageerror', lambda e: s.errs.append('PAGEERROR ' + str(e)))
        pg.on('console', lambda m: s.errs.append('CONSOLE ' + m.type + ' ' + m.text) if m.type in ('error', 'warning') else None)
        return pg
    def ctx2(s, vw=1280, vh=800):
        c = s.b.new_context(viewport={'width': vw, 'height': vh}, accept_downloads=True)
        pg = c.new_page()
        pg.on('pageerror', lambda e: s.errs.append('PAGEERROR ' + str(e)))
        pg.on('console', lambda m: s.errs.append('CONSOLE ' + m.type + ' ' + m.text) if m.type in ('error', 'warning') else None)
        return c, pg
    def open(s, path='/'): s.pg.goto(BASE + ('/?app=1' if path == '/' else path)); s.pg.wait_for_timeout(500)
    def ok(s, cond, label):
        print(('PASS ' if cond else 'FAIL ') + label)
        if not cond: s.fails.append(label)
    def shot(s, n): s.pg.screenshot(path=SH + n + '.png')
    def wait(s, js, timeout=15, pg=None, label=''):
        pg = pg or s.pg; t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                if pg.evaluate(js): return True
            except Exception: pass
            time.sleep(0.15)
        raise AssertionError('timed out waiting for: ' + (label or js[:120]))
    def text(s): return s.pg.inner_text('body')
    def signup(s, name, email, pw='correct horse 42'):
        pg = s.pg
        pg.click('text=Create an account') if pg.locator('text=Create an account').count() else None
        pg.fill('#au_n', name); pg.fill('#au_e', email); pg.fill('#au_p', pw); pg.click('button[type=submit]'); pg.wait_for_timeout(900)
    def onboard(s, tpl='shop'):
        pg = s.pg
        pg.click(f'button[data-v={tpl}]'); pg.click('text=Continue'); pg.click('text=Open my workspace'); pg.wait_for_timeout(900)
    def done(s):
        real = [e for e in s.errs if 'Failed to load resource: the server responded with a status of' not in e]
        print('JS ERRORS:', real if real else 'none'); print('FAILS:', s.fails if s.fails else 'none')
        s.b.close(); s.p.stop()
        return not s.fails

def upgrade(t, pg, plan='plus'):
    """Buys a plan through the real UI and the real server; only Paystack itself is faked."""
    from urllib.parse import urlparse, parse_qs
    def checkout(route):
        ref = parse_qs(urlparse(route.request.url).query)['ref'][0]
        route.fulfill(status=302, headers={'location': f'{BASE}/#/settings/billing?trxref={ref}&reference={ref}'})
    pg.route('https://checkout.paystack.com/**', checkout)
    pg.evaluate("location.hash='#/settings/billing'"); pg.wait_for_timeout(900)
    pg.click(f'[data-act=srvCheckout][data-id={plan}]'); pg.wait_for_timeout(2500)
    pg.unroute('https://checkout.paystack.com/**')
    # Paystack also tells the server about the subscription it just created
    wid = pg.evaluate('db.cur')
    jpost('/__e2e/webhook', {"event": "subscription.create", "data": {"subscription_code": "SUB_" + wid, "email_token": "tok9", "customer": {"customer_code": "CUS_e2e"},
                                                                  "plan": {"plan_code": "PLN_plus" if plan == "plus" else "PLN_biz"}, "next_payment_date": "2027-01-01T00:00:00.000Z"}})
    pg.wait_for_timeout(1200)
