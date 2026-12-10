import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
import os
TD=os.path.dirname(os.path.abspath(__file__))
from lib import *
t=T(); t.open(); t.onboard(); pg=t.pg
pg.set_input_files('input#fileinp',[]) if pg.query_selector('input#fileinp') else None
pg.evaluate('location.hash="#/files"'); pg.wait_for_timeout(300); pg.set_input_files('#fileinp',[TD+'/notes.txt']); pg.wait_for_timeout(500)
pg.evaluate('location.hash="#/chat"'); pg.wait_for_timeout(250); t.chat('Summarise notes.txt'); lh=t.last_helper(); t.ok('words' in lh and 'market stall' in lh,'helper reads uploaded txt: '+lh.replace('\n',' ')[:200])
# attach via + menu from Files list
pg.click('[data-act=newChat]'); pg.wait_for_timeout(200); pg.click('[data-act=addMenu]'); pg.wait_for_timeout(150); t.ok('notes.txt' in pg.inner_text('.pop'),'add menu lists files'); pg.click('.pop >> text=notes.txt'); pg.wait_for_timeout(100)
t.ok(pg.query_selector('.att-row .attach') is not None,'attachment chip'); pg.fill('#cmp','what is in this'); pg.press('#cmp','Enter'); pg.wait_for_timeout(200); t.idle(); t.ok('words' in t.last_helper(),'attached file analysed')
# ---- ROUTINES
pg.evaluate('location.hash="#/routines"'); pg.wait_for_timeout(300)
n0=len(t.ws()['routines'])
pg.click('.page .pagehead [data-act=newRoutine]'); pg.wait_for_timeout(200); pg.fill('#rt_n','Weekly plan'); pg.fill('#rt_p','Plan my day from my to-dos.'); pg.select_option('#rt_f','weekly'); pg.wait_for_timeout(100)
t.ok(not pg.is_hidden('#rt_days')==True,'weekly days visible'); pg.click('#rt_days button[data-d="3"]'); pg.fill('#rt_t','07:30'); pg.click('.ak-dialog >> text=Create routine'); pg.wait_for_timeout(300)
r=t.ws()['routines'][0]; t.ok(len(t.ws()['routines'])==n0+1 and r['freq']=='weekly' and sorted(r['days'])==[1,3] and r['time']=='07:30','routine saved w/ days '+str(r['days'])+' '+r['time'])
pg.click('article:has-text("Weekly plan") [data-act=rtRun]'); pg.wait_for_timeout(1500); t.idle()
r=t.ws()['routines'][0]; t.ok(len(r['runs'])==1 and r['runs'][0]['ok'],'routine ran: '+str(r['runs'][:1]))
ib=[i for i in t.ws()['inbox'] if i['title']=='Weekly plan']; t.ok(len(ib)==1 and 'plan' in ib[0]['thread'][0]['text'].lower(),'result delivered to Inbox')
pg.click('article:has-text("Monday sales summary") [data-act=rtRun]'); pg.wait_for_timeout(1500)
ib=[i for i in t.ws()['inbox'] if i['title'].startswith('Monday sales')]; t.ok(len(ib)==1 and '24 rows' in ib[0]['thread'][0]['text'],'sales routine produced real analysis')
pg.click('article:has-text("End-of-day") [data-act=rtRun]'); pg.wait_for_timeout(1000)
ib=[i for i in t.ws()['inbox'] if i['title'].startswith('End-of-day')]; t.ok(len(ib)==1 and 'Reminder' in ib[0]['thread'][0]['text'],'reminder routine -> inbox reminder')
t.ok(len(t.ws()['routines'])==n0+1,'running routines does not create more routines')
pg.click('article:has-text("Weekly plan") [data-act=rtToggle]'); pg.wait_for_timeout(150); t.ok(t.ws()['routines'][0]['on']==False,'toggle off')
pg.click('article:has-text("Weekly plan") [data-act=rtHistory]'); pg.wait_for_timeout(150); t.ok('Ran' in pg.inner_text('.ak-dialog'),'history dialog'); pg.keyboard.press('Escape')
pg.click('article:has-text("Weekly plan") [data-act=rtEdit]'); pg.wait_for_timeout(150); pg.fill('#rt_n','Weekly plan v2'); pg.click('.ak-dialog >> text=Save routine'); pg.wait_for_timeout(200); t.ok(t.ws()['routines'][0]['name']=='Weekly plan v2','edit routine')
t.shot('routines_after')
# scheduler: force a routine due & tick
pg.evaluate("(()=>{const r=W().routines.find(x=>x.name==='Weekly plan v2');r.on=true;r.next=now()-1000;save()})()"); pg.evaluate('schedTick()'); pg.wait_for_timeout(1500); t.idle()
r=t.ws()['routines'][0]; t.ok(len(r['runs'])==2 and r['next']>0,'scheduler tick ran due routine')
pg.evaluate("(()=>{const r=W().routines.find(x=>x.name==='Weekly plan v2');r.next=now()-5*3600e3;save()})()"); pg.evaluate('schedTick()'); pg.wait_for_timeout(300)
r=t.ws()['routines'][0]; t.ok(r['runs'][0].get('missed')==True,'long-overdue routine recorded as Missed, not run')
# ---- INBOX
pg.evaluate('location.hash="#/inbox"'); pg.wait_for_timeout(300); t.shot('inbox'); n=pg.locator('.ak-thread-li').count(); t.ok(n>=4,'inbox threads '+str(n))
pg.click('.ak-thread-li >> text=Monday sales'); pg.wait_for_timeout(300); t.ok('24 rows' in pg.inner_text('.ak-thread'),'open thread shows result')
pg.fill('#inbox_q','why is that lower'); pg.click('[data-act=inboxAsk]'); pg.wait_for_timeout(500); t.idle(); t.ok('#/chat/' in pg.url,'follow-up opens chat')
# approval from inbox
pg.evaluate('location.hash="#/chat"'); pg.wait_for_timeout(250); t.chat('Email Amina at amina@example.com about the delivery saying it arrives Friday')
ap=t.ws()['approvals'][0]; t.ok(ap['to']=='amina@example.com' and ap['toName'].lower().startswith('amina'),'email parsed w/ address: '+str({k:ap[k] for k in ('to','toName','subject','body')}))
pg.evaluate('location.hash="#/inbox"'); pg.wait_for_timeout(300); pg.click('.ak-thread-li >> text=Approve email'); pg.wait_for_timeout(300); t.ok(pg.query_selector('.ak-thread .ak-approval') is not None,'approval card in inbox'); 
pg.click('.ak-thread [data-act=apNo]'); pg.wait_for_timeout(300); t.ok(t.ws()['approvals'][0]['state']=='declined','declined from inbox')
pg.click('[data-act=inboxFilter][data-v=unread]'); pg.wait_for_timeout(200)
pg.click('[data-act=inboxFilter][data-v=all]'); pg.wait_for_timeout(200)
t.done()
