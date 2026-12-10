import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib import *
t=T(); t.open(); t.onboard(); pg=t.pg
# ---- HELPERS
pg.evaluate('location.hash="#/helpers"'); pg.wait_for_timeout(300)
pg.click('.page .pagehead [data-act=newHelper]'); pg.wait_for_timeout(200); pg.fill('#hf_n','Invoice chaser'); pg.fill('#hf_j','Chases invoices'); pg.click('.ak-dialog >> text=Create helper'); pg.wait_for_timeout(400)
t.ok('#/helpers/' in pg.url and 'Invoice chaser' in pg.inner_text('h1'),'helper created + page opens')
hs=t.ws()['helpers']; h=[x for x in hs if x['name']=='Invoice chaser'][0]; print('   abilities:',h['abilities'])
pg.click('[data-act=helperAbil][data-a=routine]'); pg.wait_for_timeout(200); h=[x for x in t.ws()['helpers'] if x['name']=='Invoice chaser'][0]; t.ok('routine' in h['abilities'],'ability toggled on')
t.ok(pg.is_disabled('[data-act=helperAbil][data-a=payments]'),'unfinished abilities disabled (coming soon)')
pg.fill('textarea[data-ch=helperInstr]','Be brief'); pg.press('textarea[data-ch=helperInstr]','Tab'); pg.wait_for_timeout(200); t.ok([x for x in t.ws()['helpers'] if x['name']=='Invoice chaser'][0]['instr']=='Be brief','instructions saved')
# ability gating in chat
pg.click('[data-act=helperAbil][data-a=todo]'); pg.wait_for_timeout(100)
pg.click('[data-act=chatWith]'); pg.wait_for_timeout(300); t.chat('Add a to-do to call Kemi'); lh=t.last_helper(); t.ok("can't do that yet" in lh and 'Manage to-dos' in lh,'disabled ability blocks action honestly: '+lh.replace('\n',' ')[:140])
t.ok(len([x for x in t.ws()['todos'] if 'Kemi' in x['title']])==0,'no to-do created when ability off')
# abilities page
pg.evaluate('location.hash="#/abilities"'); pg.wait_for_timeout(250); pg.click('[data-act=newAbility]'); pg.fill('#na_n','Write in Hausa'); pg.fill('#na_d','Write customer messages in Hausa'); pg.click('.ak-dialog >> text=Add ability'); pg.wait_for_timeout(250)
t.ok(len(t.ws()['customAbilities'])==1,'custom ability added'); 
pg.check('input[data-h="aiki"][data-a=email]') if False else None
cb=pg.locator('input[data-ch=abilCheck][data-a=write_doc]').nth(1); cb.check(); pg.wait_for_timeout(150); t.ok('write_doc' in [x for x in t.ws()['helpers'] if x['name']=='Invoice chaser'][0]['abilities'],'matrix checkbox toggles ability')
t.shot('abilities')
# ---- APPS
pg.evaluate('location.hash="#/apps"'); pg.wait_for_timeout(250); pg.click('[data-act=appTab][data-v=workspace]'); pg.wait_for_timeout(150)
pg.click('[data-act=appConnect][data-id=slack]'); pg.wait_for_timeout(150); pg.fill('#ca_a','team@shop.ng'); pg.click('text=Connect (demo)'); pg.wait_for_timeout(300)
a=t.ws()['apps'].get('slack'); t.ok(a and a['scope']=='workspace' and a['account']=='team@shop.ng','slack connected workspace scope')
pg.click('[data-act=appManage][data-id=slack]'); pg.wait_for_timeout(150); t.ok('Disconnect' in pg.inner_text('.ak-dialog'),'manage dialog'); pg.click('.ak-dialog >> text=Disconnect'); pg.wait_for_timeout(300); t.ok('slack' not in t.ws()['apps'],'disconnected')
pg.fill('input[data-in=appQ]','pay'); pg.wait_for_timeout(150); t.ok(pg.locator('.ak-app').count()==2,'app search '+str(pg.locator('.ak-app').count()))
pg.evaluate("(()=>{W().apps.gmail={state:'on',at:now()-40*DAY,scope:'personal',account:''};save();rerender()})()"); pg.fill('input[data-in=appQ]',''); pg.wait_for_timeout(300); pg.evaluate('location.hash="#/apps"'); pg.wait_for_timeout(300)
t.ok('Needs reconnecting' in pg.inner_text('#apps-body'),'30-day-old connection flagged'); t.shot('apps')
# ---- SPACES
pg.evaluate('location.hash="#/spaces"'); pg.wait_for_timeout(250); pg.click('.page .pagehead [data-act=newSpace]'); pg.fill('#sp_n','Shop floor'); pg.fill('#sp_d','Daily running'); pg.click('.ak-dialog >> text=Create space'); pg.wait_for_timeout(400)
t.ok('Shop floor' in pg.inner_text('h1'),'space created + opens')
pg.click('.page .pagehead [data-act=newTodo]'); pg.wait_for_timeout(200); pg.fill('#nt1','Mop the floor'); pg.click('.ak-dialog >> text=Add to-do'); pg.wait_for_timeout(300)
t.ok(any(x['title']=='Mop the floor' and x['space'] for x in t.ws()['todos']) and 'Mop the floor' in pg.inner_text('.page'),'todo created inside space')
# invite -> add to space
pg.click('#usercard'); pg.wait_for_timeout(150); pg.click('.pop [data-act=invite]'); pg.wait_for_timeout(150); pg.fill('#iv1','Tunde Bello'); pg.fill('#iv2','tunde@example.com'); pg.click('.ak-dialog >> text=Add to workspace'); pg.wait_for_timeout(300)
t.ok(len(t.ws()['members'])==2,'member invited (local)'); pg.evaluate('location.hash="#/spaces"'); pg.wait_for_timeout(200); pg.click('article a[href^="#/spaces/"]'); pg.wait_for_timeout(250)
pg.select_option('#sp_add','' if False else t.ws()['members'][1]['id']); pg.click('[data-act=spAdd]'); pg.wait_for_timeout(250); t.ok('Tunde Bello' in pg.inner_text('.members'),'member added to space'); t.shot('space')
# assign todo to Tunde
pg.evaluate('location.hash="#/todos"'); pg.wait_for_timeout(250); pg.click('.ak-task:has-text("Mop the floor")'); pg.wait_for_timeout(250); pg.select_option('#dt_who',value='person:'+t.ws()['members'][1]['id']); pg.wait_for_timeout(200)
t.ok(t.ws()['todos'][0]['assignee']['type']=='person' or any(x['title']=='Mop the floor' and x['assignee'] and x['assignee']['type']=='person' for x in t.ws()['todos']),'assign todo to member'); pg.keyboard.press('Escape')
# ---- SETTINGS
pg.evaluate('location.hash="#/settings/profile"'); pg.wait_for_timeout(250); pg.fill('#pf_n','Ibrahim U'); pg.press('#pf_n','Tab'); pg.wait_for_timeout(200); t.ok(t.state()['user']['name']=='Ibrahim U' and 'Ibrahim U' in pg.inner_text('#usercard'),'profile name saved + sidebar updated')
pg.fill('#pf_e','bad'); pg.press('#pf_e','Tab'); pg.wait_for_timeout(150); t.ok(t.state()['user']['email']=='','invalid email rejected')
pg.evaluate('location.hash="#/settings/appearance"'); pg.wait_for_timeout(250); pg.click('[data-act=theme][data-v=dark]'); pg.wait_for_timeout(200); t.ok(pg.evaluate('document.documentElement.dataset.theme')=='dark','dark theme applied'); t.shot('dark_settings')
pg.evaluate('location.hash="#/today"'); pg.wait_for_timeout(300); t.shot('dark_today'); pg.evaluate('location.hash="#/chat"'); pg.wait_for_timeout(300); t.shot('dark_chat'); pg.evaluate('location.hash="#/todos"'); pg.wait_for_timeout(300); t.shot('dark_todos')
pg.evaluate('location.hash="#/settings/appearance"'); pg.click('[data-act=theme][data-v=light]')
pg.evaluate('location.hash="#/settings/billing"'); pg.wait_for_timeout(250); pg.click('[data-act=setPlan][data-id=plus]'); pg.wait_for_timeout(200); t.ok(t.state()['settings']['plan']=='plus','plan switch (demo)')
pg.evaluate('location.hash="#/settings/members"'); pg.wait_for_timeout(250); t.ok('Tunde Bello' in pg.inner_text('.members'),'members tab lists invited')
pg.evaluate('location.hash="#/settings/data"'); pg.wait_for_timeout(300)
with pg.expect_download() as d: pg.click('[data-act=dataExport]')
d.value.save_as('/tmp/aiki_export.json'); import json as J; ex=J.load(open('/tmp/aiki_export.json')); t.ok(ex['v']==1 and ex['settings']['apiKey']=='' ,'export valid, key excluded')
pg.evaluate("(()=>{db.settings.apiKey='sk-ant-test';save()})()")
pg.evaluate('location.hash="#/settings/data"'); pg.wait_for_timeout(200)
pg.set_input_files('#impf','/tmp/aiki_export.json'); pg.wait_for_timeout(250); pg.click('.ak-dialog >> text=Replace my data'); pg.wait_for_timeout(400); t.ok(t.state()['settings']['apiKey']=='sk-ant-test','import keeps local api key')
pg.evaluate("(()=>{db.settings.apiKey='';save()})()")
pg.evaluate('location.hash="#/settings/notifications"'); pg.wait_for_timeout(250); pg.click('[data-act=notifToggle][data-k=quiet]'); pg.wait_for_timeout(200); t.ok(t.state()['settings']['notif']['quiet']==True,'quiet hours toggle')
# ---- PALETTE
pg.evaluate('location.hash="#/today"'); pg.wait_for_timeout(250); pg.keyboard.press('Control+k'); pg.wait_for_timeout(200); t.ok(pg.query_selector('.palette') is not None,'Ctrl+K opens palette'); pg.keyboard.type('sales'); pg.wait_for_timeout(150); t.shot('palette'); pg.keyboard.press('Enter'); pg.wait_for_timeout(400); t.ok(pg.query_selector('.palette') is None,'palette closes on run')
pg.evaluate('document.activeElement.blur()'); pg.keyboard.press('/'); pg.wait_for_timeout(200); t.ok(pg.query_selector('.palette') is not None,'/ opens palette'); pg.keyboard.press('Escape')
# ---- sign out / back
pg.click('#usercard'); pg.click('.pop [data-act=signOut]'); pg.wait_for_timeout(300); t.ok('Welcome back' in pg.inner_text('h1'),'sign-out screen'); t.shot('welcome_back'); pg.click('[data-act=signIn]'); pg.wait_for_timeout(400); t.ok(pg.query_selector('.app') is not None,'sign back in')
# reload persistence
pg.reload(); pg.wait_for_timeout(500); t.ok(pg.query_selector('.app') is not None and 'Ibrahim' in pg.inner_text('#usercard'),'state persists after reload')
t.done()
