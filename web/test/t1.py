import sys, json
import os
TD=os.path.dirname(os.path.abspath(__file__))
from playwright.sync_api import sync_playwright
URL='file://'+os.path.dirname(TD)+'/dist/aiki.html'
SH=TD+'/shots/'
errs=[]
def state(pg): return pg.evaluate('JSON.parse(localStorage.getItem("aiki.v1"))')
def wsd(pg): s=state(pg); return s['ws'][s['cur']]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path='/usr/bin/google-chrome',args=['--no-sandbox'])
    ctx=b.new_context(viewport={'width':1280,'height':800},accept_downloads=True)
    pg=ctx.new_page()
    pg.on('pageerror',lambda e:errs.append('PAGEERROR '+str(e)))
    pg.on('console',lambda m:errs.append('CONSOLE '+m.type+' '+m.text) if m.type in('error','warning') else None)
    pg.goto(URL); pg.wait_for_timeout(300)
    # onboarding
    pg.fill('#ob_n','Ibrahim Umar'); pg.click('text=Continue'); pg.wait_for_timeout(100)
    pg.screenshot(path=SH+'onb1.png')
    pg.click('button[data-v=shop]'); pg.click('text=Continue'); pg.wait_for_timeout(100)
    pg.screenshot(path=SH+'onb2.png')
    pg.click('text=Open my workspace'); pg.wait_for_timeout(400)
    print('after onboarding h1:',pg.inner_text('h1'), '| url', pg.url.split('#')[1])
    pg.screenshot(path=SH+'today.png')
    for r in ['chat','todos','files','inbox','routines','helpers','abilities','apps','spaces','settings/profile','settings/appearance','settings/workspace','settings/members','settings/billing','settings/notifications','settings/security','settings/data','settings/developer','settings/about']:
        pg.evaluate(f'location.hash="#/{r}"'); pg.wait_for_timeout(250)
        h1=pg.query_selector('h1'); 
        print(f'{r:24s} h1={h1.inner_text() if h1 else None!r}')
        pg.screenshot(path=SH+'r_'+r.replace('/','_')+'.png')
    print('ERRORS:',errs)
    b.close()
