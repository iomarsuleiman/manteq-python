"""Runs the billing contract against a Manteq sandbox. Usage: billing_contract.py <sdk-root> <base-url>"""
import json
import sys

sys.path.insert(0, sys.argv[1])

from manteq import Manteq  # noqa: E402
from manteq.billing import Billing, BillingSubject  # noqa: E402

m = Manteq("mq_test_python", base_url=sys.argv[2], max_retries=0)
billing = Billing(m)
mona = BillingSubject("user", "py_user_1", "mona@example.com", "Mona")
out = {"before": billing.can(mona, "exports")}
checkout = billing.checkout(mona, {"price_id": "price_pro"})
paid = m.checkouts.pay(checkout["id"], {"customer_email": "mona@example.com", "customer_name": "Mona", "buyer_terms_accepted": True, "card_number": "4242424242424242"})
out["paid"] = paid["status"]
out["after"] = billing.can(mona, "exports")
out["customer"] = billing.ensure_customer(mona)
billing.record_usage(mona, "api_calls", 2, "req_1")
billing.record_usage(mona, "api_calls", 2, "req_1")
out["portal"] = billing.portal(mona)["url"]
out["renamed"] = billing.sync_profile(BillingSubject("user", "py_user_1", "mona@example.com", "Mona Adel"))["name"]
out["unknown_org_seat"] = billing.sync_seat(BillingSubject("organization", "org_none", "o@example.com"), "py_user_2", "add")
acme = BillingSubject("organization", "py_org_1", "billing@acme.example", "Acme")
team = billing.checkout(acme, {"price_id": "price_team", "quantity": 1})
m.checkouts.pay(team["id"], {"customer_email": acme.email, "customer_name": "Acme", "buyer_terms_accepted": True, "card_number": "4242424242424242"})
out["team_subscriptions"] = [s["status"] for s in billing.subscriptions(acme)["data"]]
out["seat_add"] = billing.sync_seat(acme, "Py_User_2", "add")
out["seat_repeat"] = billing.sync_seat(acme, "py_user_2", "add")
out["seat_remove"] = billing.sync_seat(acme, "py_user_2", "remove")
print(json.dumps(out))
