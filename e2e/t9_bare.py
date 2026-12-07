"""A fresh install with NO keys at all: what the person who deploys Aiki sees on day one."""
from lib import *
tag = str(int(time.time()))
t = T(); pg = t.pg
t.open(); t.signup('Dayo Bare', f'dayo{tag}@example.com'); t.onboard('shop')
t.ok(pg.evaluate('SRV.ready') and not pg.evaluate('W().ai.enabled'), 'app works with no AI configured')
# chat falls back to the built-in demo helper, and its messages are saved to the account
pg.evaluate("location.hash='#/chat'"); pg.wait_for_timeout(500)
t.ok('Demo helper' in t.text(), 'chat says it is the demo helper')
pg.fill('#cmp', 'add a to-do: call the bank'); pg.press('#cmp', 'Enter')
t.wait("Object.keys(RUN).length===0&&W().chats.length>0&&W().chats[0].msgs.length>=2", timeout=20, label='demo reply')
t.wait("Sync.pendingCount()===0", timeout=15, label='sync flush')
srv = pg.evaluate("fetch('/api/w/'+db.cur+'/snapshot').then(r=>r.json()).then(j=>({chats:j.chats.length,msgs:j.chats[0].msgs.length,todo:j.todos.some(x=>/call the bank/i.test(x.title))}))")
t.ok(srv['chats'] == 1 and srv['msgs'] >= 2 and srv['todo'], 'demo chat and its to-do were saved on the server: ' + str(srv))
pg.reload(); pg.wait_for_timeout(1500)
t.ok(pg.evaluate('W().chats[0].msgs.length') >= 2, 'conversation is still there after reload')
# honest empty states
pg.evaluate("location.hash='#/apps'"); pg.wait_for_timeout(500)
t.ok('not connected to this server yet' in t.text(), 'Apps explains Google is not set up')
pg.evaluate("location.hash='#/settings/billing'"); pg.wait_for_timeout(1200)
t.ok('Payments are not set up' in t.text(), 'Billing explains payments are not set up')
pg.evaluate("location.hash='#/settings/developer'"); pg.wait_for_timeout(600); t.shot('90_bare_ai')
t.ok('The AI helper is off' in t.text(), 'AI settings say the helper is off')
# a workspace can add its own key (saved encrypted; shown only as "a key is saved")
pg.fill('#dv_k', 'sk-ant-api03-test-key-1234567890'); pg.press('#dv_k', 'Tab'); pg.wait_for_timeout(1500)
t.ok(pg.evaluate('W().ai.enabled') and pg.evaluate('W().ai.ownKey'), 'adding a key turns the AI helper on')
t.ok('sk-ant-api03' not in pg.evaluate('JSON.stringify(db)') and 'sk-ant-api03' not in pg.evaluate("fetch('/api/w/'+db.cur+'/snapshot').then(r=>r.text())"), 'the key is never sent back to the browser')
t.done()
