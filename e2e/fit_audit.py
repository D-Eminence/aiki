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
for a in sys.argv:
    if a.startswith('only='): DEVICES = [d for d in DEVICES if d[0] in a[5:].split(',')]
PUBLIC = ['/', '/about', '/privacy', '/terms']
APP = ['today', 'chat', 'todos', 'files', 'inbox', 'routines', 'helpers', 'abilities', 'apps', 'spaces', 'settings/profile', 'settings/appearance',
       'talk', 'calls', 'members', 'members/scores', 'policies', 'polls', 'docs', 'settings/workspace', 'settings/members', 'settings/billing', 'settings/notifications', 'settings/security', 'settings/data', 'settings/developer', 'settings/about']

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
     if((r.height<40||r.width<40)&&!sw){ if(!(el.matches('input[type=checkbox],input[type=radio]')&&el.closest('label')) && !(el.tagName==='A'&&cs.display==='inline'&&el.closest('p,li,.ak-help,footer,small,.tk-text,.cl-msg,.cl-note')))small.push(label(el)+' '+Math.round(r.width)+'x'+Math.round(r.height)) }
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


# Date and time fields in dialogs: each must sit inside the part of the sheet you can see (after the sheet has done its own scrolling, when
# the field is asked to show, or after scrolling to it), show its whole text, and be tall enough to tap.
DATES = r"""(()=>{const bad=[];for(const f of document.querySelectorAll('.overlay input[type=date],.overlay input[type=time],.overlay input[type=datetime-local]')){
  if(!f.getClientRects().length)continue;
  const body=f.closest('.dlg-body')||f.closest('.ak-dialog'),id=f.id||f.name;
  f.scrollIntoView({block:'nearest'});const b=f.getBoundingClientRect(),d=body.getBoundingClientRect();
  if(b.top<d.top-1||b.bottom>d.bottom+1||b.left<0||b.right>innerWidth)bad.push(id+' is outside the sheet or the screen ['+[b.left,b.top,b.right,b.bottom].map(Math.round)+']');
  if(f.scrollWidth>f.clientWidth+1)bad.push(id+' text is cut off inside its box ('+f.scrollWidth+'px in '+f.clientWidth+'px)');
  if(b.height<40)bad.push(id+' is only '+Math.round(b.height)+'px tall')}
 return bad})()"""
ON_SCREEN = r"""(()=>{const f=document.querySelector('#cld2');if(!f||!f.getClientRects().length)return 'the date field is not shown';
  const d=f.closest('.dlg-body').getBoundingClientRect(),b=f.getBoundingClientRect();
  return (b.top>=d.top-1&&b.bottom<=d.bottom+1)?'':'the date field is below the visible part of the sheet ['+Math.round(b.top)+'..'+Math.round(b.bottom)+' of '+Math.round(d.top)+'..'+Math.round(d.bottom)+']'})()"""


def dates_fit(label, pg, shown_without_scrolling=False):
    bad = []
    if shown_without_scrolling:
        x = pg.evaluate(ON_SCREEN)
        if x: bad.append(x)
    bad += pg.evaluate(DATES)
    if bad:
        problems.append((label, bad)); print('FIT  ' + label); [print('       - ' + x) for x in bad]
    else:
        print('ok   ' + label)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get('CHROME') or None, args=['--no-sandbox', '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', '--allow-loopback-in-peer-connection'])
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
        # Aiki adds no to-dos of its own, so make a few as a person would, so the list, the Today page and the to-do panels have something to show
        pg.evaluate("""(()=>{if(W().todos.length)return;mut(()=>{const ws=W();
          addTodo({title:'Reply to supplier about the delivery date',priority:'urgent',due:dkey(),assignee:ME()},ws);
          addTodo({title:'Count stock and list what to reorder',priority:'medium',due:addDays(3),assignee:ME()},ws);
          addTodo({title:"Plan next week's shifts",priority:'medium',due:addDays(4),status:'progress'},ws)},{silent:true});renderCurrent(true)})()"""); pg.wait_for_timeout(500)
        for r in APP:
            pg.evaluate(f"location.hash='#/{r}'"); check(f'{name} #{r}', pg, touch, w)
        pg.evaluate("location.hash='#/todos'"); pg.wait_for_timeout(300)
        pg.evaluate("A.newTodo()"); check(f'{name} new to-do dialog', pg, touch, w); dates_fit(f'{name} new to-do due date', pg); pg.keyboard.press('Escape')
        # team work: a policy card, the add-policy dialog, a to-do panel with files and the review dialog
        pg.evaluate("location.hash='#/policies'"); pg.wait_for_timeout(300)
        pg.evaluate("W().policies=[{id:'p_fit',title:'Staff code of conduct and how we handle customer money',desc:'Read the whole document before you agree.',fileId:'f_none',due:'2031-01-31',by:'x',ver:2,at:Date.now()}];W().policyAcks={p_fit:{ver:2,mine:null,agreed:[],missing:['x']}};rerender()")
        check(f'{name} policy card', pg, touch, w)
        pg.evaluate("A.newPolicy()"); check(f'{name} add policy dialog', pg, touch, w); dates_fit(f'{name} add policy agree-by date', pg); pg.keyboard.press('Escape')
        pg.evaluate("W().policies=[];W().policyAcks={};rerender()")
        # polls: an open poll with results and a long option, a multiple-choice one, the dialogs; documents: a long title and file name, versions
        pg.evaluate("location.hash='#/polls'"); pg.wait_for_timeout(300)
        pg.evaluate("W().polls=[{id:'q_fit1',title:'Which of these long-winded options should the whole team vote for at the next quarterly planning meeting?',desc:'Pick the one you can live with.',options:[{id:'a',text:'The first option has a really quite long description that has to wrap'},{id:'b',text:'Short'},{id:'c',text:'Supercalifragilisticexpialidocious_without_any_spaces_at_all_for_wrapping'}],multi:false,anon:false,closed:false,closes:'2031-01-31',by:'x',at:Date.now()},{id:'q_fit2',title:'Days',desc:'',options:[{id:'a',text:'Mon'},{id:'b',text:'Tue'}],multi:true,anon:true,closed:false,closes:null,by:'me',at:Date.now()}];W().pollVotes={q_fit1:{total:7,mine:['a'],open:true,counts:{a:4,b:2,c:1},who:{a:['me'],b:[],c:[]}},q_fit2:{total:0,mine:[],open:true,counts:{a:0,b:0}}};rerender()")
        check(f'{name} polls list', pg, touch, w)
        pg.evaluate("A.newPoll()"); check(f'{name} new poll dialog', pg, touch, w); dates_fit(f'{name} new poll closing date', pg); pg.keyboard.press('Escape')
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
        # team chat: the list with long names and unread badges, a thread with a long word, a link, many lines, deleted / unsent / edited
        # posts and the dialogs, then the same thread as a one-to-one chat
        pg.evaluate("location.hash='#/talk'"); pg.wait_for_timeout(900); check(f'{name} team chat (empty list)', pg, touch, w)
        pg.evaluate("""(()=>{const me=SRV.user.id,t=Date.now(),D=864e5,L='Someone With A Very Long Name Indeed';
          TK.rooms=[{id:'rm_a',kind:'channel',name:'company-wide-announcements-and-everything-else',topic:'Everything the whole company needs to know, in one long topic line that just keeps going and going',archived:false,by:null,unread:128,lastAt:t,last:{name:L,by:'x',body:'A very long last message that has to be cut off with an ellipsis instead of pushing the page wider',kind:'text',at:t},people:[]},
            {id:'rm_b',kind:'group',name:'',archived:false,by:me,unread:3,lastAt:t-D,last:{name:'Adaeze',by:'x',body:'ok',kind:'text',at:t-D},people:[{uid:me,name:'Fit Audit'},{uid:'u1',name:'Adaeze Chukwuemeka-Okonkwo'},{uid:'u2',name:'Babatunde Oluwaseun'},{uid:'u3',name:'Chidinma Eze'},{uid:'u4',name:'Dayo Adeyemi'}]},
            {id:'rm_c',kind:'dm',name:'',archived:false,by:me,unread:0,lastAt:t-3*D,last:null,people:[{uid:me,name:'Fit Audit'},{uid:'u1',name:'Adaeze Chukwuemeka-Okonkwo'}]},
            {id:'rm_d',kind:'channel',name:'old-launch',topic:'',archived:true,by:null,unread:0,lastAt:t-9*D,last:null,people:[]}];
          const P=(id,by,body,at,x={})=>Object.assign({id,by,name:by===me?'Fit Audit':by==='u1'?'Adaeze Chukwuemeka-Okonkwo':'Someone',kind:'text',body,at,edited:null,deleted:false,callId:null},x);
          TK.posts.rm_a={list:[P(1,null,'',t-2*D,{kind:'system',body:'Adaeze Chukwuemeka-Okonkwo created this channel and this line is long enough to wrap onto a second line on a phone.'}),
            P(2,'u1','Averyveryveryveryveryveryveryveryveryveryveryveryveryveryverylongwordwithnospacesatallsothatitcannotwrap and then some more text',t-2*D+1e3),
            P(3,'u1','Line one\\nLine two\\nLine three with a link https://example.com/a/very/long/path/that/keeps/going/and/going/and/going/forever?x=1&y=2 and more words after it',t-D),
            P(4,me,'Thanks! '.repeat(30),t-D+5e3,{edited:t-D+9e3}),P(5,me,'',t-D+9e3,{deleted:true}),P(6,'u1','Short',t-3e5),P(7,me,'Mine, short',t-2e5),
            {id:'p_x1',cid:'x1',by:me,name:'Fit Audit',kind:'text',body:'Still sending',at:t,pending:true},{id:'p_x2',cid:'x2',by:me,name:'Fit Audit',kind:'text',body:'This one did not go through',at:t,failed:'offline'}],more:true,now:t,loaded:true};
          TK.posts.rm_b={list:[P(10,'u1','hello group',t-D)],more:false,now:t,loaded:true};
          TK.posts.rm_c={list:[],more:false,now:t,loaded:true};tkPaintList()})()""")
        pg.evaluate("location.hash='#/talk/rm_a'"); pg.wait_for_timeout(700); check(f'{name} team chat thread', pg, touch, w)
        pg.evaluate("TK.editing=4;TK.editText='Thanks! '.repeat(20);tkPaintThread(false)"); check(f'{name} team chat editing a post', pg, touch, w)
        pg.evaluate("TK.editing=null;tkPaintThread(false);A.tkInfo()"); check(f'{name} team chat channel info', pg, touch, w); pg.keyboard.press('Escape')
        pg.evaluate("location.hash='#/talk/rm_b'"); pg.wait_for_timeout(500); check(f'{name} team chat group', pg, touch, w)
        pg.evaluate("A.tkInfo()"); check(f'{name} team chat group info', pg, touch, w); pg.keyboard.press('Escape')
        pg.evaluate("location.hash='#/talk/rm_c'"); pg.wait_for_timeout(500); check(f'{name} team chat one-to-one (empty)', pg, touch, w)
        pg.evaluate("location.hash='#/talk/rm_d'"); pg.wait_for_timeout(500); check(f'{name} team chat archived channel', pg, touch, w)
        pg.evaluate("location.hash='#/talk'"); pg.wait_for_timeout(400); check(f'{name} team chat list', pg, touch, w)
        pg.evaluate("A.tkNew()"); pg.wait_for_timeout(300); check(f'{name} team chat new message dialog', pg, touch, w); pg.keyboard.press('Escape')
        pg.evaluate("A.tkNewChannel()"); pg.wait_for_timeout(300); check(f'{name} team chat new channel dialog', pg, touch, w); pg.keyboard.press('Escape')

        # calls: the New meeting dialog, a real call (fake camera) with made-up people around it from 1 to 12 with long names, raised hands, muted
        # microphones, every side panel, the reaction bar, long chat messages, then the call's permanent record page
        pg.evaluate("location.hash='#/calls'"); pg.wait_for_timeout(500); check(f'{name} calls page (empty)', pg, touch, w)
        pg.evaluate("A.clMeeting()"); pg.wait_for_timeout(300); check(f'{name} new meeting dialog', pg, touch, w)
        # choosing "Later" must bring the date field into view by itself, and it must be usable
        pg.select_option('#clh', 'later'); pg.wait_for_timeout(900)
        check(f'{name} new meeting dialog (Later)', pg, touch, w)
        dates_fit(f'{name} new meeting date field', pg, shown_without_scrolling=True)
        v0 = pg.evaluate("document.querySelector('#cld2').value")
        pg.click('[data-clq="1"]'); v1 = pg.evaluate("document.querySelector('#cld2').value")
        if not v1 or v1 == v0 or not v1.endswith('T09:00'):
            problems.append((f'{name} quick times', [f'the Tomorrow button left the field at {v1!r} (was {v0!r})'])); print(f'FIT  {name} quick times: {v1!r}')
        pg.fill('#cld2', '2020-01-01T09:00'); pg.fill('#clt', 'Past'); pg.evaluate("document.querySelector('#clw').selectedIndex=document.querySelector('#clw').options.length>1?1:0;document.querySelector('#clw').dispatchEvent(new Event('change',{bubbles:true}))")
        pg.evaluate("document.querySelector('#clgo').click()"); pg.wait_for_timeout(300)
        er = pg.evaluate("(()=>{const e=document.querySelector('#cld2e'),f=document.querySelector('#cld2');if(!e||e.hidden||!e.textContent)return 'no message under the date field for a time in the past';if(f.getAttribute('aria-invalid')!=='true')return 'the field is not marked invalid';const r=e.getBoundingClientRect(),d=e.closest('.dlg-body').getBoundingClientRect();return r.top>=d.top-1&&r.bottom<=d.bottom+1?'':'the message is below the visible part of the sheet'})()")
        if er: problems.append((f'{name} past time message', [er])); print(f'FIT  {name} past time message: {er}')
        pg.keyboard.press('Escape')
        pg.evaluate("tkReset();rerender()"); pg.evaluate("location.hash='#/today'"); pg.wait_for_timeout(300); pg.evaluate("location.hash='#/talk'"); pg.wait_for_timeout(1500)
        gid = pg.evaluate("(TK.rooms.find(r=>r.kind==='channel'&&r.name==='general'&&!String(r.id).startsWith('rm_a'))||{}).id||''")
        if not gid: print('NOTE no general channel found for the call screens', pg.evaluate("JSON.stringify(TK.rooms.map(r=>[r.id,r.name]))"))
        if gid:
            pg.evaluate(f"location.hash='#/talk/{gid}'"); pg.wait_for_timeout(800); check(f'{name} chat with call buttons', pg, touch, w)
            mid = pg.evaluate(f"POST(WU('/calls'),{{title:'Weekly planning meeting with a long title that has to wrap on a small phone screen',agenda:'Stock count, rota and the Friday delivery plan',roomId:'{gid}',scheduledFor:Date.now()+36e5*30,kind:'video'}}).then(r=>r.call.id,()=>'')")
            if mid:
                pg.evaluate(f"location.hash='#/call/{mid}'"); pg.wait_for_timeout(900); check(f'{name} scheduled meeting page (add to calendar)', pg, touch, w)
                pg.evaluate(f"POST(WU('/calls/{mid}/cancel'),{{}})"); pg.wait_for_timeout(300)
            pg.evaluate(f"A.clStart({{dataset:{{room:'{gid}',kind:'video'}}}})"); pg.wait_for_timeout(2500)
            if pg.evaluate("!!(CL.s&&!CL.s.over)"):
                pg.evaluate("clPoll=async()=>{};clearTimeout(CL.s.timer)")
                FAKE = """(n,hands,off)=>{const s=CL.s,me=tkMe(),L=['Adaeze Chukwuemeka-Okonkwo','Babatunde Oluwaseun','Chidinma Eze','Dayo','Everyone-With-A-Really-Long-Name-Indeed Junior','Femi Bello','Gina Musa','Hauwa Sani','Ifeanyi Obi','Jide Ola','Kemi Ade'];
                  s.people=[{uid:me,name:(db.user&&db.user.name)||'Fit',present:true,state:{mic:true,cam:false,hand:false}}];
                  for(let i=0;i<n-1;i++)s.people.push({uid:'u'+i,name:L[i%L.length],present:true,state:{mic:!off.includes(i),cam:false,hand:hands.includes(i),handAt:1e3+i}});
                  s.reactOpen=false;clPaint()}"""
                for n, hands, off in [(1, [], []), (2, [], [0]), (3, [0], []), (5, [0, 2], [1]), (9, [0, 3, 5], [2, 4]), (12, [0, 1, 2, 3, 4, 5], [1, 6])]:
                    pg.evaluate(f"({FAKE})({n},{hands},{off})"); check(f'{name} call with {n} people', pg, touch, w)
                # someone else shares their screen (the screen big, the faces in a strip), then you share, with the people panel open and closed
                for n in (2, 5, 12):
                    pg.evaluate(f"({FAKE})({n},[],[]);CL.s.people[1].state.share=true;CL.s.host=true;CL.s.sharing=false;clPaint()"); check(f'{name} call with someone sharing their screen ({n} people)', pg, touch, w)
                pg.evaluate("A.clPanel({dataset:{v:'people'},closest:()=>null})"); pg.wait_for_timeout(300); check(f'{name} someone sharing, people panel open', pg, touch, w)
                pg.evaluate("A.clPanel({dataset:{v:'people'},closest:()=>null})")
                pg.evaluate(f"({FAKE})(5,[],[]);CL.s.sharing=true;clPaint()"); check(f'{name} call where you are sharing your screen', pg, touch, w)
                pg.evaluate("CL.s.sharing=false;clPaint()")
                pg.evaluate(f"({FAKE})(12,[0,1,2],[1])")
                pg.evaluate("A.clPanel({dataset:{v:'people'},closest:()=>null})"); pg.wait_for_timeout(300); check(f'{name} call people panel with hands', pg, touch, w)
                pg.evaluate("""(()=>{const s=CL.s;s.msgs=[];for(let i=0;i<30;i++)s.msgs.push({id:i+1,by:i%3?'u'+(i%5):tkMe(),name:i%3?'Adaeze Chukwuemeka-Okonkwo':'Me',body:i%4===0?'Averyveryveryveryveryveryveryveryveryveryveryveryveryverylongwordwithnospaces and https://example.com/a/very/long/path/that/goes/on/and/on?x=1':'Message number '+i,at:Date.now()-i*1000});s.msgs.push({id:99,cid:'c9',by:tkMe(),name:'Me',body:'Still sending',at:Date.now(),pending:true});s.msgs.push({id:98,cid:'c8',by:tkMe(),name:'Me',body:'Did not go',at:Date.now(),failed:'offline'});s.chatSeen=0})()""")
                pg.evaluate("clPaint()"); check(f'{name} call with unread chat', pg, touch, w)
                pg.evaluate("A.clPanel({dataset:{v:'chat'},closest:()=>null})"); pg.wait_for_timeout(300); check(f'{name} call chat panel', pg, touch, w)
                pg.evaluate("A.clPanel({dataset:{v:'notes'},closest:()=>null})"); pg.wait_for_timeout(300); check(f'{name} call notes panel', pg, touch, w)
                pg.evaluate("CL.s.panel='';CL.s.reactOpen=true;clPaint()"); pg.wait_for_timeout(200); check(f'{name} call reaction bar', pg, touch, w)
                pg.evaluate("CL.s.reactOpen=false;CL.s.recording={id:'r1',by:'u1',byName:'Adaeze Chukwuemeka-Okonkwo'};CL.s.offline=true;clPaint()"); pg.wait_for_timeout(200); check(f'{name} call with banners (recording, weak connection)', pg, touch, w)
                cid = pg.evaluate("CL.s.id")
                pg.evaluate("""(async()=>{for(const b of ['A note with a very long word Averyveryveryveryveryveryveryveryveryveryveryveryverylongwordwithnospaces and a link https://example.com/a/very/long/path/that/goes/on/and/on?x=1','Short note'])await POST(WU('/calls/%s/notes'),{body:b});await POST(WU('/calls/%s/messages'),{body:'A chat line during the call',cid:'fit1'})})()""" % (cid, cid)); pg.wait_for_timeout(800)
                pg.evaluate("CL.s.offline=false;CL.s.recording=null;clLeave(CL.s,{})"); pg.wait_for_timeout(800)
                if pg.evaluate("!!document.querySelector('.ak-dialog')"): pg.keyboard.press('Escape')
                pg.evaluate(f"location.hash='#/call/{cid}'"); pg.wait_for_timeout(900); check(f'{name} call record', pg, touch, w)
                pg.evaluate("location.hash='#/calls'"); pg.wait_for_timeout(900); check(f'{name} calls page (history)', pg, touch, w)
        # the connect screens (Gmail, Calendar, Drive) with the full "what Aiki asks Google for / what happens to it" text, and the manage screen
        pg.evaluate("location.hash='#/apps'"); pg.wait_for_timeout(600)
        for app in ('gmail', 'gcal', 'gdrive'):
            if pg.evaluate(f"!!document.querySelector('[data-act=appConnect][data-id={app}]')"):
                pg.evaluate(f"document.querySelector('[data-act=appConnect][data-id={app}]').click()"); pg.wait_for_timeout(400)
                check(f'{name} connect {app} dialog', pg, touch, w)
                body = pg.evaluate("(()=>{const b=document.querySelector('.overlay .ak-dialog .dlg-body');const f=document.querySelector('.overlay .ak-dialog .dlg-foot, .overlay .ak-dialog footer, .overlay .ak-dialog .ak-dialog__actions');return {scroll:b?b.scrollHeight>b.clientHeight:null}})()")
                pg.evaluate("document.querySelector('.overlay .ak-dialog .dlg-body')&&(document.querySelector('.overlay .ak-dialog .dlg-body').scrollTop=99999)"); pg.wait_for_timeout(150)
                check(f'{name} connect {app} dialog (scrolled to the end)', pg, touch, w)
                pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
        pg.evaluate("(()=>{const a=(typeof SRV!=='undefined'&&SRV.apps)||null;})()")
        pg.evaluate("tkReset();rerender()")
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
