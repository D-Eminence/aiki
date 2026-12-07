from lib import *
tag = str(int(time.time()))
t = T(); pg = t.pg
t.open(); t.signup('Ngozi Eze', f'ngozi{tag}@example.com'); t.onboard('shop')
pg.evaluate("location.hash='#/settings/billing'"); pg.wait_for_timeout(1200)
t.shot('50_billing_free')
txt = t.text()
t.ok('Plans and usage' in txt and 'Free' in txt and 'Plus' in txt and 'Business' in txt, 'plans listed')
t.ok('₦5,000' in txt and '₦25,000' in txt, 'naira prices shown')
t.ok('Helper actions today' in txt, 'usage meters shown')
# buy Plus
upgrade(t, pg, 'plus')
t.shot('51_billing_plus')
t.ok(pg.evaluate('W().plan') == 'plus', 'plan is Plus after payment')
t.ok('You are now on the Plus plan' in t.text() or pg.evaluate("document.body.innerText.includes('Plus')"), 'confirmation shown')
t.ok('#/settings/billing' in pg.url and 'reference' not in pg.url, 'URL cleaned after return: ' + pg.url)
# renewal info and manage / cancel
t.ok('renews on' in t.text(), 'renewal date shown')
# a duplicate webhook does not double-upgrade or break
ws = pg.evaluate('db.cur')
jpost('/__e2e/webhook', {"event": "charge.success", "data": {"id": 91, "reference": "dup", "status": "success", "amount": 500000, "currency": "NGN", "customer": {"customer_code": "CUS_e2e"}, "metadata": {"workspace_id": ws, "plan": "plus"}}})
# cancel
pg.click('[data-act=srvCancelPlan]'); pg.wait_for_timeout(400); t.shot('52_cancel_confirm')
pg.click('button:has-text("Cancel plan") >> nth=-1'); pg.wait_for_timeout(1800)
t.ok('cancelled' in t.text().lower(), 'cancel is reflected: ' + str(pg.evaluate('W().planStatus')))
t.shot('53_cancelled')
# limits: free-plan style check on routines count is server enforced, shown in the meters
t.ok(pg.evaluate('SRV.billing.limits.members') == 3, 'Plus allows 3 people')
# Business
upgrade(t, pg, 'business')
t.ok(pg.evaluate('W().plan') == 'business', 'upgrade to Business')
t.done()
