"""On the hosted app nobody sees a place to enter a Claude API key."""
from lib import *
import re
tag = str(int(time.time()))
t = T(); pg = t.pg
cfg = jget('/api/config')
t.ok(cfg.get('ownKey') is False, 'server says own keys are off')
t.open()
t.ok(pg.locator('a[href="/privacy"]').count() == 1 and pg.locator('a[href="/terms"]').count() == 1, 'sign-in screen links the Privacy Policy and Terms')
pg.goto(BASE + '/privacy'); pg.wait_for_timeout(400)
t.ok('Privacy Policy' in pg.inner_text('body') and 'Limited Use' in pg.inner_text('body'), '/privacy opens without signing in')
pg.goto(BASE + '/terms'); pg.wait_for_timeout(400)
t.ok('Terms of Service' in pg.inner_text('body'), '/terms opens without signing in')
t.shot('132_terms')
t.open(); t.signup('No Key', f'nokey{tag}@example.com'); t.onboard('shop')
pg.evaluate("location.hash='#/settings/developer'"); pg.wait_for_timeout(900)
txt = pg.inner_text('body')
t.ok('AI helper' in txt and 'The AI helper is on' in txt, 'AI helper tab says it is on')
t.ok(pg.locator('#dv_k').count() == 0 and pg.locator('input[type=password]').count() == 0, 'no key input on the AI helper tab')
t.ok('API key' not in txt and 'sk-ant' not in txt and 'Remove my key' not in txt, 'no mention of an API key on the tab: ' + txt[txt.find('AI helper'):][:260].replace('\n', ' | '))
t.shot('131_ai_tab')
# the Research ability does not send people off to find a key
pg.evaluate("location.hash='#/helpers/aiki'"); pg.wait_for_timeout(900)
htxt = pg.inner_text('body')
t.ok('Needs an API key' not in htxt and 'API key' not in htxt, 'no API key text on the helper page')
# the server refuses a key even if someone sends one by hand
r = pg.evaluate("""fetch('/api/w/'+db.cur+'/ai',{method:'PUT',headers:{'X-Requested-With':'aiki-web','content-type':'application/json'},body:JSON.stringify({key:'sk-ant-sneaky-key-1234567890'})}).then(async r=>[r.status,(await r.json()).error.code])""")
t.ok(r == [403, 'own_key_off'], f'the server refuses a key sent by hand: {r}')
# every settings tab and the chat screen
for tab in ['profile', 'workspace', 'billing', 'security', 'data', 'about']:
    pg.evaluate(f"location.hash='#/settings/{tab}'"); pg.wait_for_timeout(500)
    t.ok('API key' not in pg.inner_text('body'), f'no API key text on settings/{tab}')
pg.evaluate("location.hash='#/chat'"); pg.wait_for_timeout(600)
t.ok('API key' not in pg.inner_text('body'), 'no API key text in chat')
t.done()
