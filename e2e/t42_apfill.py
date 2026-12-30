"""The "Aiki Fill" bookmark on another website's own form: it reads the questions, Aiki drafts them in a small window, and the
answers go back into the page. The website and Claude are pretend; the bookmark's code is the real one."""
from lib import *
from urllib.parse import unquote
import json, sys

SITE = 'https://grants.example.org/apply?cohort=5&token=abc123'
FORM = """<!doctype html><html><head><title>Website Grant - Apply</title></head><body>
<nav><input type="text" aria-label="Search the site"></nav>
<h1>Website Grant</h1><h2>Apply for cohort five</h2>
<form id="f" onsubmit="window.submitted=(window.submitted||0)+1;return false">
<p><label for="n">Full name *</label><input id="n" required></p>
<p><label for="d">Describe your solution</label><textarea id="d" maxlength="200"></textarea></p>
<p><label>Country <select id="c"><option value="">Choose</option><option value="gh">Ghana</option><option value="ng">Nigeria</option></select></label></p>
<div><div>Which stage are you at?</div>
 <label><input type="radio" name="s" value="1" style="opacity:0">Idea</label><label><input type="radio" name="s" value="2" style="opacity:0">Pilot</label></div>
<fieldset><legend>Sectors</legend><label><input type="checkbox" name="x">Health</label><label><input type="checkbox" name="x">Education</label><label><input type="checkbox" name="x">Finance</label></fieldset>
<p><label><input type="checkbox" id="agree">I agree to the terms and conditions</label></p>
<div><span>Email</span><div><input id="e" type="email"></div></div>
<p><input id="t" type="number" aria-label="Team size"></p>
<p id="sl">Your story</p><div id="story" contenteditable="true" aria-labelledby="sl" style="border:1px solid #999;min-height:40px"></div>
<p><label for="w">Website</label><input id="w" type="url" value="typed-before-should-not-be-sent"></p>
<p><label for="pw">Password</label><input id="pw" type="password" value="hunter2"></p>
<p><label for="cc">Card number</label><input id="cc"></p>
<input type="hidden" name="csrf" value="secret-csrf">
<p><label for="up">Pitch deck</label><input id="up" type="file"></p>
<p><button>Submit application</button></p></form>
<script>window.state={};document.getElementById('n').addEventListener('input',e=>state.name=e.target.value)</script>
</body></html>"""

tag = str(int(time.time()))


def until(page, js, timeout=30):
    # polled from here: Aiki's content security policy refuses a string to be evaluated inside the page
    end = time.time() + timeout
    while time.time() < end:
        try:
            if page.evaluate('()=>(' + js + ')'):
                return
        except Exception as e:  # noqa: BLE001 - the window reloads when the button is clicked again
            if 'context was destroyed' not in str(e):
                raise
        page.wait_for_timeout(300)
    raise AssertionError('timed out waiting for: ' + js)
t = T(); pg = t.pg
t.ctx.grant_permissions(['clipboard-read', 'clipboard-write'])
t.ctx.route('https://grants.example.org/**', lambda r: r.fulfill(status=200, content_type='text/html', body=FORM))
t.open(); t.signup('Ada Obi', f'fill{tag}@example.com'); t.onboard('shop')
pg.evaluate("location.hash='#/applications'"); t.wait("document.querySelector('#ap_add')!==null", label='page')
pg.click('[data-act=apWebsites]'); pg.wait_for_timeout(400)
href = pg.get_attribute('#ap_mark', 'href')
t.ok(href.startswith('javascript:') and '</script' not in unquote(href), 'there is a bookmark to drag')
code = unquote(href[len('javascript:'):])
pg.keyboard.press('Escape')

site = t.ctx.new_page(); errors = []
site.on('pageerror', lambda e: errors.append(str(e)))
site.goto(SITE)
with t.ctx.expect_page() as opened:
    site.evaluate(code)
pop = opened.value
pop.on('pageerror', lambda e: errors.append(str(e)))
until(pop, "document.body.innerText.includes('questions found on')", 20)
text = pop.inner_text('#main')
t.ok('10 questions' in text.replace('\n', ' ') or '11 questions' in text, 'the window says how many questions it found')
page = pop.evaluate('JSON.stringify(AP.fill.page)')
data = json.loads(page)
titles = [f['title'] for f in data['fields']]
t.ok(titles == ['Full name', 'Describe your solution', 'Country', 'Which stage are you at?', 'Sectors', 'I agree to the terms and conditions',
                'Email', 'Team size', 'Your story', 'Website', 'Pitch deck'], 'the questions are read as they are labelled: ' + repr(titles))
t.ok(not any(x in page for x in ('hunter2', 'secret-csrf', 'typed-before', 'abc123', 'Card number', 'Search the site')),
     'nothing typed, no password, card box, hidden value or token leaves the page')
pop.click('[data-act=apPage][data-v=me]')
until(pop, "document.querySelector('[data-act=apPut]')!==null", 30)
t.ok('Only what you see here is sent' in pop.inner_text('#main'), 'the answers are shown before anything goes to the site')
pop.screenshot(path='shots/42_window.png')
pop.click('[data-act=apPut]')
until(site, "document.querySelector('#aiki-fill-panel')!==null && document.querySelector('#aiki-fill-panel').innerText.includes('Aiki filled')", 10)
got = site.evaluate("""({n:document.getElementById('n').value,state:state.name,d:document.getElementById('d').value,c:document.getElementById('c').value,
 s:(document.querySelector('input[name=s]:checked')||{}).value,x:[...document.querySelectorAll('input[name=x]')].map(e=>e.checked),agree:document.getElementById('agree').checked,
 e:document.getElementById('e').value,t:document.getElementById('t').value,story:document.getElementById('story').innerText.trim(),w:document.getElementById('w').value,
 pw:document.getElementById('pw').value,cc:document.getElementById('cc').value,submitted:window.submitted||0})""")
t.ok(got['n'] == 'Ada Obi' and got['state'] == 'Ada Obi', 'text boxes are filled so the page notices: ' + repr(got))
t.ok(got['c'] == 'ng' and got['s'] == '2' and got['x'] == [True, False, True], 'menus, single choices and tick lists are set')
t.ok(got['e'] == 'ada@example.com' and got['t'] == '4' and got['story'] == 'We started in 2026.' and got['w'] == 'https://example.org' and got['d'].startswith('Records'), 'the rest too')
t.ok(not got['agree'] and got['pw'] == 'hunter2' and got['cc'] == '' and got['submitted'] == 0, 'the agreement is not ticked, secrets are untouched, nothing is submitted')
site.screenshot(path='shots/42_site.png', full_page=True)

# the same button again on the same questions keeps the draft
site.evaluate(code)
pop.wait_for_timeout(2500)
until(pop, "document.body.innerText.includes('questions found on')", 20)
pop.click('[data-act=apPage][data-v=me]')
until(pop, "document.querySelector('[data-act=apPut]')!==null", 10)
pg.bring_to_front(); pg.evaluate("AP.at=0; apLoad()"); pg.wait_for_timeout(1500)
t.ok(pg.evaluate("AP.data.items.length") == 1, 'clicking again does not list it twice')

# a window on another site cannot feed Aiki questions in someone else's name
pop.evaluate("window.dispatchEvent(new MessageEvent('message',{data:{aiki:'fields',url:'https://evil.example/x',fields:[{key:'k1',title:'x'}]},origin:'https://evil.example'}))")
t.ok(pop.evaluate('AP.fill.origin') == 'https://grants.example.org', 'only the window that opened it is listened to')
# if the small window cannot talk to the page, the questions and answers can be carried across by hand
site2 = t.ctx.new_page(); site2.on('pageerror', lambda e: errors.append(str(e)))
site2.goto(SITE); site2.evaluate('window.open=()=>null'); site2.evaluate(code)
site2.wait_for_selector('#aiki-fill-panel textarea')
site2.click('#aiki-fill-panel button:has-text("Copy the questions")'); site2.wait_for_timeout(500)
copied = site2.evaluate('navigator.clipboard.readText()')
hand = t.ctx.new_page(); hand.on('pageerror', lambda e: errors.append(str(e)))
hand.goto(BASE + '/?app=1#/applications?fill=1'); hand.wait_for_selector('#ap_hand')
hand.fill('#ap_hand', copied); hand.click('[data-act=apHand]')
until(hand, "document.body.innerText.includes('questions found on')", 10)
hand.click('[data-act=apPage][data-v=me]')
until(hand, "document.querySelector('[data-act=apPut]')!==null", 20)
hand.click('[data-act=apPut]'); hand.wait_for_timeout(600)
answers = hand.evaluate('navigator.clipboard.readText()')
site2.fill('#aiki-fill-panel textarea', answers); site2.click('#aiki-fill-panel button:text-is("Fill")')
t.ok(site2.input_value('#n') == 'Ada Obi' and site2.input_value('#c') == 'ng' and site2.evaluate('window.submitted||0') == 0, 'by hand works too')
t.ok(not errors, 'no script errors: ' + repr(errors))
sys.exit(0 if t.done() else 1)
