import json
from playwright.sync_api import sync_playwright
import os
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL='file://'+ROOT+'/dist/aiki.html'
SH=ROOT+'/test/shots/'
os.makedirs(SH,exist_ok=True)
class T:
    def __init__(s,vw=1280,vh=800,mobile=False):
        s.p=sync_playwright().start()
        s.b=s.p.chromium.launch(executable_path=os.environ.get('CHROME') or None,args=['--no-sandbox'])
        kw=dict(viewport={'width':vw,'height':vh},accept_downloads=True)
        if mobile: kw.update(is_mobile=True,has_touch=True,device_scale_factor=2)
        s.ctx=s.b.new_context(**kw); s.pg=s.ctx.new_page(); s.errs=[]; s.fails=[]
        s.pg.on('pageerror',lambda e:s.errs.append('PAGEERROR '+str(e)))
        s.pg.on('console',lambda m:s.errs.append('CONSOLE '+m.type+' '+m.text) if m.type in('error','warning') else None)
    def open(s): s.pg.goto(URL); s.pg.wait_for_timeout(300)
    def onboard(s,name='Ibrahim Umar',tpl='shop',todos=True):
        pg=s.pg; pg.fill('#ob_n',name); pg.click('text=Continue'); pg.click(f'button[data-v={tpl}]'); pg.click('text=Continue'); pg.click('text=Open my workspace'); pg.wait_for_timeout(400)
        if todos: s.some_todos()
    def some_todos(s):
        # Aiki adds no to-dos of its own, so the tests that need a few to work with make them, as a person would
        s.pg.evaluate("""mut(()=>{const ws=W();
          addTodo({title:'Chase the three unpaid invoices',desc:'Send a polite reminder to each customer.',priority:'high',due:addDays(1),assignee:{type:'helper',id:'aiki'}},ws);
          addTodo({title:'Reply to supplier about the delivery date',priority:'urgent',due:dkey(),assignee:ME()},ws);
          addTodo({title:'Count stock and list what to reorder',priority:'medium',due:addDays(3),assignee:ME()},ws);
          addTodo({title:"Plan next week's shifts",priority:'medium',due:addDays(4),status:'progress'},ws);
          addTodo({title:'Update shelf price labels',priority:'low',status:'done'},ws)},{silent:true});renderCurrent(true)"""); s.pg.wait_for_timeout(200)
    def state(s): return s.pg.evaluate('JSON.parse(localStorage.getItem("aiki.v1"))')
    def ws(s): d=s.state(); return d['ws'][d['cur']]
    def idle(s): s.pg.wait_for_function('Object.keys(RUN).length===0',timeout=15000); s.pg.wait_for_timeout(120)
    def chat(s,msg):
        pg=s.pg; pg.fill('#cmp',msg); pg.press('#cmp','Enter'); pg.wait_for_timeout(150); s.idle()
    def last_helper(s): return s.pg.evaluate("(()=>{const m=document.querySelectorAll('.ak-msg--helper');return m.length?m[m.length-1].innerText:''})()")
    def ok(s,cond,label):
        print(('PASS ' if cond else 'FAIL ')+label); 
        if not cond: s.fails.append(label)
    def shot(s,n): s.pg.screenshot(path=SH+n+'.png')
    def done(s):
        print('JS ERRORS:',s.errs if s.errs else 'none'); print('FAILS:',s.fails if s.fails else 'none'); s.b.close(); s.p.stop()
