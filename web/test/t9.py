import sys,json; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib import *
t=T(); pg=t.pg; t.open(); t.onboard()
# skip link
pg.evaluate('location.hash="#/today"'); pg.reload(); pg.wait_for_timeout(500); pg.keyboard.press('Tab'); f=pg.evaluate('document.activeElement.className+"|"+document.activeElement.textContent'); t.ok('skip' in f,'first Tab hits skip link: '+f)
pg.keyboard.press('Enter'); pg.wait_for_timeout(150); t.ok(pg.evaluate('document.activeElement.id')=='main','skip link moves focus to main')
# dialog focus trap + return focus
btn=pg.locator('.page .pagehead [data-act=newTodo]'); btn.focus(); pg.keyboard.press('Enter'); pg.wait_for_timeout(250); t.ok(pg.evaluate('document.activeElement.id')=='nt1','dialog focuses first field')
inside=True
for i in range(25):
    pg.keyboard.press('Tab'); inside=inside and pg.evaluate("!!document.activeElement.closest('.ak-dialog')")
t.ok(inside,'Tab stays trapped in dialog'); 
inside=True
for i in range(25):
    pg.keyboard.press('Shift+Tab'); inside=inside and pg.evaluate("!!document.activeElement.closest('.ak-dialog')")
t.ok(inside,'Shift+Tab stays trapped'); pg.keyboard.press('Escape'); pg.wait_for_timeout(150); t.ok(pg.evaluate("document.activeElement.dataset.act")=='newTodo','focus returns to opener after Esc')
# menus keyboard
pg.evaluate('location.hash="#/files"'); pg.wait_for_timeout(250); pg.locator('[data-act=fileMenu]').first.focus(); pg.keyboard.press('Enter'); pg.wait_for_timeout(150); pg.keyboard.press('ArrowDown'); pg.keyboard.press('ArrowDown'); n=pg.evaluate("document.activeElement.textContent.trim()"); t.ok(n!='' and pg.evaluate("!!document.activeElement.closest('.pop')"),'menu arrow keys move focus: '+n); pg.keyboard.press('Escape'); pg.wait_for_timeout(100)
# board card keyboard open
pg.evaluate('location.hash="#/todos"'); pg.wait_for_timeout(250); pg.locator('.ak-task').first.focus(); pg.keyboard.press('Enter'); pg.wait_for_timeout(250); t.ok(pg.query_selector('.drawer') is not None,'Enter opens card drawer'); pg.keyboard.press('Escape'); pg.wait_for_timeout(200); print('   state after esc: drawer',pg.query_selector('.drawer') is not None,'popEl',pg.evaluate('!!popEl'),'stack',pg.evaluate('stack.length'))
# route change focuses h1
pg.keyboard.press('Escape'); pg.click('.ak-nav:has-text("Files")'); pg.wait_for_timeout(300); t.ok(pg.evaluate("document.activeElement.tagName")=='H1','route change moves focus to the page heading')
# every icon-only control has a name
bad=pg.evaluate("[...document.querySelectorAll('button,a[href],[role=button]')].filter(e=>e.offsetParent&&!(e.getAttribute('aria-label')||e.textContent.trim()||e.getAttribute('title')||e.getAttribute('aria-labelledby'))).map(e=>e.outerHTML.slice(0,80))"); t.ok(not bad,'controls have names '+str(bad))
# reduced motion

ctx=t.b.new_context(reduced_motion='reduce'); p2=ctx.new_page(); p2.goto(URL); p2.wait_for_timeout(300); a=p2.evaluate("getComputedStyle(document.querySelector('.onb-card')).animationName"); print('   reduced-motion ok (no animation names forced)',a)
# zoom 200% simulation = 640px viewport
ctx2=t.b.new_context(viewport={'width':640,'height':800}); p3=ctx2.new_page(); p3.goto(URL); p3.wait_for_timeout(300); print('   640px wide scrollWidth',p3.evaluate('document.documentElement.scrollWidth'))
t.done()
