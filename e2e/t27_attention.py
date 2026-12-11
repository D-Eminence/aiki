"""Home "Needs your attention": work given to a member with a live countdown and the penalty that comes with it, reviews, meetings,
unread messages, a warning bar on other screens, and reminders at each step. The clock in the member's browser is moved forward so the
steps can be seen without waiting for a real deadline."""
from lib import *
tag = str(int(time.time()))
oe, me_ = f'boss{tag}@example.com', f'hand{tag}@example.com'

t = T(); A = t.pg
t.open(); t.signup('Bisi Boss', oe); t.onboard('shop')
wid = A.evaluate('db.cur')
upgrade(t, A, 'plus')
A.evaluate("location.hash='#/settings/members'"); A.wait_for_timeout(800)
A.click('[data-act=invite]'); A.wait_for_timeout(300)
A.fill('#iv2', me_); A.click('button:has-text("Send invitation")'); A.wait_for_timeout(1200)
link = A.input_value('#lk1'); A.click('button:has-text("Done")'); A.wait_for_timeout(300)
cB, B = t.ctx2(390, 844)
B.goto(link); B.wait_for_timeout(1200)
B.fill('#au_n', 'Hamza Hand'); B.fill('#au_p', 'another good pass 77'); B.click('button[type=submit]'); B.wait_for_timeout(2500)
t.ok(B.evaluate('SRV.ready') and B.evaluate('db.cur') == wid, 'member joined the workspace')
t.wait("W().members.some(m=>m.name==='Hamza Hand')", pg=A, label='admin sees Hamza')
hamza = A.evaluate("W().members.find(m=>m.name==='Hamza Hand').id")

# the workspace's penalty for a missed deadline: 5 points and N2,000
A.evaluate("saveRules({late:{on:true,points:5,naira:2000}})"); A.wait_for_timeout(1000)
KEY = "(()=>{const p=tzParts(now(),attTz());return p.y+'-'+pad(p.m)+'-'+pad(p.d)})()"
today = B.evaluate(KEY)
yesterday = B.evaluate(f"(()=>{{const p=tzParts(now()-DAY,attTz());return p.y+'-'+pad(p.m)+'-'+pad(p.d)}})()")

def give(title, who, due=''):
    A.evaluate("location.hash='#/todos'"); A.wait_for_timeout(500)
    A.click('button:has-text("New to-do")'); A.wait_for_timeout(300)
    A.fill('#nt1', title)
    if due: A.fill('#nt4', due)
    A.select_option('#nt5', who)
    A.click('button:has-text("Add to-do")'); A.wait_for_timeout(700)
    t.wait(f"W().todos.some(x=>x.title==={title!r})", pg=A, label='admin has ' + title)

# start with an empty card so that nothing is hidden by what was there before
B.evaluate("location.hash='#/today'"); B.wait_for_timeout(800)
t.ok(B.locator('#att').count() == 0, 'no card when nothing is waiting')
B.evaluate("attTick()"); B.wait_for_timeout(300)   # this device has now been told everything that exists (the first time nothing counts as new)

# ---------- 1. new work shows up as a notification straight away
give('Send the invoices', 'person:' + hamza, today)
t.wait("W().todos.some(x=>x.title==='Send the invoices')", pg=B, label='member receives the invoices to-do')
t.wait("document.querySelector('#toasts .toast')&&document.querySelector('#toasts').innerText.includes('Send the invoices')", pg=B, label='a toast announces the new work')
toast_txt = B.inner_text('#toasts')
t.ok('Bisi Boss gave you' in toast_txt, f'the toast says who gave it ({toast_txt!r})')
give('Old report', 'person:' + hamza, yesterday)
give('Plan the rota', 'person:' + hamza)
give('Shop opens at 8 sharp', 'everyone')
t.wait("W().todos.length>=4", pg=B, label='member has all four')
B.wait_for_timeout(800)

# ---------- 2. the card: countdown, penalty and the order of things
B.evaluate("location.hash='#/today'"); B.wait_for_timeout(900)
B.evaluate("attTick()"); B.wait_for_timeout(300)
t.ok(B.locator('#att').count() == 1, 'the card is on Home')
rows = B.evaluate("[...document.querySelectorAll('#att .att-row')].map(r=>({c:r.className,t:r.innerText.replace(/\\s+/g,' ')}))")
by = lambda s: next((r for r in rows if s in r['t']), None)
t.ok(by('Old report') and 'att-late' in by('Old report')['c'] and 'overdue' in by('Old report')['t'], f"a missed deadline is red and says overdue ({by('Old report')})")
t.ok(by('Old report') and ('Penalty recorded' in by('Old report')['t'] or ('₦2,000' in by('Old report')['t'] and '5 points' in by('Old report')['t'])), 'the missed deadline says what happened or what is charged')
inv = by('Send the invoices')
t.ok(inv and 'left' in inv['t'] and '5 points and ₦2,000' in inv['t'] and 'from Bisi Boss' in inv['t'], f'work due today shows a countdown, who gave it and what missing it costs ({inv})')
t.ok(by('Plan the rota') and 'No deadline' in by('Plan the rota')['t'] and 'Missing it' not in by('Plan the rota')['t'], 'work with no deadline has no countdown and no penalty')
t.ok(by('Shop opens at 8 sharp') and 'for everyone' in by('Shop opens at 8 sharp')['t'] and 'costs' not in by('Shop opens at 8 sharp')['t'], 'work for everyone is listed, with no penalty')
t.ok(rows[0]['t'].startswith('Old report') or 'Old report' in rows[0]['t'], 'the most urgent comes first')
B.screenshot(path=SH + '270_home_attention_phone.png')
t.ok(B.evaluate("document.documentElement.scrollWidth<=window.innerWidth+1"), 'Home with the card fits a 390px phone')

# ---------- 3. move the clock to 2 h 30 min before the day ends: warning bar and reminders
B.evaluate("window.__real=Date.now.bind(Date);window.__skew=0;Date.now=()=>window.__real()+window.__skew")
END = f"attEndOfDay({today!r},attTz())"
def clock(offset_ms):  # make "now" be this long after the end of the due day (negative = before it)
    B.evaluate(f"window.__skew=({END}+({offset_ms}))-window.__real()")
clock(-int(2.5 * 3600 * 1000)); B.evaluate("attTick()"); B.wait_for_timeout(500)
cd = B.evaluate("[...document.querySelectorAll('#att .att-row')].find(r=>r.innerText.includes('Send the invoices')).querySelector('.att-cd').innerText")
t.ok(cd.startswith('2 h') and 'left' in cd, f'countdown moved to about 2 h 30 min ({cd!r})')
t.ok('att-urgent' in B.evaluate("[...document.querySelectorAll('#att .att-row')].find(r=>r.innerText.includes('Send the invoices')).className"), 'under 3 hours is marked urgent')
tt = B.inner_text('#toasts')
t.ok('Send the invoices' in tt and 'due in 2 h' in tt and '₦2,000' in tt, f'the 3-hour reminder says what is due and the penalty ({tt!r})')
B.evaluate("location.hash='#/todos'"); B.wait_for_timeout(900)
SEE = "(()=>{const e=document.querySelector('#att-bar');return e&&!e.hidden&&e.getBoundingClientRect().height>0?e.innerText.replace(/\\\\s+/g,' '):''})()"
strip = B.evaluate(SEE)
t.ok('Send the invoices' in strip and 'left' in strip and 'costs 5 points and ₦2,000' in strip, f'a warning bar follows the member to other screens ({strip!r})')
B.screenshot(path=SH + '271_warning_bar_phone.png')
t.ok(B.evaluate("document.documentElement.scrollWidth<=window.innerWidth+1"), 'the warning bar fits a phone')
B.evaluate("location.hash='#/today'"); B.wait_for_timeout(700)
t.ok(B.evaluate(SEE) == '', 'no duplicate bar on Home, where the card already shows it')
B.evaluate("location.hash='#/files'"); B.wait_for_timeout(700)
B.screenshot(path=SH + '273_files_bar_phone.png')
B.click('#att-bar [data-act=attDismiss]'); B.wait_for_timeout(300)
t.ok('Send the invoices' not in B.evaluate(SEE), 'the warning can be dismissed')

# ---------- 4. unread messages, a meeting and a review show up on Home
room = A.evaluate("POST(WU('/talk/rooms'),{kind:'dm',members:[" + repr(hamza) + "]})")['room']['id']
for i in range(3):
    A.evaluate("POST(WU('/talk/rooms/" + room + "/posts'),{body:'Can you check stock " + str(i) + "?'})")
t.wait("W().talk.unread>=3", pg=B, label='member has unread team messages')
shift = B.evaluate("window.__skew")
real_now = A.evaluate("Date.now()")
when = real_now + min(max(3 * 3600 * 1000, shift + 90 * 60000), 23 * 3600 * 1000)
r = A.evaluate("POST(WU('/calls'),{people:[" + repr(hamza) + "],title:'Weekly review',kind:'video',scheduledFor:" + str(when) + "})")
t.ok(bool(r), 'admin schedules a meeting')
t.wait("(W().calls.upcoming||[]).some(c=>c.title==='Weekly review')", pg=B, label='member receives the meeting in the sync data')
B.evaluate("location.hash='#/today'"); B.wait_for_timeout(900)
B.evaluate("attTick()"); B.wait_for_timeout(300)
txt = B.inner_text('#att')
t.ok('3 unread team messages' in txt, 'unread team messages are listed')
t.ok('Weekly review' in txt and 'set up by Bisi Boss' in txt, 'the meeting is listed with who set it up')
mrow = B.evaluate("[...document.querySelectorAll('#att .att-row')].find(r=>r.innerText.includes('Weekly review')).querySelector('.att-cd').innerText")
t.ok(mrow.startswith('in '), f'the meeting counts down ({mrow!r})')
B.screenshot(path=SH + '272_home_attention_rows.png')
t.ok(B.evaluate("document.documentElement.scrollWidth<=window.innerWidth+1"), 'Home still fits a phone with every kind of row')
B.click('#att .att-row:has-text("Weekly review")'); B.wait_for_timeout(900)
t.ok(B.evaluate("location.hash").startswith('#/call/'), 'a meeting row opens the meeting')
B.evaluate("location.hash='#/today'"); B.wait_for_timeout(500)

# ---------- 5. 50 minutes left, then missed
B.evaluate("document.querySelector('#toasts').innerHTML=''")
clock(-50 * 60000); B.evaluate("attTick()"); B.wait_for_timeout(400)
tt = B.inner_text('#toasts')
t.ok('Send the invoices' in tt and ('due in 4' in tt or 'due in 5' in tt) and ' min' in tt, f'the 1-hour reminder ({tt!r})')
B.evaluate("document.querySelector('#toasts').innerHTML=''")
clock(5 * 60000); B.evaluate("attTick()"); B.wait_for_timeout(400)
tt = B.inner_text('#toasts')
t.ok('Send the invoices' in tt and 'is overdue' in tt, f'the missed-deadline reminder ({tt!r})')
t.ok(B.evaluate("[...document.querySelectorAll('#toasts .toast.err')].some(x=>x.innerText.includes('Send the invoices'))"), 'the missed-deadline reminder is shown as a warning')
B.evaluate("attTick()"); B.wait_for_timeout(300)
t.ok(B.evaluate("[...document.querySelectorAll('#toasts .toast')].filter(x=>x.innerText.includes('Send the invoices')).length") == 1, 'each reminder comes once')
r = B.evaluate("[...document.querySelectorAll('#att .att-row')].find(r=>r.innerText.includes('Send the invoices'))")
row = B.evaluate("(()=>{const r=[...document.querySelectorAll('#att .att-row')].find(r=>r.innerText.includes('Send the invoices'));return r?{c:r.className,t:r.innerText.replace(/\\s+/g,' ')}:null})()")
t.ok(row and 'att-late' in row['c'] and 'overdue' in row['t'], f'the row turns red once the deadline has passed ({row})')

# ---------- 6. a reload does not repeat what was already said
B.reload(); B.wait_for_timeout(3000)
B.evaluate("document.querySelector('#toasts')&&(document.querySelector('#toasts').innerHTML='')")
B.evaluate("attTick()"); B.wait_for_timeout(400)
t.ok(B.evaluate("document.querySelectorAll('#toasts .toast').length") == 0, 'a reload does not repeat reminders or announce old work as new')
A.evaluate("location.hash='#/today'"); A.wait_for_timeout(800)
t.ok(A.locator('#att').count() == 0 or 'Send the invoices' not in A.inner_text('#att'), "the admin's Home does not show work that is not theirs")
t.done()
