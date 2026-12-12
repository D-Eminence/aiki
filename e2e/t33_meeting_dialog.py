"""The New meeting dialog: the list of people keeps readable rows (it scrolls inside itself, it is not squeezed into overlapping
lines), and several email addresses can be added at once with a live count."""
from lib import *
tag = str(int(time.time()))
t = T(1280, 640); A = t.pg
t.open(); t.signup('Bola Boss', f'mtg{tag}@example.com'); t.onboard('shop')
# a team of six, so the list is longer than the dialog can show (the workspace here only has its owner, so the rest are added to the screen's copy)
A.evaluate("""(()=>{for(let i=1;i<=6;i++)W().members.push({id:'m'+i,uid:'u'+i,name:'Team Member '+i,role:'Member',status:'active'});})()""")
A.evaluate("location.hash='#/calls'"); A.wait_for_selector('[data-act=clMeeting]', timeout=8000)
A.click('[data-act=clMeeting]'); A.wait_for_selector('.ak-dialog #clt', timeout=4000)
A.select_option('#clh', 'later'); A.wait_for_timeout(300)
box = A.evaluate("(()=>{const l=document.getElementById('clpeople'),r=[...l.querySelectorAll('.tk-pick')].map(x=>Math.round(x.getBoundingClientRect().height));return {h:Math.round(l.getBoundingClientRect().height),rows:r,sh:l.scrollHeight}})()")
t.ok(len(box['rows']) == 6 and min(box['rows']) >= 44, f'every person has a full-height row, none squashed ({box["rows"]})')
t.ok(box['h'] >= 150, f'the list has room to be read ({box["h"]} px)')
ov = A.evaluate("""(()=>{const rs=[...document.querySelectorAll('#clpeople .tk-pick')].map(x=>x.getBoundingClientRect());for(let i=1;i<rs.length;i++)if(rs[i].top<rs[i-1].bottom-1)return true;return false})()""")
t.ok(not ov, 'the rows do not overlap each other')
A.screenshot(path=SH + '330_meeting_people.png')
# several addresses at once, with a live count
A.fill('#cle', 'a@example.com, b@example.com\nc@example.net')
t.ok('3 addresses' in A.inner_text('#clec'), f'the count says 3 addresses ({A.inner_text("#clec")!r})')
A.fill('#cle', 'a@example.com, b@exam')
A.fill('#cle', 'a@example.com, b@exam, ')
t.ok(not A.evaluate("document.getElementById('clee').hidden") and 'b@exam' in A.inner_text('#clee'), 'a wrong address is flagged once it is finished')
A.fill('#cle', ','.join(f'p{i}@example.com' for i in range(31)))
A.fill('#clt', 'Big meeting'); A.click('#clgo'); A.wait_for_timeout(400)
t.ok('Up to 30' in A.inner_text('#toasts') and A.locator('.ak-dialog').count() == 1, 'more than 30 addresses is refused with a clear message')
A.screenshot(path=SH + '331_meeting_emails.png')
t.done()
