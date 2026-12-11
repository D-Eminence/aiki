import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib import *
t=T(390,844,mobile=True); t.open(); pg=t.pg
pg.fill('#ob_n','Amina Bello'); pg.tap('text=Continue'); pg.tap('button[data-v=school]'); pg.tap('text=Continue'); t.shot('m_onb3'); pg.tap('text=Open my workspace'); pg.wait_for_timeout(500); t.some_todos()
def overflow(): return pg.evaluate("(()=>{const d=document.documentElement;const bad=[];document.querySelectorAll('.main *').forEach(e=>{const r=e.getBoundingClientRect();if(r.width>0&&r.right>innerWidth+1&&!e.closest('.ak-board,.csv-wrap,.snav,.days,.msgs'))bad.push((e.className||e.tagName)+':'+Math.round(r.right))});return [d.scrollWidth,d.clientWidth,bad.slice(0,4)]})()")
t.ok(pg.query_selector('.ak-tabbar') is not None and pg.is_visible('.ak-tabbar'),'tab bar visible on phone'); t.ok(not pg.is_visible('.ak-sidebar'),'sidebar hidden on phone')
t.shot('m_today')
for r in ['today','chat','todos','files','inbox','routines','helpers','abilities','apps','spaces','settings/profile','settings/billing','settings/developer']:
    pg.evaluate(f'location.hash="#/{r}"'); pg.wait_for_timeout(300); o=overflow(); t.ok(o[0]<=o[1] and not o[2],f'no horizontal overflow {r} {o if (o[0]>o[1] or o[2]) else ""}'); t.shot('m_'+r.replace('/','_'))
# small targets
pg.evaluate('location.hash="#/todos"'); pg.wait_for_timeout(300)
small=pg.evaluate("(()=>{const out=[];document.querySelectorAll('.main button,.main a[href],.main select,.main input,.ak-tabbar a,.ak-tabbar button').forEach(e=>{const r=e.getBoundingClientRect();if(r.width&&(r.height<32))out.push((e.className||e.tagName)+' '+Math.round(r.width)+'x'+Math.round(r.height)+' '+(e.textContent||'').trim().slice(0,16))});return out.slice(0,12)})()"); print('   small targets on todos:',small)
# mobile chat flow
pg.evaluate('location.hash="#/chat"'); pg.wait_for_timeout(300); pg.tap('.ak-pill:has-text("Plan my week")'); pg.wait_for_timeout(300); t.idle(); t.ok('Do first' in t.last_helper() or 'plan' in t.last_helper().lower(),'starter chip runs on phone')
t.shot('m_chat_reply'); pg.tap('.hist-btn'); pg.wait_for_timeout(250); t.ok(pg.query_selector('.overlay.sheet') is not None,'history sheet opens'); t.shot('m_hist'); pg.keyboard.press('Escape')
# todo drawer on phone
pg.evaluate('location.hash="#/todos"'); pg.wait_for_timeout(300); pg.tap('.ak-task >> nth=0'); pg.wait_for_timeout(350); dw=pg.evaluate("document.querySelector('.drawer').getBoundingClientRect().width"); t.ok(dw>=388,'drawer full width on phone '+str(dw)); t.shot('m_drawer'); pg.tap('[data-act=drawerClose] >> nth=1') if False else pg.keyboard.press('Escape')
# more sheet, dialog bottom sheet
pg.tap('.ak-tabbar [data-act=moreSheet]'); pg.wait_for_timeout(250); t.ok(pg.query_selector('.overlay.sheet') is not None,'more sheet'); t.shot('m_more'); pg.keyboard.press('Escape')
pg.evaluate('location.hash="#/routines"'); pg.wait_for_timeout(300); pg.tap('.page .pagehead [data-act=newRoutine]'); pg.wait_for_timeout(300); t.shot('m_routine_dialog'); r=pg.evaluate("(()=>{const r=document.querySelector('.ak-dialog').getBoundingClientRect();return [Math.round(r.bottom),innerHeight,Math.round(r.width)]})()"); t.ok(r[2]>=388 and r[1]-r[0]<=1,'dialog is a bottom sheet '+str(r)); pg.keyboard.press('Escape')
# inbox list -> thread -> back
pg.evaluate('location.hash="#/inbox"'); pg.wait_for_timeout(300); t.ok(pg.is_visible('.ak-thread-list') and not pg.is_visible('.ak-thread'),'inbox shows list first on phone'); pg.tap('.ak-thread-li >> nth=0'); pg.wait_for_timeout(300); t.ok(pg.is_visible('.ak-thread') and not pg.is_visible('.ak-thread-list'),'thread view on phone'); t.shot('m_thread'); pg.tap('[data-act=inboxBack]'); pg.wait_for_timeout(300); t.ok(pg.is_visible('.ak-thread-list'),'back to list')
t.done()
