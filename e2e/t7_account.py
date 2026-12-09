from lib import *
import zipfile, re
tag = str(int(time.time())); email = f'kemi{tag}@example.com'; pw1 = 'correct horse 42'; pw2 = 'brand new pass 99'; pw3 = 'third password 55'
t = T(); pg = t.pg
t.open(); t.signup('Kemi Ola', email, pw1); t.onboard('shop')

# --- change password in Settings > Security
pg.evaluate("location.hash='#/settings/security'"); pg.wait_for_timeout(1200); t.shot('70_security')
t.ok('This device' in t.text(), 'sessions list shows this device')
pg.fill('#sp_c', pw1); pg.fill('#sp_n', pw2); pg.click('form[data-submit=srvPassword] button[type=submit]'); pg.wait_for_timeout(1500)
t.ok('Password changed' in t.text(), 'password changed')
t.ok(pg.evaluate('SRV.ready'), 'still signed in on this device after changing password')

# --- second device, then sign it out from the first
cB, B = t.ctx2(); B.goto(BASE + '/?app=1'); B.wait_for_timeout(700)
B.fill('#au_e', email); B.fill('#au_p', pw2); B.click('button[type=submit]'); B.wait_for_timeout(2000)
t.ok(B.evaluate('SRV.ready'), 'signed in on a second device with the new password')
pg.reload(); pg.wait_for_timeout(1500); pg.evaluate("location.hash='#/settings/security'"); pg.wait_for_timeout(1200)
t.ok(pg.locator('[data-act=srvEndOthers]').count() == 1, 'offers to sign out other devices')
pg.click('[data-act=srvEndOthers]'); pg.wait_for_timeout(1000)
B.reload(); B.wait_for_timeout(1500)
t.ok('Welcome back' in B.inner_text('body'), 'other device is signed out')

# --- offline: keep working, sync when back
pg.evaluate("location.hash='#/todos'"); pg.wait_for_timeout(500)
t.ctx.set_offline(True); pg.wait_for_timeout(300)
pg.evaluate("""mut(()=>{W().todos.unshift({id:'t_offline1',title:'Written offline',status:'todo',priority:'normal',created:now(),updated:now(),assignee:'me',tags:[],notes:'',subtasks:[],comments:[]})},{silent:true})""")
pg.wait_for_timeout(2500)
t.ok(pg.evaluate('Sync.pendingCount()') > 0, 'change is held while offline')
t.shot('71_offline')
# even a reload while offline keeps the unsent change (served from cache)
t.ctx.set_offline(False); pg.wait_for_timeout(300)
t.wait("Sync.pendingCount()===0", timeout=20, label='queued change flushes')
srv = pg.evaluate("fetch('/api/w/'+db.cur+'/snapshot').then(r=>r.json()).then(j=>j.todos.some(x=>x.title==='Written offline'))")
t.ok(srv, 'offline to-do reached the server after reconnecting')

# --- unsent change survives closing the tab
t.ctx.set_offline(True); pg.wait_for_timeout(200)
pg.evaluate("""mut(()=>{W().todos.unshift({id:'t_offline2',title:'Survives reload',status:'todo',priority:'normal',created:now(),updated:now(),assignee:'me',tags:[],notes:'',subtasks:[],comments:[]})},{silent:true})""")
pg.wait_for_timeout(600); pg.evaluate("Sync.persist()")
t.ctx.set_offline(False)
pg.reload(); pg.wait_for_timeout(2500)
t.wait("Sync.pendingCount()===0", timeout=20, label='flush after reload')
srv = pg.evaluate("fetch('/api/w/'+db.cur+'/snapshot').then(r=>r.json()).then(j=>j.todos.some(x=>x.title==='Survives reload'))")
t.ok(srv, 'unsent change survived a reload and then synced')

# --- export
pg.evaluate("location.hash='#/settings/data'"); pg.wait_for_timeout(700)
with pg.expect_download() as dl: pg.click('a:has-text("Export my data")')
path = dl.value.path(); z = zipfile.ZipFile(path); names = z.namelist(); print(names[:8])
t.ok(any(n.endswith('.json') for n in names), 'export zip contains data')
t.ok(not any('secret' in z.read(n).decode('utf8', 'ignore').lower() for n in names if n.endswith('.json')), 'export has no secrets')

# --- sign out, forgot password, reset
pg.evaluate("location.hash='#/settings/security'"); pg.wait_for_timeout(600)
pg.click('[data-act=signOut]'); pg.wait_for_timeout(1500)
t.ok('Welcome back' in t.text(), 'signed out')
pg.click('text=Forgot your password?'); pg.wait_for_timeout(300)
pg.fill('#au_e', email); pg.click('button[type=submit]'); pg.wait_for_timeout(1500); t.shot('72_forgot_sent')
mail = [m for m in jget('/__e2e/outbox') if m['to'] == email and 'reset' in m['subject'].lower()]
t.ok(len(mail) >= 1, 'reset email was produced')
link = re.search(r'(http://localhost:8765/#/reset/[\w\-_]+)', mail[-1]['text']).group(1)
pg.goto(BASE + '/'); pg.goto(link); pg.wait_for_timeout(1200); t.shot('73_reset')
print('RESET PAGE:', pg.url, pg.inner_text('body')[:120].replace(chr(10),' | ')); pg.fill('#au_p', pw3); pg.click('button[type=submit]'); pg.wait_for_timeout(2500); t.shot('74_after_reset')
t.ok(pg.evaluate('SRV.ready') or 'Good' in t.text() or 'Welcome back' in t.text(), 'reset completed: ' + pg.inner_text('body')[:80].replace('\n', ' '))
if 'Welcome back' in t.text():
    pg.fill('#au_e', email); pg.fill('#au_p', pw3); pg.click('button[type=submit]'); pg.wait_for_timeout(2000)
t.ok(pg.evaluate('SRV.ready'), 'signed in with the reset password')
# old password no longer works
c3, C = t.ctx2(); C.goto(BASE + '/?app=1'); C.wait_for_timeout(600)
C.fill('#au_e', email); C.fill('#au_p', pw2); C.click('button[type=submit]'); C.wait_for_timeout(1500)
t.ok('do not match' in C.inner_text('body'), 'old password rejected after reset')

# --- delete the account
pg.evaluate("location.hash='#/settings/data'"); pg.wait_for_timeout(700)
pg.click('[data-act=srvDelAccount]'); pg.wait_for_timeout(400)
pg.fill('#da1', pw3); pg.fill('#da2', 'DELETE'); pg.click('#layer button:has-text("Delete my account")'); pg.wait_for_timeout(2000)
t.ok('deleted' in t.text().lower() or 'Welcome back' in t.text(), 'account deleted, back at sign-in')
pg.fill('#au_e', email); pg.fill('#au_p', pw3); pg.click('button[type=submit]'); pg.wait_for_timeout(1500)
t.ok('Welcome back' in t.text() and not pg.evaluate('SRV.ready'), 'cannot sign in after deletion')
t.done()
