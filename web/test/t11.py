import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib import *
t=T(); pg=t.pg; t.open(); t.onboard()
pg.evaluate('location.hash="#/todos"'); pg.wait_for_timeout(250)
pg.evaluate("(()=>{const o=Storage.prototype.setItem;window.__full=true;Storage.prototype.setItem=function(k,v){if(window.__full&&k.indexOf('aiki')===0)throw new DOMException('full','QuotaExceededError');return o.call(this,k,v)};return 1})()")
pg.click('.page .pagehead [data-act=newTodo]'); pg.wait_for_timeout(250); pg.fill('#nt1','Quota test'); pg.keyboard.press('Enter'); pg.wait_for_timeout(500)
txt=pg.inner_text('#toasts'); print('   toast:',txt.replace('\n',' | ')[:200]); t.ok(txt.strip()!='' ,'a message is shown when storage is full')
t.ok(pg.query_selector('.app') is not None,'app still alive after quota error')
# empty states
pg.evaluate("localStorage.clear()")
t.done()
