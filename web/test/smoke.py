import sys
import os
TD=os.path.dirname(os.path.abspath(__file__))
from playwright.sync_api import sync_playwright
URL='file://'+os.path.dirname(TD)+'/dist/aiki.html'
with sync_playwright() as p:
    b=p.chromium.launch(executable_path='/usr/bin/google-chrome',args=['--no-sandbox'])
    ctx=b.new_context(viewport={'width':1280,'height':800})
    pg=ctx.new_page(); errs=[]
    pg.on('pageerror',lambda e:errs.append('PAGEERROR '+str(e)))
    pg.on('console',lambda m:errs.append('CONSOLE '+m.type+' '+m.text) if m.type in('error','warning') else None)
    pg.goto(URL); pg.wait_for_timeout(500)
    print('title:',pg.title()); print('h1:',pg.inner_text('h1') if pg.query_selector('h1') else None)
    pg.screenshot(path=TD+'/shots/onb0.png')
    print('errors:',errs)
    b.close()
