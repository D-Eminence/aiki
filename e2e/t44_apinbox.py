"""Reply tracking: the script a person pastes into their own Gmail. The real script is copied from the app and run here
with a pretend Google around it (node), against the real server. Claude is pretend."""
from lib import *
import base64, subprocess, sys, tempfile

tag = str(int(time.time()))
PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhWpBeQAAAABJRU5ErkJggg==')

GOOGLE = r"""
const cp = require('child_process');
const store = {}, triggers = [];
const PropertiesService = {getScriptProperties: () => ({getProperty: k => store[k] || null, setProperty: (k, v) => { store[k] = v }})};
const ScriptApp = {getProjectTriggers: () => triggers.slice(), deleteTrigger: t => triggers.splice(triggers.indexOf(t), 1),
  newTrigger: f => ({timeBased: () => ({everyHours: h => ({create: () => triggers.push(f + ':' + h)})})})};
const Utilities = {base64DecodeWebSafe: s => Buffer.from(s, 'base64url'), newBlob: b => ({getDataAsString: () => Buffer.from(b).toString('utf8')})};
const Gmail = {Users: {getProfile: () => ({emailAddress: 'Ada@Example.com'}), Messages: {
  list: () => ({messages: [{id: 'mail00000001'}]}),
  get: () => ({snippet: 'short', payload: {mimeType: 'multipart/alternative', headers: [{name: 'From', value: 'team@example.org'}, {name: 'Subject', value: 'You are shortlisted'}],
    parts: [{mimeType: 'text/plain', body: {data: Buffer.from('Congratulations, you are shortlisted.').toString('base64url')}}]}})}}};
const UrlFetchApp = {fetch: (url, o) => { const out = cp.execFileSync('curl', ['-s', '--noproxy', 'localhost', '-w', '\n%{http_code}', '-X', 'POST', '-H', 'content-type: application/json',
  '-H', 'Authorization: ' + o.headers.Authorization, '--data-binary', '@-', url], {input: o.payload}).toString(); const i = out.lastIndexOf('\n');
  return {getResponseCode: () => Number(out.slice(i + 1)), getContentText: () => out.slice(0, i)}; }};
"""

t = T(); page = t.pg
t.ctx.grant_permissions(['clipboard-read', 'clipboard-write'])
t.open(); t.signup('Ada Obi', f'inbox{tag}@example.com'); t.onboard('shop')
page.evaluate("location.hash='#/applications'"); page.wait_for_selector('[data-act=apShot]')
with page.expect_file_chooser() as fc:
    page.click('[data-act=apShot]')
fc.value.set_files({'name': 'post.png', 'mimeType': 'image/png', 'buffer': PNG})
t.wait("document.body.innerText.includes('Health Prize 2027')", 30)
page.evaluate("()=>PATCH(WU('/applications/'+AP.data.items[0].id),{status:'submitted'})")
page.click('[data-act=apInbox]'); page.click('button:has-text("Copy the script")'); page.wait_for_timeout(900)
script = page.evaluate('navigator.clipboard.readText()')
t.ok("const AIKI = '" + BASE + "'" in script and "const CODE = 'akc." in script, 'the script carries this address and a one-time code')
page.click('button:has-text("Copy the settings file")'); page.wait_for_timeout(600)
t.ok('gmail.readonly' in page.evaluate('navigator.clipboard.readText()'), 'the settings file asks for read-only')
page.click('button:has-text("Copy the script")'); page.wait_for_timeout(900)
again = page.evaluate('navigator.clipboard.readText()')
t.ok(again.split("const CODE = '")[1][:60] != script.split("const CODE = '")[1][:60], 'the next inbox gets its own code without reopening the box')
script = again
page.click('button:has-text("Done")')
with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False) as f:
    f.write(GOOGLE + script + "\nconnect(); checkReplies(); console.log(JSON.stringify(triggers));")
out = subprocess.run(['node', f.name], capture_output=True, text=True, timeout=60)
print(out.stdout, out.stderr[-1500:])
t.ok(out.returncode == 0 and 'Connected Ada@Example.com' in out.stdout and '["checkReplies:1"]' in out.stdout, 'the real script runs, connects and sets its hourly check')
for _ in range(30):
    page.wait_for_timeout(500)
    got = page.evaluate("async()=>{AP.seen='';await apLoad();return AP.data}")
    if got['items'][0]['replies']:
        break
t.ok(got['items'][0]['replies'][:1] and got['items'][0]['replies'][0]['subject'] == 'You are shortlisted', 'the reply is noted on the application')
t.ok(got['settings']['inboxes'][0]['email'] == 'ada@example.com', 'the inbox is listed')
page.evaluate('rerender()'); page.click('[data-act=apInbox]'); page.wait_for_timeout(400)
t.ok('checked just now' in page.inner_text('body'), 'and shows when it last checked')
t.shot('44_inbox')
sys.exit(0 if t.done() else 1)
