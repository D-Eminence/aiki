from lib import *
tag = str(int(time.time()))
t = T(); pg = t.pg
t.open(); t.signup('Femi Ade', f'femi{tag}@example.com'); t.onboard('shop')
n0 = pg.evaluate('W().routines.length')
pg.evaluate("location.hash='#/chat'"); pg.wait_for_timeout(400)
pg.fill('#cmp', 'Set up a routine for my mornings'); pg.press('#cmp', 'Enter')
t.wait("W().routines.some(r=>r.name==='Morning brief')", label='routine created by helper', timeout=15)
r = pg.evaluate("W().routines.find(x=>x.name==='Morning brief')")
t.ok(r['time'] == '08:00' and r['freq'] in ('daily',) , 'routine saved with its schedule: ' + str({k: r.get(k) for k in ('freq','time','on')}))
t.ok(bool(r.get('next')), 'server computed the next run time: ' + str(r.get('next')))
# run it now from the Routines screen
pg.evaluate("location.hash='#/routines'"); pg.wait_for_timeout(700); t.shot('60_routines')
inbox0 = pg.evaluate('W().inbox.length')
pg.evaluate(f"(()=>{{const b=document.querySelector('[data-act=rtRun][data-id=\"{r['id']}\"]');b&&b.click()}})()")
t.wait(f"W().inbox.length>{inbox0}", timeout=20, label='routine result lands in Inbox')
last = pg.evaluate("W().inbox[0]")
t.ok('open to-dos' in json.dumps(last).lower(), 'inbox item carries the routine result')
t.ok(pg.evaluate(f"W().routines.find(x=>x.id==='{r['id']}').runs.length") >= 1, 'run counter increased (server-owned)')
# the toggle saves
pg.evaluate(f"(()=>{{document.querySelector('[data-act=rtToggle][data-id=\"{r['id']}\"]').click()}})()"); pg.wait_for_timeout(1500)
srv = pg.evaluate(f"fetch('/api/w/'+db.cur+'/snapshot').then(r=>r.json()).then(j=>j.routines.find(x=>x.id==='{r['id']}').on)")
t.ok(srv is False, 'pausing a routine reaches the server')
# plan limit: free allows 3 routines
pg.evaluate("location.hash='#/chat'"); pg.wait_for_timeout(300)
pg.evaluate("location.hash='#/routines'"); pg.wait_for_timeout(300)
t.done()
