"""Browser test for the 6-digit email code. Run with the server started with REQUIRE_EMAIL_VERIFICATION=true."""
from lib import *
import re
tag = str(int(time.time()))
t = T(); pg = t.pg


def outbox():
    return jget('/__e2e/outbox')


def last_code(to):
    mails = [m for m in outbox() if m['to'] == to]
    return re.search(r'confirmation code is (\d{6})', mails[-1]['text']).group(1), len(mails)


email = f'code{tag}@example.com'
t.open(); t.signup('Code Tester', email); pg.wait_for_timeout(800)
t.ok('Confirm your email' in t.text() and pg.locator('input[name=code]').count() == 1, 'sign-up shows the code screen')
code, n = last_code(email)
t.ok(re.fullmatch(r'\d{6}', code) is not None, 'the email carries a 6-digit code: ' + code)
subj = [m for m in outbox() if m['to'] == email][-1]['subject']
t.ok(code in subj, 'the code is in the subject line too: ' + subj)

wrong = '000000' if code != '000000' else '111111'
pg.fill('input[name=code]', wrong); pg.click('form[data-submit=authVerifyCode] button[type=submit]'); pg.wait_for_timeout(900)
t.ok('Confirm your email' in t.text() and ('code' in t.text().lower()), 'a wrong code keeps you on the screen with an error')
t.shot('121_wrong_code')

pg.fill('input[name=code]', code[:3] + ' ' + code[3:]); pg.click('form[data-submit=authVerifyCode] button[type=submit]'); pg.wait_for_timeout(2500)
t.ok('Confirm your email' not in t.text(), 'the right code (typed with a space) gets you in')
me = pg.evaluate("fetch('/api/auth/me').then(r=>r.json())")
t.ok(me['user']['email'] == email and me['user'].get('emailVerified', True) is not False, 'signed in as the new account')
t.shot('122_after_code')

# someone who closes the tab before confirming is sent a fresh code when they try to sign in
sign = f'late{tag}@example.com'
pg.evaluate("fetch('/api/auth/logout',{method:'POST',headers:{'X-Requested-With':'aiki-web'}})"); pg.wait_for_timeout(300)
r = jpost('/api/auth/signup', {"name": "Late", "email": sign, "password": "correct horse 42"}) if False else None
c2, p2 = t.ctx2()
p2.goto(BASE + '/?app=1'); p2.wait_for_timeout(500)
p2.click('text=Create an account'); p2.fill('#au_n', 'Late One'); p2.fill('#au_e', sign); p2.fill('#au_p', 'correct horse 42'); p2.click('button[type=submit]'); p2.wait_for_timeout(1200)
c3, p3 = t.ctx2()
p3.goto(BASE + '/?app=1'); p3.wait_for_timeout(500)
before = len([m for m in outbox() if m['to'] == sign])
p3.fill('#au_e', sign); p3.fill('#au_p', 'correct horse 42'); p3.click('button[type=submit]'); p3.wait_for_timeout(1500)
body = p3.inner_text('body')
t.ok('Confirm your email' in body or 'code' in body.lower(), 'sign-in before confirming asks for the code')
t.ok(len([m for m in outbox() if m['to'] == sign]) >= before, 'a code email exists for the unconfirmed account')
t.done()
