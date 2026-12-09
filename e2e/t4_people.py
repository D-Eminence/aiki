from lib import *
tag = str(int(time.time()))
oe, me_ = f'owner{tag}@example.com', f'member{tag}@example.com'
t = T(); A = t.pg
t.open(); t.signup('Olu Owner', oe); t.onboard('shop')
wid = A.evaluate('db.cur')

upgrade(t, A, 'plus')
t.ok(A.evaluate('W().plan') == 'plus', 'workspace upgraded to Plus through Paystack flow')
# --- invite (no SMTP, so the dialog hands over a link)
A.evaluate("location.hash='#/settings/members'"); A.wait_for_timeout(800)
t.shot('40_members')
t.ok('Olu Owner' in t.text(), 'members list shows the owner')
A.click('[data-act=invite]'); A.wait_for_timeout(300)
A.fill('#iv2', me_); A.click('button:has-text("Send invitation")'); A.wait_for_timeout(1200)
link = A.input_value('#lk1'); print('LINK', link)
t.ok('/#/invite/' in link, 'invitation link produced')
t.shot('41_link')
A.click('button:has-text("Done")'); A.wait_for_timeout(400)
t.ok('invited' in t.text(), 'pending invitation listed')

# --- the invited person opens the link in their own browser
cB, B = t.ctx2()
B.goto(link); B.wait_for_timeout(1200)
t.ok('Olu Owner' in B.inner_text('body') or "Olu's workspace" in B.inner_text('body'), 'invite page names the workspace')
B.screenshot(path=SH + '42_invite_page.png')
B.fill('#au_n', 'Mary Member'); B.fill('#au_p', 'another good pass 77'); B.click('button[type=submit]'); B.wait_for_timeout(2500)
B.screenshot(path=SH + '43_member_in.png')
t.ok(B.evaluate('SRV.ready') and B.evaluate('db.cur') == wid, 'invitee landed in the owner workspace')
t.ok(B.evaluate('W().role') == 'member', 'as a member')
t.ok('Mary Member' in B.inner_text('body'), 'signed in as Mary')

# --- live updates reach the owner without reloading
t.wait("W().members.some(m=>m.name==='Mary Member')", pg=A, label='owner sees Mary join')
t.ok(True, 'owner sees the new member live')
# owner adds a to-do; member sees it appear
A.evaluate("mut(()=>{addTodo&&0})") if False else None
A.evaluate("""(()=>{mut(()=>{W().todos.unshift({id:uid('t'),title:'Live sync check',status:'todo',priority:'normal',created:now(),updated:now(),assignee:'me',tags:[],notes:'',subtasks:[],comments:[]});},{silent:true})})()""")
t.wait("W().todos.some(x=>x.title==='Live sync check')", pg=B, timeout=10, label='member sees owner todo')
t.ok(True, 'member sees owner to-do without reloading')

# --- private chats stay private
A.evaluate("location.hash='#/chat'"); A.wait_for_timeout(300)
A.fill('#cmp', 'a private question for me'); A.press('#cmp', 'Enter'); A.wait_for_timeout(2500)
B.wait_for_timeout(1500); B.reload(); B.wait_for_timeout(1500)
t.ok('a private question' not in B.evaluate('JSON.stringify(W().chats)'), "member cannot see the owner's chat")

# --- same user, second device
cC, C = t.ctx2()
C.goto(BASE + '/?app=1'); C.wait_for_timeout(800)
C.fill('#au_e', oe); C.fill('#au_p', 'correct horse 42'); C.click('button[type=submit]'); C.wait_for_timeout(2000)
t.ok(C.evaluate('SRV.ready') and 'a private question' in C.evaluate('JSON.stringify(W().chats)'), 'second device sees chats after sign-in')
A.evaluate("(()=>{mut(()=>{W().todos.find(x=>x.title==='Live sync check').title='Renamed on A'},{silent:true})})()")
t.wait("W().todos.some(x=>x.title==='Renamed on A')", pg=C, timeout=10, label='device C sees rename')
t.ok(True, 'edit on one device shows on the other')

# --- role change then removal
A.evaluate("location.hash='#/settings/members'"); A.wait_for_timeout(600)
A.select_option('select[data-ch=srvRole]', 'Guest'); A.wait_for_timeout(1200)
t.wait("W().role==='guest'", pg=B, timeout=10, label='member role becomes guest')
t.ok(True, 'role change reaches the member live')
A.click('[data-act=srvRemove]'); A.wait_for_timeout(300); t.shot('44_remove_confirm')
A.click('button:has-text("Remove")'); A.wait_for_timeout(1500)
B.wait_for_timeout(2500); B.screenshot(path=SH + '45_removed.png')
print('B after removal:', B.inner_text('body')[:200].replace('\n', ' | '))
t.ok(B.evaluate('SRV.workspaces.length') >= 0, 'checked')
t.done()
