from lib import *
tag = str(int(time.time())); email = f'chidi{tag}@example.com'
t = T(); pg = t.pg
open('/tmp/stock.csv','w').write('item,qty\nrice,10\nbeans,4\n')
open('/tmp/notes.txt','w').write('hello from a file')
t.open(); t.signup('Chidi Obi', email); t.onboard('shop')
pg.evaluate("location.hash='#/files'"); pg.wait_for_timeout(500)
n0 = pg.evaluate('W().files.length')
pg.set_input_files('#fileinp', ['/tmp/stock.csv', '/tmp/notes.txt']); pg.wait_for_timeout(1500)
t.ok(pg.evaluate('W().files.length') == n0 + 2, 'two files uploaded')
srv = pg.evaluate("fetch('/api/w/'+db.cur+'/snapshot').then(r=>r.json()).then(j=>j.files.map(f=>f.name+':'+f.size))")
t.ok(any(x.startswith('stock.csv:') for x in srv), 'server has stock.csv: ' + str(srv))
# the stored bytes come back
body = pg.evaluate("(async()=>{const f=W().files.find(x=>x.name==='notes.txt');const r=await fetch('/api/w/'+db.cur+'/files/'+f.id+'/content');return r.text()})()")
t.ok(body == 'hello from a file', 'content downloads intact')
# new document, edit, save, reload
pg.click('[data-act=newDoc]'); pg.wait_for_timeout(300); pg.fill('#nd1', 'Plan'); pg.click('button:has-text("Create")'); pg.wait_for_timeout(1200)
t.shot('30_doc_editor'); print(pg.url)
ta = pg.locator('textarea').first
ta.fill('Order rice\nCall Tunde'); pg.wait_for_timeout(2500)
t.ok(pg.evaluate("W().files.find(f=>f.name==='Plan.txt')?.edited")  is not None, 'doc exists locally')
fid = pg.evaluate("W().files.find(f=>f.name==='Plan.txt').id")
txt = pg.evaluate(f"fetch('/api/w/'+db.cur+'/files/{fid}/content').then(r=>r.text())")
t.ok(txt == 'Order rice\nCall Tunde', 'edited text saved on the server: ' + repr(txt))
pg.reload(); pg.wait_for_timeout(1500)
pg.evaluate(f"location.hash='#/files/open/{fid}'"); pg.wait_for_timeout(1200)
t.ok('Order rice' in pg.locator('textarea').first.input_value(), 'editor loads the saved text after reload')
# helper reads the CSV through the server
pg.evaluate("location.hash='#/chat'"); pg.wait_for_timeout(300)
pg.evaluate("location.hash='#/files'"); pg.wait_for_timeout(300)
# delete a file
fid2 = pg.evaluate("W().files.find(f=>f.name==='notes.txt').id")
pg.evaluate(f"(async()=>{{mut(()=>{{const i=W().files.findIndex(f=>f.id==='{fid2}');W().files.splice(i,1)}});}})()")
pg.wait_for_timeout(1800)
srv = pg.evaluate("fetch('/api/w/'+db.cur+'/snapshot').then(r=>r.json()).then(j=>j.files.map(f=>f.name))")
t.ok('notes.txt' not in srv, 'delete reaches the server: ' + str(srv))
t.done()
