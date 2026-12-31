"""An application that needs the person shows up on their to-do list with a countdown, and leaves it once submitted.
Google Forms and Claude are pretend."""
from lib import *
import sys
from datetime import date, timedelta
tag = str(int(time.time()))
t = T(); pg = t.pg
t.open(); t.signup('Ada Obi', f'due{tag}@example.com'); t.onboard('shop')

pg.click('a.ak-nav[href="#/applications"]'); t.wait("document.querySelector('#ap_add')!==null", label='page')
pg.click('[data-act=apFacts] >> nth=0'); pg.wait_for_timeout(300)
pg.fill('#ap_fa', 'Ada Obi runs a health records project in Nigeria, used by 5 clinics.')
pg.click('.ak-dialog button:has-text("Save")'); pg.wait_for_timeout(900)
pg.fill('#ap_add', 'https://forms.gle/abc123'); pg.click('[data-act=apAdd]')
t.wait("document.body.innerText.includes('Needs your answers')", timeout=30, label='draft with a question')

pg.evaluate("location.hash='#/todos'")
t.wait("document.body.innerText.includes('Answer 1 question: Seed Fund 2027')", timeout=40, label='on the to-do list')
t.ok('Answer 1 question: Seed Fund 2027' in t.text(), 'the application is on the to-do list by itself')
t.shot('49_todos')

# give it a closing date a few days away, the way it would have one from the call
pg.evaluate("""async d=>{const list=await GET(WU('/applications'));const it=list.items[0];
  await api('PATCH',WU('/applications/'+it.id),{deadline:d})}""", (date.today() + timedelta(days=4)).isoformat())
t.wait("W().todos.some(x=>x.application&&x.due)", timeout=40, label='the date reaches the to-do')
pg.evaluate("rerender()"); pg.wait_for_timeout(500)
t.ok('days left' in t.text() or 'day left' in t.text(), 'the to-do counts down')
pg.evaluate("location.hash='#/today'"); pg.wait_for_timeout(900)
body = t.text()
t.ok('Answer 1 question: Seed Fund 2027' in body and ' left' in body, 'Today shows it with the time left')
t.ok('streak' not in pg.inner_text('.att-row >> nth=0').lower(), 'and nothing is said about losing a streak')
t.shot('49_today')
pg.set_viewport_size({'width': 390, 'height': 844}); pg.wait_for_timeout(600)
t.ok(pg.evaluate("document.querySelector('#main').scrollWidth<=document.querySelector('#main').clientWidth+1"), 'fits a phone screen')
t.shot('49_phone')

pg.evaluate("""async()=>{const list=await GET(WU('/applications'));
  await api('PATCH',WU('/applications/'+list.items[0].id),{status:'submitted'})}""")
t.wait("W().todos.some(x=>x.application&&x.status==='done')", timeout=40, label='ticked off')
t.ok(pg.evaluate("W().todos.filter(x=>x.application&&x.status!=='done').length") == 0, 'marking it submitted ticks the to-do off')
sys.exit(0 if t.done() else 1)
