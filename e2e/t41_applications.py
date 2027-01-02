"""Applications: add a form link, answer what is asked, check and correct the draft, mark it submitted, find new calls
and see a reply from Gmail. Google Forms, Claude and Gmail are pretend. Run serve.py with GOOGLE_READ_ACCESS=true."""
from lib import *
from urllib.parse import urlparse, parse_qs
import sys
tag = str(int(time.time()))
t = T(); pg = t.pg
t.ctx.grant_permissions(['clipboard-read', 'clipboard-write'])
t.open(); t.signup('Ada Obi', f'ada{tag}@example.com'); t.onboard('shop')
def google(route):
    q = parse_qs(urlparse(route.request.url).query)
    route.fulfill(status=302, headers={'location': f"{BASE}/api/apps/google/callback?code=abc&state={q['state'][0]}"})
pg.route('https://accounts.google.com/**', google)
def card(): return pg.inner_text('article.ak-card >> nth=0')

pg.evaluate("location.hash='#/apps'"); pg.wait_for_timeout(700)
pg.click('[data-act=appConnect][data-id=gmail]'); pg.wait_for_timeout(500)
pg.click('.ak-dialog footer .ak-btn >> nth=-1'); pg.wait_for_timeout(2000)

pg.click('a.ak-nav[href="#/applications"]'); t.wait("document.querySelector('#ap_add')!==null", label='page')
t.ok('Start here' in t.text() and 'Submitted today: 0' in t.text(), 'a new page says where to start')
t.shot('41_empty')

pg.click('[data-act=apSetup]'); pg.wait_for_timeout(300)
pg.fill('#ap_org', 'Acme Health')
pg.select_option('#ap_m_me', index=1)
pg.click('.ak-dialog button:has-text("Save")'); pg.wait_for_timeout(1200)
t.ok('Acme Health' in t.text(), 'the organisation has its own tab')

pg.click('[data-act=apFacts] >> nth=0'); pg.wait_for_timeout(300)
pg.fill('#ap_fa', 'Ada Obi runs a health records project in Nigeria, used by 5 clinics.')
pg.click('.ak-dialog button:has-text("Save")'); pg.wait_for_timeout(900)
t.ok('Start here' not in t.text(), 'background saved')

pg.fill('#ap_add', 'https://forms.gle/abc123'); pg.click('[data-act=apAdd]')
t.wait("document.body.innerText.includes('Needs your answers')", label='draft with a question')
t.ok('How many customers pay you today?' in card() and 'Seed Fund 2027' in card(), 'it asks what it cannot know')
t.ok('I agree to the terms' in card() and 'Upload your pitch deck' in card(), 'what is left to the person is listed')
t.shot('41_question')
pg.fill('article .ak-field textarea, article .ak-field input.ak-input', 'None yet'); pg.click('[data-act=apReply]')
t.wait("document.body.innerText.includes('Ready to check and submit')", label='ready')
href = pg.get_attribute('article a:has-text("Open filled form")', 'href')
q = parse_qs(urlparse(href).query)
t.ok(q.get('entry.101') == ['Ada Obi'] and q.get('entry.103') == ['Pilot'] and q.get('entry.104') == ['None yet'] and 'entry.106' not in q, 'the link carries the answers')
t.ok(q.get('authuser') == ['e2e.user@gmail.com'], 'and opens in the account for that side')

pg.click('[data-act=apOpen]'); pg.wait_for_timeout(400)
t.ok('check the numbers' in card(), 'a number that is in no saved fact is flagged')
t.shot('41_review')
pg.click('[data-act=apCheck]'); pg.wait_for_timeout(400)
pack = pg.evaluate('navigator.clipboard.readText()')
t.ok('[f2] Describe your solution' in pack and 'Records that follow the patient' in pack and 'docs.google.com' in pack, 'the check pack has the answers and the link')
pg.click('[data-act=apFix]'); pg.wait_for_timeout(300)
pg.fill('.ak-dialog textarea', 'One change:\n```\n[f2]\nRecords that follow the patient between clinics. Used by 5 clinics.\n[end]\n```\nEverything else is fine.')
pg.click('.ak-dialog button:has-text("Apply corrections")'); pg.wait_for_timeout(1200)
t.ok(pg.input_value('article textarea >> nth=0').endswith('Used by 5 clinics.') or 'Used by 5 clinics.' in pg.content(), 'corrections are applied')
t.ok('Your words' in card(), 'and marked as the person’s own')

pg.click('[data-act=apDone]'); pg.wait_for_timeout(300); pg.click('.ak-dialog button:has-text("Yes, it is submitted")')
t.wait("document.body.innerText.includes('Submitted today: 1')", label='counted')
pg.click('[data-act=apSetup]'); pg.wait_for_timeout(300); pg.click('.ak-dialog button:has-text("Save")')
t.wait("document.body.innerText.includes('Shortlisted')", timeout=30, label='reply found')
t.ok('pitch video by 5 January' in card(), 'the reply is shown on the application')
t.shot('41_submitted_reply')

pg.click('[data-act=apFind]')
t.wait("document.body.innerText.includes('Health Innovation Challenge')", timeout=30, label='found call')
t.ok('Open these yourself' in t.text(), 'a call that is not a Google Form waits for its form link')
t.shot('41_found')

pg.fill('#ap_add', 'https://grants.example.org/agent-prize'); pg.click('[data-act=apAdd]')
t.wait("document.body.innerText.includes('Deck for this one (PDF)')", timeout=30, label='rules read and deck made')
prize = pg.locator('article.ak-card', has_text='Agent Prize')
t.ok('1 rule to confirm' in prize.inner_text() and 'Is your company registered?' in prize.inner_text(), 'it reads the rules and asks what is open')
prize.locator('[data-act=apRules]').click(); pg.wait_for_timeout(400)
t.ok('Registered company' in prize.inner_text() and 'grants.example.org' in prize.inner_text(), 'the rules and the page read are shown')
t.shot('41_rules')

pg.set_viewport_size({'width': 390, 'height': 844}); pg.wait_for_timeout(500)
t.ok(pg.evaluate("document.querySelector('#main').scrollWidth<=document.querySelector('#main').clientWidth+1"), 'fits a phone screen')
t.shot('41_phone')
pg.goto(BASE + '/share?text=Apply%20here%20https%3A%2F%2Fforms.gle%2Fshared1'); pg.wait_for_timeout(2000)
t.ok('forms.gle/shared1' in pg.input_value('#ap_add'), 'a shared message lands in the box')
sys.exit(0 if t.done() else 1)
