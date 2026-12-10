import sys,json; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib import *
t=T(); pg=t.pg; t.open(); t.onboard()
t.chat if False else None
pg.evaluate('location.hash="#/chat"'); pg.wait_for_timeout(250); t.chat('Email Tunde about the invoice saying it is ready')
AX='/tmp/axe/node_modules/axe-core/axe.min.js'
routes=['today','chat','todos','files','inbox','routines','helpers','helpers/aiki','abilities','apps','spaces','settings/profile','settings/appearance','settings/workspace','settings/members','settings/billing','settings/notifications','settings/security','settings/data','settings/developer','settings/about']
seen={}
def run(label):
    pg.add_script_tag(path=AX) if not pg.evaluate('typeof axe!=="undefined"') else None
    res=pg.evaluate("axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21aa','best-practice'],rules:{'region':{enabled:false}}}).then(r=>r.violations.map(v=>({id:v.id,impact:v.impact,help:v.help,n:v.nodes.length,t:v.nodes.slice(0,2).map(n=>n.target.join(' ')+' :: '+n.html.slice(0,110)+' :: '+(n.any[0]?n.any[0].message:(n.all[0]?n.all[0].message:'')).slice(0,140))})))")
    for v in res:
        k=v['id']
        if k not in seen: seen[k]={'label':label,**v}
        else: seen[k]['n']+=v['n']
for theme in ['light','dark']:
    pg.evaluate(f"setTheme('{theme}')")
    for r in routes:
        pg.evaluate(f'location.hash="#/{r}"'); pg.wait_for_timeout(280); run(theme+' '+r)
    # overlays
    pg.evaluate('location.hash="#/todos"'); pg.wait_for_timeout(250); pg.click('.page .pagehead [data-act=newTodo]'); pg.wait_for_timeout(200); run(theme+' dialog'); pg.keyboard.press('Escape')
    pg.click('.ak-task >> nth=0'); pg.wait_for_timeout(300); run(theme+' drawer'); pg.keyboard.press('Escape')
    pg.keyboard.press('Control+k'); pg.wait_for_timeout(200); run(theme+' palette'); pg.keyboard.press('Escape')
for k,v in seen.items(): print(f"{v['impact']:9s} {k:28s} x{v['n']:3d}  first@{v['label']}\n    {v['help']}\n    "+'\n    '.join(v['t']))
print('violations kinds:',len(seen)); t.done()
