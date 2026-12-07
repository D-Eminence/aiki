from lib import *
tag = str(int(time.time()))
t = T(vw=390, vh=844, mobile=True); pg = t.pg
t.open(); t.shot('80_m_gate')
t.signup('Sade Bello', f'sade{tag}@example.com'); t.shot('81_m_onb'); t.onboard('shop'); t.shot('82_m_today')
w = pg.evaluate('document.documentElement.scrollWidth'); t.ok(w <= 391, f'no sideways scroll on Today ({w}px)')
for route, shot in (('chat', '83_m_chat'), ('settings/billing', '84_m_billing'), ('settings/members', '85_m_members'), ('apps', '86_m_apps'), ('settings/security', '87_m_security'), ('settings/developer', '88_m_ai')):
    pg.evaluate(f"location.hash='#/{route}'"); pg.wait_for_timeout(900); t.shot(shot)
    w = pg.evaluate('document.documentElement.scrollWidth'); t.ok(w <= 391, f'no sideways scroll on {route} ({w}px)')
t.done()
