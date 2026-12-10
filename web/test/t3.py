import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
import os
TD=os.path.dirname(os.path.abspath(__file__))
from lib import *
t=T(); t.open(); t.onboard(); pg=t.pg
# ---- TODOS
pg.evaluate('location.hash="#/todos"'); pg.wait_for_timeout(300)
cols=pg.eval_on_selector_all('.ak-col','els=>els.map(e=>e.dataset.col)'); t.ok(cols==['todo','progress','review','done'],'board columns '+str(cols))
card=pg.locator('.ak-task',has_text='Count stock'); col=pg.locator('.ak-col[data-col=progress]')
card.drag_to(col); pg.wait_for_timeout(300)
w=t.ws(); x=[a for a in w['todos'] if 'Count stock' in a['title']][0]; t.ok(x['status']=='progress','drag-drop moved card to In progress: '+x['status'])
t.ok(pg.query_selector('.toast') is not None and 'Undo' in pg.inner_text('#toasts'),'undo toast')
pg.click('#toasts button'); pg.wait_for_timeout(200)
x=[a for a in t.ws()['todos'] if 'Count stock' in a['title']][0]; t.ok(x['status']=='todo','undo restored')
# open drawer
pg.click('.ak-task:has-text("Count stock")'); pg.wait_for_timeout(300); t.ok(pg.query_selector('.drawer') is not None,'drawer opens'); t.shot('drawer')
pg.select_option('#dt_pri','urgent'); pg.wait_for_timeout(200)
x=[a for a in t.ws()['todos'] if 'Count stock' in a['title']][0]; t.ok(x['priority']=='urgent','drawer priority change saved')
pg.fill('#dt_cmt','Counted half already'); pg.click('[data-act=tdComment]'); pg.wait_for_timeout(200)
x=[a for a in t.ws()['todos'] if 'Count stock' in a['title']][0]; t.ok(len(x['comments'])==1 and 'Counted half' in pg.inner_text('.drawer'),'comment added')
pg.fill('#dt_title','Count stock and reorder'); pg.press('#dt_title','Tab'); pg.wait_for_timeout(200)
x=[a for a in t.ws()['todos'] if a['key']==x['key']][0]; t.ok(x['title']=='Count stock and reorder','title edited')
pg.select_option('#dt_who','helper:aiki'); pg.wait_for_timeout(200); x=[a for a in t.ws()['todos'] if a['key']==x['key']][0]; t.ok(x['assignee']=={'type':'helper','id':'aiki'},'assigned to helper')
pg.click('[data-act=tdDone]'); pg.wait_for_timeout(300); x=[a for a in t.ws()['todos'] if a['key']==x['key']][0]; t.ok(x['status']=='done','mark done')
pg.keyboard.press('Escape'); pg.wait_for_timeout(200); t.ok(pg.query_selector('.drawer') is None,'Esc closes drawer')
# new todo
pg.click('.page .pagehead [data-act=newTodo]'); pg.wait_for_timeout(200); pg.fill('#nt1','Order more bags'); pg.select_option('#nt3','high'); pg.click('.ak-dialog >> text=Add to-do'); pg.wait_for_timeout(300)
t.ok(any(a['title']=='Order more bags' and a['priority']=='high' for a in t.ws()['todos']),'new todo via dialog')
# empty title validation
pg.click('.page .pagehead [data-act=newTodo]'); pg.click('.ak-dialog >> text=Add to-do'); pg.wait_for_timeout(150); t.ok(pg.query_selector('.ak-dialog') is not None,'empty title blocked'); pg.keyboard.press('Escape')
# list view + search + filters
pg.click('[data-act=todoView][data-v=list]'); pg.wait_for_timeout(200); t.ok(pg.query_selector('.lrow')!=None,'list view'); t.shot('todos_list')
pg.fill('#tq','supplier'); pg.wait_for_timeout(200); n=pg.locator('.lrow[data-act=openTodo]').count(); t.ok(n==1,'search filters list: '+str(n))
pg.fill('#tq',''); pg.wait_for_timeout(100)
pg.click('[data-act=toggleDone] >> nth=0'); pg.wait_for_timeout(200)
# today stat link filter
pg.evaluate('location.hash="#/todos?f=late"'); pg.wait_for_timeout(250); t.ok('late' in pg.inner_text('.toolbar').lower(),'late filter chip')
# ---- FILES
pg.evaluate('location.hash="#/files"'); pg.wait_for_timeout(300)
pg.set_input_files('#fileinp',[TD+'/stock.csv',TD+'/pic.png',TD+'/notes.txt']); pg.wait_for_timeout(600)
names=[f['name'] for f in t.ws()['files']]; t.ok(all(n in names for n in ['stock.csv','pic.png','notes.txt']),'3 files uploaded '+str(names))
pg.wait_for_timeout(300); t.ok(pg.query_selector('.ak-filetile [data-thumb] img') is not None,'image thumbnail rendered'); t.shot('files_after')
pg.click('.tile-main[aria-label="Open stock.csv"]'); pg.wait_for_timeout(300); t.ok('Rice' in pg.inner_text('.csv-wrap'),'csv table preview'); t.shot('csv_open')
pg.click('[data-act=csvRaw]'); pg.wait_for_timeout(200); v=pg.input_value('#fed'); t.ok('Beans,5,2000' in v,'csv raw text editor')
pg.fill('#fed',v+'Sugar,3,1800\n'); pg.wait_for_timeout(900); t.ok('Sugar' in [f for f in t.ws()['files'] if f['name']=='stock.csv'][0]['text'],'edit autosaved')
with pg.expect_download() as d: pg.click('[data-act=fileDownload]')
dl=d.value; t.ok(dl.suggested_filename=='stock.csv','download filename'); import os; dl.save_as('/tmp/stock_dl.csv'); t.ok('Sugar,3,1800' in open('/tmp/stock_dl.csv',encoding='utf-8-sig').read(),'download content has edit')
pg.evaluate('location.hash="#/files"'); pg.wait_for_timeout(200); pg.click('.tile-main[aria-label="Open pic.png"]'); pg.wait_for_timeout(500); t.ok(pg.eval_on_selector('#fimg','i=>i.naturalWidth')==240,'image preview loaded from IndexedDB')
pg.evaluate('location.hash="#/files"'); pg.wait_for_timeout(200)
pg.click('[data-act=newFolder]'); pg.fill('#nf1','Invoices'); pg.click('.ak-dialog >> text=Create folder'); pg.wait_for_timeout(200); t.ok(any(f['name']=='Invoices' for f in t.ws()['folders']),'folder created')
pg.click('[data-act=newDoc]'); pg.fill('#nd1','Plan'); pg.click('.ak-dialog >> text=Create'); pg.wait_for_timeout(300); t.ok('Plan.txt' in [f['name'] for f in t.ws()['files']] and pg.query_selector('#fed') is not None,'new doc opens editor')
pg.fill('#fed','Line one'); pg.wait_for_timeout(800)
# helper reads uploaded csv
pg.evaluate('location.hash="#/chat"'); pg.wait_for_timeout(250); t.chat('Analyse stock.csv'); lh=t.last_helper(); t.ok('4 rows' in lh and 'Qty' in lh,'helper reads uploaded csv: '+lh.replace('\n',' ')[:160])
t.chat('Summarise notes.txt'); lh=t.last_helper(); t.ok('words' in lh,'helper reads uploaded txt')
# file delete
pg.evaluate('location.hash="#/files"'); pg.wait_for_timeout(250); pg.click('[data-act=fileMenu][data-id] >> nth=0'); pg.wait_for_timeout(100); pg.click('.pop >> text=Delete'); pg.click('.ak-dialog >> text=Delete file'); pg.wait_for_timeout(200)
t.done()
