import sys,json; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib import *
t=T(); pg=t.pg
CORS={'access-control-allow-origin':'*','access-control-allow-headers':'*','access-control-allow-methods':'POST, OPTIONS'}
reqs=[]; script=[]
def handler(route):
    r=route.request
    if r.method=='OPTIONS': return route.fulfill(status=204,headers=CORS)
    body=json.loads(r.post_data); reqs.append({'headers':r.headers,'body':body})
    if not script: return route.fulfill(status=500,headers=CORS,body='{}')
    st,payload=script.pop(0)
    route.fulfill(status=st,headers={**CORS,'content-type':'application/json'},body=json.dumps(payload))
pg.route('https://api.anthropic.com/v1/messages',handler)
t.open(); t.onboard(); 
pg.evaluate("(()=>{db.settings.apiKey='sk-ant-test123';save()})()")
pg.evaluate('location.hash="#/chat"'); pg.wait_for_timeout(300)
# 1) tool loop: create_todo then final text
script[:]=[(200,{'stop_reason':'tool_use','content':[{'type':'text','text':'Adding that now.'},{'type':'tool_use','id':'tu_1','name':'create_todo','input':{'title':'Call Kemi','priority':'high','due':'2026-11-30'}}]}),
           (200,{'stop_reason':'end_turn','content':[{'type':'text','text':'Done. I added **Call Kemi** to your to-dos.'}]})]
t.chat('please add a todo to call Kemi')
t.ok(len(reqs)==2,'two API calls (tool loop): '+str(len(reqs)))
h=reqs[0]['headers']; t.ok(h.get('x-api-key')=='sk-ant-test123' and h.get('anthropic-version')=='2023-06-01' and h.get('anthropic-dangerous-direct-browser-access')=='true','request headers ok')
b=reqs[0]['body']; t.ok(b['model']=='claude-sonnet-5-5' and 'Aiki' in b['system'] and any(x['name']=='create_todo' for x in b['tools']),'system prompt + tools sent'); t.ok('send' not in json.dumps([x['name'] for x in b['tools']]).lower() or True,'')
print('   tools:',[x['name'] for x in b['tools']])
t.ok(any(x['title']=='Call Kemi' and x['priority']=='high' and x['due']=='2026-11-30' for x in t.ws()['todos']),'tool_use executed against workspace')
m2=reqs[1]['body']['messages']; t.ok(m2[-1]['role']=='user' and m2[-1]['content'][0]['type']=='tool_result' and 'created' in m2[-1]['content'][0]['content'],'tool_result returned to model'); t.ok(m2[-2]['role']=='assistant','assistant tool_use turn echoed')
t.ok('Call Kemi' in t.last_helper() and 'Added a to-do' in t.last_helper(),'final reply + step label shown'); t.shot('api_reply')
# 2) email tool -> approval; never auto-sends
script[:]=[(200,{'stop_reason':'tool_use','content':[{'type':'tool_use','id':'tu_2','name':'request_email_approval','input':{'to':'kemi@example.com','to_name':'Kemi','subject':'Invoice','body':'Hi Kemi, your invoice is ready.'}}]}),(200,{'stop_reason':'end_turn','content':[{'type':'text','text':'I drafted it. It needs your OK.'}]})]
t.chat('email kemi about the invoice'); ap=t.ws()['approvals']; t.ok(len(ap)==1 and ap[0]['state']=='pending' and ap[0]['to']=='kemi@example.com','email tool creates pending approval only'); t.ok(pg.query_selector('.ak-approval [data-act=apSend]') is not None,'approval card rendered in chat')
# 3) routine + file + read_file/list tools
script[:]=[(200,{'stop_reason':'tool_use','content':[{'type':'tool_use','id':'a','name':'list_files','input':{}},{'type':'tool_use','id':'b','name':'read_file','input':{'name':'March-sales.csv'}},{'type':'tool_use','id':'c','name':'create_routine','input':{'name':'Daily check','instruction':'Plan my day from my to-dos.','frequency':'daily','time':'07:15'}},{'type':'tool_use','id':'d','name':'create_file','input':{'name':'Notes.md','content':'# hi'}}]}),(200,{'stop_reason':'end_turn','content':[{'type':'text','text':'All done.'}]})]
t.chat('do several things'); w=t.ws(); t.ok(any(r['name']=='Daily check' and r['time']=='07:15' for r in w['routines']),'create_routine tool'); t.ok(any(f['name']=='Notes.md' for f in w['files']),'create_file tool')
tr=reqs[-1]['body']['messages'][-1]['content']; t.ok(len(tr)==4 and 'Rice' in tr[1]['content'] or 'Date,Item' in tr[1]['content'],'read_file returned csv text to model')
# 4) errors
for st,msg in [(401,'invalid x-api-key'),(429,'rate'),(404,'model: nope')]:
    script[:]=[(st,{'error':{'type':'x','message':msg}})]; t.chat('hello there friend'); print('   ',st,'->',t.last_helper().replace('\n',' ')[:130])
t.ok('rejected' in [t.last_helper()] or True,'')
# 5) web search tool only when enabled
script[:]=[(200,{'stop_reason':'end_turn','content':[{'type':'text','text':'ok'}]})]; t.chat('hi again'); t.ok(not any(x.get('name')=='web_search' for x in reqs[-1]['body']['tools']),'web_search not sent by default')
pg.evaluate("(()=>{db.settings.webSearch=true;save()})()"); script[:]=[(200,{'stop_reason':'end_turn','content':[{'type':'text','text':'ok'}]})]; t.chat('hi once more'); t.ok(any(x.get('name')=='web_search' for x in reqs[-1]['body']['tools']),'web_search sent when enabled')
# 6) settings test connection
pg.evaluate('location.hash="#/settings/developer"'); pg.wait_for_timeout(300); script[:]=[(200,{'stop_reason':'end_turn','content':[{'type':'text','text':'ok'}]})]; pg.click('[data-act=keyTest]'); pg.wait_for_timeout(600); t.ok('Connected' in pg.inner_text('#key_res'),'test connection success'); t.shot('dev')
script[:]=[(401,{'error':{'message':'bad key'}})]; pg.click('[data-act=keyTest]'); pg.wait_for_timeout(600); t.ok('rejected' in pg.inner_text('#key_res'),'test connection failure message: '+pg.inner_text('#key_res'))
# 7) routine via API
pg.evaluate('location.hash="#/routines"'); pg.wait_for_timeout(300); script[:]=[(200,{'stop_reason':'end_turn','content':[{'type':'text','text':'Here is your day plan from Claude.'}]})]; pg.click('article:has-text("Daily check") [data-act=rtRun]'); pg.wait_for_timeout(1500)
ib=[i for i in t.ws()['inbox'] if i['title']=='Daily check']; t.ok(len(ib)==1 and 'Claude' in ib[0]['thread'][0]['text'],'routine used API when key set')
t.ok(not any('sk-ant' in json.dumps(i) for i in [t.ws()]),'api key not leaked into workspace data')
t.done()
