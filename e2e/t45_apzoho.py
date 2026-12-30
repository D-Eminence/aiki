"""Reply tracking for a Zoho mailbox: the person pastes their own read-only key. Zoho and Claude are pretend."""
from lib import *
import base64, sys

tag = str(int(time.time()))
PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhWpBeQAAAABJRU5ErkJggg==')

t = T(); page = t.pg
t.ctx.grant_permissions(['clipboard-read', 'clipboard-write'])
t.open(); t.signup('Ada Obi', f'zoho{tag}@example.com'); t.onboard('shop')
page.evaluate("location.hash='#/applications'"); page.wait_for_selector('[data-act=apShot]')
with page.expect_file_chooser() as fc:
    page.click('[data-act=apShot]')
fc.value.set_files({'name': 'post.png', 'mimeType': 'image/png', 'buffer': PNG})
t.wait("document.body.innerText.includes('Health Prize 2027')", 30)
page.evaluate("()=>PATCH(WU('/applications/'+AP.data.items[0].id),{status:'submitted'})")
page.click('[data-act=apInbox]'); page.click('button:has-text("Connect Zoho")'); page.wait_for_selector('#ap_z_code')
t.shot('45_zoho_box')
page.click('button:has-text("Copy permissions")'); page.wait_for_timeout(500)
t.ok(page.evaluate('navigator.clipboard.readText()') == 'ZohoMail.accounts.READ,ZohoMail.folders.READ,ZohoMail.messages.READ', 'only read permissions are asked for')
page.click('button:has-text("Connect"):not(:has-text("Zoho"))'); page.wait_for_timeout(500)
t.ok(page.is_visible('#ap_z_code') and 'Paste all three' in page.inner_text('body'), 'empty boxes are refused')
page.fill('#ap_z_id', '1000.ABCDEFGHIJKLMNOP'); page.fill('#ap_z_secret', 'a1' * 20); page.fill('#ap_z_code', '1000.expired' + 'b' * 30)
page.press('#ap_z_code', 'Enter'); page.wait_for_timeout(900)
t.ok(page.is_visible('#ap_z_code') and 'make a new one' in page.inner_text('body'), 'an expired code is explained and the box stays open')
t.ok(page.eval_on_selector('#ap_z_secret', 'e=>getComputedStyle(e).webkitTextSecurity') == 'disc', 'the secret is hidden')
t.ok(page.evaluate("document.querySelectorAll('.ak-dialog input[type=password]').length") == 0, 'no password box for the browser to fill with a saved sign-in')
page.fill('#ap_z_code', '1000.' + 'b' * 30); page.press('#ap_z_code', 'Enter')
t.wait("document.body.innerText.includes('Connected ada@company.example')", 20)
for _ in range(30):
    page.wait_for_timeout(500)
    got = page.evaluate("async()=>{AP.seen='';await apLoad();return AP.data}")
    if got['items'][0]['replies']:
        break
t.ok(got['items'][0]['replies'][:1] and got['items'][0]['replies'][0]['subject'] == 'You are shortlisted', 'the reply is noted on the application')
page.evaluate('rerender()'); page.click('[data-act=apInbox]'); page.wait_for_timeout(400)
body = page.inner_text('body')
t.ok('ada@company.example' in body and 'checked just now' in body, 'the mailbox is listed with when it was checked')
page.click('button:has-text("Zoho settings")'); page.wait_for_selector('#ap_z_code')
page.click('button:has-text("Turn off")'); page.wait_for_timeout(900)
t.ok(page.evaluate("async()=>{AP.seen='';await apLoad();return AP.data.settings.zoho}") is None, 'it can be turned off')
sys.exit(0 if t.done() else 1)
