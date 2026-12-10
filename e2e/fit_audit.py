"""Screen-fit audit: opens every page at phone, tablet, laptop and wide-desktop sizes (touch and mouse) and reports anything that
overflows the screen, is cut off at the edge, is too small to tap, or makes iPhones zoom in when a field is focused.
Run against a running e2e server:  CHROME=... python3 fit_audit.py [quick]      Exit code 1 when something is found."""
import os, sys, json, time
from lib import *
from playwright.sync_api import sync_playwright

QUICK = 'quick' in sys.argv
DEVICES = [  # name, width, height, touch
    ('phone-320', 320, 568, True), ('iphone-se', 375, 667, True), ('android-360', 360, 740, True), ('iphone-14-pro-max', 430, 932, True),
    ('phone-landscape', 844, 390, True), ('ipad-portrait', 768, 1024, True), ('ipad-landscape', 1024, 768, True),
    ('laptop-1366', 1366, 768, False), ('desktop-1920', 1920, 1080, False), ('ultrawide-2560', 2560, 1080, False),
]
if QUICK:
    DEVICES = [d for d in DEVICES if d[0] in ('phone-320', 'iphone-14-pro-max', 'ipad-portrait', 'laptop-1366')]
PUBLIC = ['/', '/about', '/privacy', '/terms']
APP = ['today', 'chat', 'todos', 'files', 'inbox', 'routines', 'helpers', 'abilities', 'apps', 'spaces', 'settings/profile', 'settings/appearance',
       'scores', 'policies', 'polls', 'docs', 'settings/workspace', 'settings/members', 'settings/billing', 'settings/notifications', 'settings/security', 'settings/data', 'settings/developer', 'settings/about']

PROBE = r"""(()=>{
 const vw=innerWidth, out=[], small=[], zoom=[], clipped=[];
 const pageSW=document.documentElement.scrollWidth;
 const contained=el=>{for(let p=el.parentElement;p&&p!==document.documentElement;p=p.parentElement){const o=getComputedStyle(p).overflowX;if(o==='auto'||o==='scroll'||o==='hidden'||o==='clip')return true}return false};
 const label=el=>el.tagName.toLowerCase()+(el.id?'#'+el.id:'')+(el.className&&typeof el.className==='string'?'.'+el.className.trim().split(/\s+/).slice(0,2).join('.'):'')+' "'+(el.innerText||el.getAttribute('aria-label')||'').trim().slice(0,28).replace(/\n/g,' ')+'"';
 for(const el of document.querySelectorAll('body *')){
   const cs=getComputedStyle(el); if(cs.display==='none'||cs.visibility==='hidden'||cs.opacity==='0'||el.matches('.skip'))continue;
   const sw=el.matches('.ak-switch,a.ak-chip'); // these keep a bigger invisible tap area
   const r=el.getBoundingClientRect(); if(r.width<1||r.height<1)continue;
   if((cs.overflowX==='hidden'||cs.overflowX==='clip')&&cs.textOverflow!=='ellipsis'&&el.scrollWidth>el.clientWidth+2&&el.clientWidth>0&&!el.matches('.ak-board,.board-wrap,svg,.skip,.sr,input,textarea,select,[class*="clip"]'))clipped.push(label(el)+' content '+el.scrollWidth+'px in '+el.clientWidth+'px');
   if((r.right>vw+1||r.left<-1)&&!contained(el)&&cs.position!=='fixed')out.push(label(el)+' ['+Math.round(r.left)+'..'+Math.round(r.right)+']');
   if(el.matches('a[href],button,[role=button],input:not([type=hidden]),select,textarea,summary')&&r.right>0&&r.left<vw&&r.bottom>0&&r.top<innerHeight){
     if((r.height<40||r.width<40)&&!sw){ if(!(el.matches('input[type=checkbox],input[type=radio]')&&el.closest('label')) && !(el.tagName==='A'&&cs.display==='inline'&&el.closest('p,li,.ak-help,footer,small')))small.push(label(el)+' '+Math.round(r.width)+'x'+Math.round(r.height)) }
     if(el.matches('input:not([type=checkbox]):not([type=radio]):not([type=file]),select,textarea')&&parseFloat(cs.fontSize)<16)zoom.push(label(el)+' '+cs.fontSize)}
 }
 return {clipped:[...new Set(clipped)].slice(0,4),over:pageSW>vw+1?pageSW-vw:0,out:[...new Set(out)].slice(0,5),small:[...new Set(small)].slice(0,6),smallN:small.length,zoom:[...new Set(zoom)].slice(0,4)}})()"""

problems = []


def check(label, pg, touch, vw):
    pg.wait_for_timeout(350)
    r = pg.evaluate(PROBE)
    bad = []
    if r['over']: bad.append(f"page is {r['over']}px wider than the screen")
    if r['out']: bad.append('cut off at the edge: ' + '; '.join(r['out']))
    if r['clipped']: bad.append('content cut off inside its box: ' + '; '.join(r['clipped']))
    if touch and r['small']: bad.append(f"{r['smallN']} tap targets under 40px: " + '; '.join(r['small']))
    if touch and vw < 1000 and r['zoom']: bad.append('fields under 16px (iPhone zooms in): ' + '; '.join(r['zoom']))
    if bad:
        problems.append((label, bad)); print('FIT  ' + label); [print('       - ' + b) for b in bad]
    else:
        print('ok   ' + label)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get('CHROME') or None, args=['--no-sandbox'])
    # one account, created once; every device reuses its sign-in
    c0 = b.new_context(viewport={'width': 1280, 'height': 800}); pg0 = c0.new_page()
    tag = str(int(time.time()))
    pg0.goto(BASE + '/?app=1'); pg0.wait_for_timeout(600)
    if pg0.locator('text=Create an account').count(): pg0.click('text=Create an account')
    pg0.fill('#au_n', 'Fit Audit'); pg0.fill('#au_e', f'fit{tag}@example.com'); pg0.fill('#au_p', 'correct horse 42'); pg0.click('button[type=submit]'); pg0.wait_for_timeout(900)
    pg0.click('button[data-v=shop]'); pg0.click('text=Continue'); pg0.click('text=Open my workspace'); pg0.wait_for_timeout(1200)
    state = c0.storage_state(); c0.close()
    for name, w, h, touch in DEVICES:
        kw = dict(viewport={'width': w, 'height': h})
        if touch: kw.update(is_mobile=True, has_touch=True, device_scale_factor=2)
        # signed out: public pages and the sign-in screen
        c = b.new_context(**kw); pg = c.new_page()
        for path in PUBLIC:
            pg.goto(BASE + path); check(f'{name} {path}', pg, touch, w)
        pg.goto(BASE + '/?app=1'); check(f'{name} sign-in', pg, touch, w)
        if pg.locator('text=Create an account').count():
            pg.click('text=Create an account'); check(f'{name} sign-up', pg, touch, w)
        c.close()
        # signed in: every screen
        c = b.new_context(storage_state=state, **kw); pg = c.new_page()
        pg.goto(BASE + '/?app=1#/today'); pg.wait_for_timeout(1500)
        for r in APP:
            pg.evaluate(f"location.hash='#/{r}'"); check(f'{name} #{r}', pg, touch, w)
        pg.evaluate("location.hash='#/todos'"); pg.wait_for_timeout(300)
        pg.evaluate("A.newTodo()"); check(f'{name} new to-do dialog', pg, touch, w); pg.keyboard.press('Escape')
        # team work: a policy card, the add-policy dialog, a to-do panel with files and the review dialog
        pg.evaluate("location.hash='#/policies'"); pg.wait_for_timeout(300)
        pg.evaluate("W().policies=[{id:'p_fit',title:'Staff code of conduct and how we handle customer money',desc:'Read the whole document before you agree.',fileId:'f_none',due:'2031-01-31',by:'x',ver:2,at:Date.now()}];W().policyAcks={p_fit:{ver:2,mine:null,agreed:[],missing:['x']}};rerender()")
        check(f'{name} policy card', pg, touch, w)
        pg.evaluate("A.newPolicy()"); check(f'{name} add policy dialog', pg, touch, w); pg.keyboard.press('Escape')
        pg.evaluate("W().policies=[];W().policyAcks={};rerender()")
        # polls: an open poll with results and a long option, a multiple-choice one, the dialogs; documents: a long title and file name, versions
        pg.evaluate("location.hash='#/polls'"); pg.wait_for_timeout(300)
        pg.evaluate("W().polls=[{id:'q_fit1',title:'Which of these long-winded options should the whole team vote for at the next quarterly planning meeting?',desc:'Pick the one you can live with.',options:[{id:'a',text:'The first option has a really quite long description that has to wrap'},{id:'b',text:'Short'},{id:'c',text:'Supercalifragilisticexpialidocious_without_any_spaces_at_all_for_wrapping'}],multi:false,anon:false,closed:false,closes:'2031-01-31',by:'x',at:Date.now()},{id:'q_fit2',title:'Days',desc:'',options:[{id:'a',text:'Mon'},{id:'b',text:'Tue'}],multi:true,anon:true,closed:false,closes:null,by:'me',at:Date.now()}];W().pollVotes={q_fit1:{total:7,mine:['a'],open:true,counts:{a:4,b:2,c:1},who:{a:['me'],b:[],c:[]}},q_fit2:{total:0,mine:[],open:true,counts:{a:0,b:0}}};rerender()")
        check(f'{name} polls list', pg, touch, w)
        pg.evaluate("A.newPoll()"); check(f'{name} new poll dialog', pg, touch, w); pg.keyboard.press('Escape')
        pg.evaluate("W().polls=[];W().pollVotes={};rerender()")
        pg.evaluate("location.hash='#/docs'"); pg.wait_for_timeout(300)
        pg.evaluate("W().files.push({id:'f_fitd',name:'Payments-app-product-requirements-document-final-final-v7.docx',kind:'doc',size:2048000,by:'me',at:Date.now(),doc:true,text:''});W().docs=[{id:'g_fit',title:'Product requirements document for the new payments application',desc:'Scope, goals and what we are not building in the first release of the app.',group:'Payments application and checkout',fileId:'f_fitd',by:'x',ver:3,at:Date.now(),upAt:Date.now(),upBy:'x',history:[{fileId:'f_fitd',ver:1,at:Date.now(),by:'x',name:'old.docx'},{fileId:'f_fitd',ver:2,at:Date.now(),by:'x',name:'old2.docx'}]}];rerender()")
        check(f'{name} documents list', pg, touch, w)
        pg.evaluate("A.addLibDoc()"); check(f'{name} add document dialog', pg, touch, w); pg.keyboard.press('Escape')
        pg.evaluate("A.docHistory({dataset:{id:'g_fit'}})"); check(f'{name} document versions', pg, touch, w); pg.keyboard.press('Escape')
        pg.evaluate("W().docs=[];W().files=W().files.filter(f=>!f.doc);rerender()")
        # Google Drive with files you choose: the list (long names, two kinds of viewer), the reconnect notice, and the picker's way-out card
        pg.evaluate("location.hash='#/apps'"); pg.wait_for_timeout(300)
        pg.evaluate("LIVE_APPS.add('gdrive');W().apps.gdrive={state:'on',at:Date.now(),scope:'personal',account:'someone.with.a.long.address@example.com',live:true,access:'picked',mine:true,files:[{id:'f1',name:'Product requirements document for the new payments application v7 final',mime:'application/vnd.google-apps.document',at:Date.now()},{id:'f2',name:'Budget_2027_with_a_very_long_name_that_has_no_spaces_at_all_to_wrap.csv',mime:'text/csv',at:Date.now()}]};rerender()")
        check(f'{name} drive files list', pg, touch, w)
        pg.evaluate("W().apps.gdrive.mine=false;rerender()"); check(f'{name} drive files list (not mine)', pg, touch, w)
        pg.evaluate("W().apps.gdrive.access='off';W().apps.gdrive.mine=true;rerender()"); check(f'{name} drive reconnect notice', pg, touch, w)
        pg.evaluate("openDrivePicker();document.querySelector('.dpick-stuck').hidden=false"); pg.wait_for_timeout(200); check(f'{name} drive picker frame, stuck card', pg, touch, w)
        pg.evaluate("document.querySelector('.dpick-stuck button').click()"); pg.evaluate("delete W().apps.gdrive;rerender()")
        pg.evaluate("location.hash='#/todos'"); pg.wait_for_timeout(300)
        pg.evaluate("(()=>{const t=W().todos[0];t.assignedBy={type:'person',id:'x'};t.assignee={type:'person',id:'me'};t.status='progress';W().files.push({id:'f_fit1',name:'quarterly-sales-report-final-version-2.xlsx',kind:'sheet',size:20480,by:'me',at:Date.now(),todo:t.id,text:''});showTodo(t.id)})()")
        pg.wait_for_timeout(500); check(f'{name} to-do panel with files', pg, touch, w)
        pg.evaluate("(()=>{const t=W().todos[0];t.assignedBy={type:'person',id:'me'};t.assignee={type:'person',id:'me'};t.status='review';openReview(t.id)})()")
        pg.wait_for_timeout(300); check(f'{name} review dialog', pg, touch, w); pg.keyboard.press('Escape'); pg.evaluate("closeDrawer()")
        if w < 768:
            pg.evaluate("A.moreSheet()"); check(f'{name} More menu', pg, touch, w); pg.keyboard.press('Escape')
        pg.evaluate("openPalette()"); check(f'{name} search', pg, touch, w); pg.keyboard.press('Escape')
        pg.evaluate("document.documentElement.dataset.theme='dark'"); pg.evaluate("location.hash='#/today'"); check(f'{name} today (dark)', pg, touch, w)
        c.close()
    b.close()

print('\n%d screens with problems' % len(problems))
sys.exit(1 if problems else 0)
