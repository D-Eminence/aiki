"""The welcome page at the home address: how it looks on a desktop and a phone, and who still goes straight to the app."""
from lib import *
tag = str(int(time.time()))

# desktop
t = T(vw=1440, vh=900); pg = t.pg
pg.goto(BASE + '/'); pg.wait_for_timeout(700)
t.ok(pg.locator('h1').inner_text().replace('\n', ' ').strip() == 'Say it once. Get it done.', 'desktop: the headline is there')
w = pg.evaluate('document.documentElement.scrollWidth'); t.ok(w <= 1441, f'desktop: no sideways scroll ({w}px)')
fonts = pg.evaluate("document.fonts.check('700 40px \"Bricolage Grotesque\"')"); t.ok(fonts, 'desktop: the display font loaded')
pg.screenshot(path=SH + '140_landing_desktop.png', full_page=True)
pg.screenshot(path=SH + '140_landing_desktop_top.png')
# the buttons lead into the app
pg.click('header >> text=Start free'); pg.wait_for_timeout(900)
t.ok('app=1' in pg.url and pg.locator('#au_e').count() == 1, 'Start free opens the sign-in screen')
# a link with a #/ address (reset, verify, invite) opens the app, not the welcome page
pg.context.clear_cookies()
pg.goto(BASE + '/#/login'); pg.wait_for_timeout(900)
t.ok(pg.locator('#au_e').count() == 1 and 'app=1' in pg.url, 'a #/ link opens the app')
pg.goto(BASE + '/#how'); pg.wait_for_timeout(500)
t.ok(pg.locator('h1').count() == 1 and pg.locator('#au_e').count() == 0, 'an in-page link such as #how stays on the welcome page')
done_ok = t.done()

# phone
t = T(vw=390, vh=844, mobile=True); pg = t.pg
pg.goto(BASE + '/'); pg.wait_for_timeout(700)
w = pg.evaluate('document.documentElement.scrollWidth'); t.ok(w <= 391, f'phone: no sideways scroll ({w}px)')
small = pg.evaluate("""[...document.querySelectorAll('a.btn,.links a,footer nav a')].filter(e=>e.offsetParent&&(e.getBoundingClientRect().height<44)).map(e=>e.textContent.trim())""")
t.ok(not small, f'phone: every link and button is at least 44px tall {small}')
pg.screenshot(path=SH + '141_landing_phone.png', full_page=True)
# signing in marks the browser, so "/" opens the app next time; signing out clears it
t.open(); t.signup('Sade Bello', f'sade{tag}@example.com'); t.onboard('shop')
t.ok('aiki_in=1' in pg.evaluate('document.cookie'), 'signing in sets the hint cookie')
pg.goto(BASE + '/'); pg.wait_for_timeout(1500)
t.ok('Good ' in pg.inner_text('body') or 'Open to-dos' in pg.inner_text('body'), 'a signed-in browser opens the app at "/"')
pg.locator('.ak-tab', has_text='More').first.click(); pg.wait_for_timeout(500)
pg.get_by_role('button', name='Sign out').first.click(); pg.wait_for_timeout(1200)
t.ok('aiki_in=1' not in pg.evaluate('document.cookie'), 'signing out clears the hint cookie')
pg.goto(BASE + '/'); pg.wait_for_timeout(700)
t.ok(pg.locator('h1').inner_text().replace('\n', ' ').strip() == 'Say it once. Get it done.', 'after signing out, "/" shows the welcome page again')
ok = t.done()
raise SystemExit(0 if (ok and done_ok) else 1)
