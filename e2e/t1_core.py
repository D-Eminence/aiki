from lib import *
import sys
tag = str(int(time.time()))
email = f'amina{tag}@example.com'
t = T(); pg = t.pg
t.errs_ignore = ('401',)
t.open(); t.signup('Amina Bello', email); t.onboard('shop')
t.ok('#/today' in pg.url and 'Good' in t.text(), 'signed up and landed on Today')

# reload keeps the session and the data
pg.reload(); pg.wait_for_timeout(1200)
t.ok('Good' in t.text() and pg.evaluate('SRV.ready'), 'reload keeps you signed in')
n0 = pg.evaluate('W().todos.length')

# chat: helper adds a to-do through the real server and fake Claude
pg.evaluate("location.hash='#/chat'"); pg.wait_for_timeout(500)
pg.fill('#cmp', 'Please add a to-do to call the supplier'); pg.press('#cmp', 'Enter')
pg.wait_for_timeout(250); t.shot('10_chat_working')
t.wait("(()=>{const m=document.querySelectorAll('.ak-msg--helper');return m.length>0&&/All done/.test(m[m.length-1].innerText)})()")
t.shot('11_chat_done')
t.ok('Call the supplier about rice' in pg.evaluate('JSON.stringify(W().todos)'), 'helper-created to-do reached the browser')
key = pg.evaluate("W().todos.find(x=>x.title==='Call the supplier about rice').key")
t.ok(bool(key) and key.startswith('AK-'), 'to-do got a server key ' + str(key))
t.ok(pg.evaluate('W().todos.length') == n0 + 1, 'exactly one new to-do')

# the conversation survives a reload
pg.reload(); pg.wait_for_timeout(1200)
t.ok('All done' in pg.evaluate('JSON.stringify(W().chats.map(c=>c.msgs))'), 'chat history comes back from the server')
print(pg.url)
t.done()
