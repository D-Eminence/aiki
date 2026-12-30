"""Sharing to Aiki from a phone: the installed app's worker takes a shared screenshot or link, the app sends it once it is
open, and screenshots can also be picked in the app. Claude is pretend."""
from lib import *
import base64, sys

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhWpBeQAAAABJRU5ErkJggg==')
tag = str(int(time.time()))


def until(page, js, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if page.evaluate('()=>(' + js + ')'):
                return
        except Exception:
            pass
        page.wait_for_timeout(300)
    raise AssertionError('timed out waiting for ' + js + ' :: ' + page.inner_text('body')[:2500])


t = T(390, 844, mobile=True); page = t.pg
page.on('response', lambda r: print('RESP', r.status, r.url[-60:]) if 'applications' in r.url else None)
t.open(); t.signup('Ada Obi', f'share{tag}@example.com'); t.onboard('shop')
page.evaluate("location.hash='#/applications'"); page.wait_for_selector('[data-act=apShot]')
until(page, 'navigator.serviceWorker.controller!==null')
with page.expect_file_chooser() as fc:
    page.click('[data-act=apShot]')
fc.value.set_files({'name': 'post.png', 'mimeType': 'image/png', 'buffer': PNG})
until(page, "document.body.innerText.includes('Health Prize 2027')")
t.ok(True, 'a screenshot picked in the app is listed')


def phone_share(words='', picture=None):
    """What the phone does when "Aiki" is chosen in its share list: it posts a form to /share."""
    page.evaluate("""()=>{const f=document.createElement('form');f.method='POST';f.action='/share';f.enctype='multipart/form-data';f.id='shareform';
      for(const [name,type] of [['media','file'],['text','text']]){const i=document.createElement('input');i.type=type;i.name=name;i.id='share_'+name;f.appendChild(i)}
      document.body.appendChild(f)}""")
    if picture:
        page.set_input_files('#share_media', {'name': 'shot.png', 'mimeType': 'image/png', 'buffer': picture})
    page.fill('#share_text', words)
    page.evaluate("document.getElementById('shareform').submit()")


phone_share('https://www.instagram.com/p/xyz/')
until(page, "document.body.innerText.includes('Aiki cannot open this post')")
t.ok('shared=' not in page.url, 'a shared post link is listed and the address is tidied')
phone_share(picture=PNG)
until(page, "document.body.innerText.includes('Already on your list')")
t.ok(True, 'a shared screenshot goes through the share list, and a repeat is noticed')
t.ok(page.evaluate("async()=>(await (await caches.open('shared-inbox')).keys()).length") == 0, 'nothing is left waiting on the phone')
t.shot('43_list')
other = t.ctx.new_page()
t.ctx.route('https://other.example.net/**', lambda r: r.fulfill(status=200, content_type='text/html', body=f'<form method=post action="{BASE}/share" enctype="multipart/form-data"><input name=text value="https://forms.gle/planted"><button>go</button></form>'))
other.goto('https://other.example.net/'); other.click('button'); other.wait_for_timeout(1500)
t.ok(other.evaluate("async()=>(await (await caches.open('shared-inbox')).keys()).length") == 0 and 'planted' not in other.url, 'another website cannot slip something in')
other.close()
page.click('[data-act=apPhone]'); page.wait_for_selector('#ap_key', state='attached')
page.click('button:has-text("Get my key")')
until(page, "document.querySelector('#ap_k')!==null")
t.ok(page.input_value('#ap_k').startswith('Bearer aks.'), 'the iPhone key is shown')
t.shot('43_phone')
sys.exit(0 if t.done() else 1)
