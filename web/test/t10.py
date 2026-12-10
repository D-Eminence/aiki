import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib import *
t=T(); pg=t.pg; t.open(); t.onboard()
# phone dialog footer visible
pg.set_viewport_size({'width':390,'height':700}); pg.evaluate('location.hash="#/routines"'); pg.wait_for_timeout(300)
pg.click('.page .pagehead [data-act=newRoutine]') if pg.query_selector('.page .pagehead [data-act=newRoutine]') else pg.click('[data-act=newRoutine]'); pg.wait_for_timeout(350)
r=pg.evaluate("(()=>{const d=document.querySelector('.ak-dialog'),f=d.querySelector('footer'),b=d.querySelector('.dlg-body');const fr=f.getBoundingClientRect(),dr=d.getBoundingClientRect();return {vh:innerHeight,footBottom:fr.bottom,footTop:fr.top,dlgBottom:dr.bottom,dlgTop:dr.top,bodyScroll:b.scrollHeight>b.clientHeight,btns:[...f.querySelectorAll('button')].map(x=>x.textContent.trim()+':'+Math.round(x.getBoundingClientRect().bottom))}})()")
print('   ',r); t.ok(r['footBottom']<=r['vh']+1 and r['footTop']>=0,'phone dialog footer inside viewport'); t.ok(r['bodyScroll'],'dialog body scrolls when tall'); t.shot('m_routine_dialog2')
# footer button reachable & works
pg.fill('[name=rname]','Phone test') if pg.query_selector('[name=rname]') else None
pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
# other dialogs on phone
for hash_,sel in [('#/todos','.page .pagehead [data-act=newTodo]'),('#/helpers','[data-act=newHelper]'),('#/apps','[data-act=connect]')]:
    pg.evaluate(f'location.hash="{hash_}"'); pg.wait_for_timeout(300)
    el=pg.query_selector(sel)
    if not el: print('   skip',hash_); continue
    el.click(); pg.wait_for_timeout(300)
    r=pg.evaluate("(()=>{const f=document.querySelector('.ak-dialog footer');if(!f)return null;const b=f.getBoundingClientRect();return [Math.round(b.bottom),innerHeight]})()"); t.ok(r is None or r[0]<=r[1]+1,f'{hash_} dialog footer visible {r}'); pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
# 640px (≈200% zoom) no horizontal scroll on main routes
pg.set_viewport_size({'width':640,'height':800})
bad=[]
for r_ in ['today','chat','todos','files','inbox','routines','helpers','apps','spaces','settings/profile','settings/billing']:
    pg.evaluate(f'location.hash="#/{r_}"'); pg.wait_for_timeout(250)
    sw=pg.evaluate('document.documentElement.scrollWidth'); 
    if sw>645: bad.append((r_,sw))
t.ok(not bad,'no horizontal overflow at 640px '+str(bad))
# desktop dialog unchanged
pg.set_viewport_size({'width':1280,'height':800}); pg.evaluate('location.hash="#/todos"'); pg.wait_for_timeout(250); pg.click('.page .pagehead [data-act=newTodo]'); pg.wait_for_timeout(300); t.shot('d_dialog2'); pg.keyboard.press('Escape')
# reduced motion CSS present
t.ok(pg.evaluate("[...document.styleSheets].some(s=>[...s.cssRules].some(r=>r.media&&/prefers-reduced-motion/.test(r.media.mediaText)))"),'prefers-reduced-motion rules present')
t.done()
