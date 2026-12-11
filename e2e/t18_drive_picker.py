"""Google Drive with only the files you choose (the drive.file permission). Run against a server started with
GOOGLE_READ_ACCESS=false GOOGLE_PICKER_KEY=AIzaSyE2eKey GOOGLE_PROJECT_NUMBER=123456789012.
Google's own picker cannot run here, so a small stand-in for its script is served in place of apis.google.com/js/api.js; everything
else is the real app, the real picker page with its real Content-Security-Policy, and the real server."""
from lib import *
from urllib.parse import urlparse, parse_qs
tag = str(int(time.time()))

STUB = r"""
(function(){
  var rec = window.__rec = {features: [], cfg: {}};
  function DocsView(id){ this.id = id; rec.view = this; }
  ['setIncludeFolders','setSelectFolderEnabled','setMode','setMimeTypes'].forEach(function(m){ DocsView.prototype[m] = function(v){ this['_' + m] = v; return this; }; });
  function Builder(){}
  Builder.prototype = {
    addView: function(v){ rec.view = v; return this; }, enableFeature: function(f){ rec.features.push(f); return this; },
    setTitle: function(t){ rec.cfg.title = t; return this; }, setOAuthToken: function(t){ rec.cfg.token = t; return this; },
    setDeveloperKey: function(k){ rec.cfg.key = k; return this; }, setAppId: function(a){ rec.cfg.appId = a; return this; },
    setCallback: function(cb){ window.__pickCb = cb; return this; },
    build: function(){ return { setVisible: function(v){ rec.visible = v; } }; } };
  window.google = { picker: { DocsView: DocsView, PickerBuilder: Builder, ViewId: {DOCS: 'all'}, DocsViewMode: {LIST: 'list'}, Feature: {MULTISELECT_ENABLED: 'multi'},
    Response: {ACTION: 'action', DOCUMENTS: 'docs'}, Action: {PICKED: 'picked', CANCEL: 'cancel'}, Document: {ID: 'id'} } };
  window.gapi = { load: function(n, o){ setTimeout(function(){ (o.callback || o)(); }, 0); } };
})();
"""

cfg = jget('/api/config')
assert cfg.get('googleDrive') == 'picked', 'start the server with GOOGLE_READ_ACCESS=false and the picker keys: ' + str(cfg.get('googleDrive'))

t = T(); pg = t.pg
t.open(); t.signup('Dara Drive', f'dara{tag}@example.com'); t.onboard('shop')
seen = {}
def google(route):
    q = parse_qs(urlparse(route.request.url).query); seen['scope'] = q['scope'][0]
    route.fulfill(status=302, headers={'location': f"{BASE}/api/apps/google/callback?code=drivefile&state={q['state'][0]}"})
pg.route('https://accounts.google.com/**', google)
pg.route('https://apis.google.com/js/api.js', lambda r: r.fulfill(status=200, content_type='application/javascript', body=STUB))
def picker_frame():
    fs = [f for f in pg.frames if '/drive-picker' in f.url]
    return fs[0] if fs else None
def open_picker():
    pg.click('[data-act=drivePick]'); pg.wait_for_selector('#dpick iframe', timeout=5000)
    for _ in range(60):
        f = picker_frame()
        if f and f.evaluate("typeof window.__pickCb==='function'"): return f
        pg.wait_for_timeout(150)
    raise AssertionError('the picker never opened')

# ---------- 1. connect: Drive is offered, and Google is asked only for the picked-files permission
pg.evaluate("location.hash='#/apps'"); pg.wait_for_timeout(800)
t.ok('Google Drive (files you choose)' in t.text(), 'the banner says Drive works with files you choose')
card = pg.evaluate("[...document.querySelectorAll('.ak-card')].find(c=>/Google Drive/.test(c.innerText)).innerText")
t.ok('Coming soon' not in card and 'Choose the files helpers may read' in card, 'Drive card is live: ' + card.replace('\n', ' | ')[:110])
pg.click('[data-act=appConnect][data-id=gdrive]'); pg.wait_for_timeout(500)
dlg = pg.inner_text('#layer')
t.ok("See and read only the files you choose in Google's file picker" in dlg and 'rest of your Drive' in dlg and 'Limited Use requirements' in dlg, 'the permission list says what helpers can and cannot see: ' + dlg.replace(chr(10), ' | ')[:300])
t.shot('200_drive_connect_dialog')
pg.click('text=Continue to Google'); pg.wait_for_timeout(2500)
t.ok('drive.file' in seen['scope'] and 'readonly' not in seen['scope'] and 'gmail' not in seen['scope'], 'Google is asked only for drive.file: ' + seen['scope'])
t.wait("(W().apps.gdrive||{}).access==='picked'", label='connected in picked mode')
t.wait("!!document.getElementById('dpick')", timeout=10, label="the picker opens by itself after the first connection")
t.ok('Now choose the files helpers may read' in t.text() or pg.locator('#drive-panel').count() == 1, 'after connecting, the file list is waiting')
for _ in range(60):
    f = picker_frame()
    if f and f.evaluate("typeof window.__pickCb==='function'"): break
    pg.wait_for_timeout(150)
f.evaluate("window.__pickCb({action: 'cancel'})")
t.wait("!document.getElementById('dpick')", timeout=8, label='the person can dismiss it and come back later')
panel = pg.inner_text('#drive-panel')
t.ok('Google Drive: files helpers can read' in panel and 'No files yet' in panel, 'panel starts empty')
t.shot('201_drive_panel_empty')

# ---------- 2. choose files in the picker
f = open_picker()
t.shot('202_picker_open')
rec = f.evaluate("window.__rec")
t.ok(rec['cfg']['token'] == 'ya29.first' and rec['cfg']['key'] == 'AIzaSyE2eKey' and rec['cfg']['appId'] == '123456789012', f"the picker gets the token, API key and project number ({rec['cfg']})")
t.ok(rec['features'] == ['multi'] and rec['view']['_setMode'] == 'list' and 'application/vnd.google-apps.document' in rec['view']['_setMimeTypes'] and 'pdf' not in rec['view']['_setMimeTypes'], 'it allows several files, as a list, readable types only')
t.ok(pg.evaluate("document.getElementById('dpick').getAttribute('aria-modal')") == 'true', 'the frame is a modal dialog')
f.evaluate("window.__pickCb({action: 'picked', docs: [{id: 'e2edoc00001'}, {id: 'e2esheet001'}]})")
t.wait("!document.getElementById('dpick')", timeout=10, label='picker closes when files are added')
t.wait("(document.getElementById('toasts')||{innerText:''}).innerText.includes('2 files added')", timeout=6, label='a toast says two files were added')
t.wait("((W().apps.gdrive||{}).files||[]).length===2", timeout=10, label='two files listed')
pg.wait_for_timeout(500)
panel = pg.inner_text('#drive-panel')
t.ok('Product plan' in panel and 'Budget 2027' in panel and 'Google Doc' in panel and 'Google Sheet' in panel, 'the chosen files are listed with their names from Google')
t.shot('203_drive_files_listed')

# ---------- 3. cancel does nothing; an id Google does not vouch for is refused with a reason
f = open_picker(); f.evaluate("window.__pickCb({action: 'cancel'})")
t.wait("!document.getElementById('dpick')", timeout=8, label='cancel closes the picker')
t.ok(len(pg.evaluate("W().apps.gdrive.files")) == 2, 'cancelling adds nothing')
f = open_picker(); f.evaluate("window.__pickCb({action: 'picked', docs: [{id: 'notpicked999'}]})"); pg.wait_for_timeout(1500)
t.shot('204_picker_error')
t.ok('choose it again' in f.inner_text('body').lower(), 'a file Google does not vouch for is refused: ' + f.inner_text('body').replace('\n', ' ')[:80])
f.click('#close'); t.wait("!document.getElementById('dpick')", timeout=8, label='Close dismisses the error')
t.ok(len(pg.evaluate("W().apps.gdrive.files")) == 2, 'nothing was added')

# ---------- 4. take one off the list
pg.click('[data-act=driveUnpick][data-id=e2esheet001]'); pg.wait_for_timeout(1200)
t.wait("((W().apps.gdrive||{}).files||[]).length===1", label='one file left')
t.ok('Budget 2027' not in pg.inner_text('#drive-panel') and 'Product plan' in pg.inner_text('#drive-panel'), 'removed file leaves the list')

# ---------- 5. offline, and a picker page that cannot be reached, both leave a way out
t.ctx.set_offline(True); pg.evaluate("openDrivePicker()"); pg.wait_for_timeout(400)
t.ok('You need to be online' in pg.inner_text('#toasts') and pg.locator('#dpick').count() == 0, 'offline: says so instead of opening a broken frame')
t.ctx.set_offline(False)
c3 = t.b.new_context(storage_state=t.ctx.storage_state(), service_workers='block', viewport={'width': 1280, 'height': 800})  # a copy of this sign-in, without the app's offline worker, so the block below applies
p3 = c3.new_page()
p3.goto(BASE + '/?app=1#/apps'); p3.wait_for_selector('[data-act=drivePick]', timeout=15000)
p3.route('**/drive-picker**', lambda r: r.abort())
p3.click('[data-act=drivePick]'); p3.wait_for_selector('#dpick', timeout=5000)
for _ in range(100):
    if p3.evaluate("!document.querySelector('.dpick-stuck').hidden"): break
    p3.wait_for_timeout(200)
t.ok(p3.evaluate("!document.querySelector('.dpick-stuck').hidden"), 'a picker page that never loads shows a way out after ten seconds')
p3.screenshot(path=SH + '205_picker_stuck.png')
p3.click('.dpick-stuck button'); p3.wait_for_timeout(300)
t.ok(p3.locator('#dpick').count() == 0, 'Close dismisses it')
c3.close()

# ---------- 6. the page's own policy, and the app's stays strict
r = pg.request.get(BASE + '/drive-picker?w=x')
csp = r.headers['content-security-policy']
t.ok('apis.google.com' in csp and 'docs.google.com' in csp and "unsafe-eval" not in csp, 'picker page allows Google hosts only for the picker')
appr = pg.request.get(BASE + '/?app=1')
t.ok('google' not in appr.headers['content-security-policy'], 'the main app policy allows no Google host')

# ---------- 7. phone fit
t.shot('206_apps_desktop')
pg.set_viewport_size({'width': 390, 'height': 844}); pg.wait_for_timeout(600)
t.ok(pg.evaluate("document.documentElement.scrollWidth<=window.innerWidth+1"), 'Apps with the Drive list fits a 390px phone')
t.shot('207_drive_panel_phone')
f = open_picker(); t.shot('208_picker_phone')
f.evaluate("window.__pickCb({action: 'cancel'})"); t.wait("!document.getElementById('dpick')", timeout=8, label='closed')

# ---------- 8. disconnecting removes the list
pg.set_viewport_size({'width': 1280, 'height': 800}); pg.wait_for_timeout(300)
pg.click('[data-act=appManage][data-id=gdrive]'); pg.wait_for_timeout(500)
pg.click('[role=dialog] button:has-text("Disconnect")'); pg.wait_for_timeout(1500)
t.ok(pg.locator('#drive-panel').count() == 0 and 'gdrive' not in pg.evaluate("Object.keys(W().apps)"), 'disconnecting removes the file list')
t.done()
