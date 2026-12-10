import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib import *
t=T(); t.open(); t.onboard(); pg=t.pg
pg.evaluate('location.hash="#/chat"'); pg.wait_for_timeout(300)
t.chat('Hi'); t.ok('Hi Ibrahim' in t.last_helper(),'greeting uses name')
t.chat('Plan my week'); t.ok('Do first' in t.last_helper(),'plan my week -> Do first section'); 
t.chat('Add a to-do to call the supplier tomorrow'); w=t.ws()
td=[x for x in w['todos'] if 'supplier' in x['title'].lower() and 'call' in x['title'].lower()]
t.ok(len(td)==1 and td[0]['due'] is not None,'todo created with due date: '+(td[0]['title']+' '+str(td[0]['due']) if td else 'none'))
before=len(t.ws()['routines'])
t.chat('Remind me every weekday at 6pm to count the till'); w=t.ws()
t.ok(len(w['routines'])==before+1,'routine created'); r=w['routines'][0]; print('   routine:',r['name'],'|',r['prompt'],'|',r['freq'],r['time'])
t.ok(r['freq']=='weekdays' and r['time']=='18:00','routine freq/time parsed')
print('   reply:',t.last_helper().replace('\n',' | ')[:250])
t.chat('Analyse March-sales.csv'); lh=t.last_helper(); t.ok('24 rows' in lh and 'Amount' in lh,'csv analysis 24 rows'); print('   ',lh.replace('\n',' | ')[:500])
t.chat('Write a report for March sales'); w=t.ws(); t.ok(any('report' in f['name'].lower() and f['name']!='Welcome to Aiki.txt' for f in w['files']),'document created: '+str([f['name'] for f in w['files']]))
t.chat('Summarise my week'); t.ok('Where things stand' in t.last_helper(),'digest')
t.chat('what is the capital of Nigeria'); t.ok("demo helper" in t.last_helper(),'fallback honest')
t.chat('Email Tunde about the invoice saying it is ready'); 
ap=t.ws()['approvals']; t.ok(len(ap)==1 and ap[0]['state']=='pending','approval created'); print('   approval:',{k:ap[0][k] for k in('to','toName','subject','body')})
t.shot('chat_approval')
pg.click('[data-act=apSend]'); pg.wait_for_timeout(200)
t.ok(pg.query_selector('input[id^=ape_to_]') is not None,'send without email address opens edit mode')
pg.fill('input[id^=ape_to_]','tunde@example.com'); pg.click('[data-act=apSave]'); pg.wait_for_timeout(150)
pg.click('[data-act=apSend]'); pg.wait_for_timeout(300)
t.ok(pg.query_selector('.ak-dialog')!=None and 'Connect Gmail' in pg.inner_text('.ak-dialog'),'gmail connect dialog shown')
t.shot('connect_gmail')
pg.click('text=Connect (demo)'); pg.wait_for_timeout(300)
a=t.ws()['approvals'][0]; t.ok(a['state']=='sent','approval approved after connect'); 
t.ok('Approved' in pg.inner_text('.ak-approval'),'approval card shows Approved')
t.ok(t.ws()['apps'].get('gmail',{}).get('state')=='on','gmail app connected')
t.shot('chat_after')
# chat list, rename, history
pg.click('[data-act=chatMenu]'); pg.wait_for_timeout(100); t.ok('Rename' in pg.inner_text('.pop'),'chat menu')
pg.keyboard.press('Escape')
t.ok('The invoice is ready' in t.ws()['approvals'][0]['body'],'email body uses subject')
t.ok(len(t.ws()['chats'])==1,'single chat holds all turns')
# stop
pg.evaluate('location.hash="#/chat"'); pg.wait_for_timeout(300)
t.chat('Plan my week'); t.ok(len(t.ws()['chats'])==2,'new chat created from /chat')
t.done()
