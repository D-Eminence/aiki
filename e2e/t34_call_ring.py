"""A call that starts while Aiki is open rings inside the app, stops when it is answered or ends, and can be switched off or silenced by quiet hours."""
from lib import *
tag = str(int(time.time()))
t = T(1000, 700); A = t.pg
t.open(); t.signup('Ring Tester', f'ring{tag}@example.com'); t.onboard('shop')
A.click('body'); A.wait_for_timeout(300)   # a first tap, like any person would make: browsers only allow sound after it
A.evaluate("""window.__osc=0;const AC=window.AudioContext;const co=AC.prototype.createOscillator;AC.prototype.createOscillator=function(){window.__osc++;return co.apply(this,arguments)};0""")
EMPTY = "{live:[],soon:[],upcoming:[]}"
def call(on=False): return "{live:[{id:'c1',by:'someone-else',byName:'Amina',title:'Standup',kind:'video',n:1,on:%s}],soon:[],upcoming:[]}" % ('true' if on else 'false')
def ring(old, new): A.evaluate(f"callsMetaChanged({old},{new})")
ring(EMPTY, call()); A.wait_for_timeout(300)
t.ok(A.evaluate("RING.id")=='c1' and A.evaluate("window.__osc")>=2, f'a new call rings in the open app ({A.evaluate("window.__osc")} tones started)')
A.wait_for_timeout(3300)
t.ok(A.evaluate("window.__osc")>=4, 'and keeps ringing every few seconds')
ring(call(), call(on=True))
t.ok(A.evaluate("RING.id")is None and A.evaluate("RING.iv") is None, 'joining the call stops the ring')
n = A.evaluate("window.__osc"); A.wait_for_timeout(3500)
t.ok(A.evaluate("window.__osc")==n, 'and it stays quiet')
ring(EMPTY, call()); A.wait_for_timeout(200); ring(call(), EMPTY)
t.ok(A.evaluate("RING.id") is None, 'a call that ends while ringing stops the ring')
# off switch and quiet hours
A.evaluate("db.settings.notif.ring=false"); n = A.evaluate("window.__osc"); ring(EMPTY, call()); A.wait_for_timeout(300)
t.ok(A.evaluate("window.__osc")==n and A.evaluate("RING.id") is None, 'the "Ring for calls" switch turns it off')
A.evaluate("db.settings.notif.ring=true;db.settings.notif.quiet=true;window.__realTz=tzParts;tzParts=()=>({h:23})"); ring(EMPTY, call()); A.wait_for_timeout(300)
t.ok(A.evaluate("window.__osc")==n and A.evaluate("RING.id") is None, 'it stays quiet in quiet hours')
A.evaluate("tzParts=window.__realTz;db.settings.notif.quiet=false")
# the call you start yourself never rings you
ring(EMPTY, call().replace('someone-else', "'+tkMe()+'") if False else "{live:[{id:'c2',by:tkMe(),byName:'Me',title:'Mine',kind:'video',n:1,on:false}],soon:[],upcoming:[]}"); A.wait_for_timeout(300)
t.ok(A.evaluate("RING.id") is None, 'a call you started yourself does not ring you')
# the switch is in Notification settings and saves
A.evaluate("location.hash='#/settings/notifications'"); A.wait_for_timeout(900)
t.ok('Ring for calls' in A.inner_text('body'), 'the settings page has a "Ring for calls" switch')
A.click('[data-act=notifToggle][data-k=ring]'); A.wait_for_timeout(500)
t.ok(A.evaluate("db.settings.notif.ring") is False, "one tap turns it off")
A.screenshot(path=SH + '340_notifications.png')
t.done()
