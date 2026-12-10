import json
import sys

sys.path.insert(0, sys.argv[1])
from manteq import Manteq

sent = []

def transport(method, url, headers, body):
    sent.append({"method": method, "url": url, "body": json.loads(body) if body else None})
    return 200, b"{}"

m = Manteq(api_key="mq_test_x", base_url="https://m.example", transport=transport)
i = "x_123"
m.checkouts.create({"price_id": "price_1", "quantity": 1, "customer_email": "a@b.c", "customer_reference": "u", "success_url": "https://a.example", "metadata": {}})
m.checkouts.create({"line_items": [{"price_id": "p", "quantity": 2}], "coupon_code": "C"})
m.checkouts.get(i)
m.checkouts.pay(i, {"customer_email": "a@b.c", "customer_name": "Ab", "buyer_terms_accepted": True, "method": "card", "return_url": "https://a.example", "locale": "ar", "recurring_consent": True, "test_outcome": "succeeded"})
m.checkouts.embed_session(i, "https://shop.example")
m.products.list(); m.products.get(i); m.products.create({"name": "p", "amount": 100, "currency": "EGP"})
m.coupons.list(); m.coupons.create({"code": "SAVE10", "percent_off": 10})
m.usage.meters(); m.usage.create_meter({"key": "k", "name": "n", "aggregation": "sum", "unit_label": "u"}); m.usage.record([{"meter": "k", "event_id": "e", "customer_id": "c", "quantity": 1}])
m.pricing_tables.get(i)
m.orders.list(limit=5); m.orders.get(i)
m.refunds.list(i); m.refunds.create(i, 100, "Duplicate charge")
m.customers.create("user_1", "a@b.c", name="A"); m.customers.get(i); m.customers.update(i, {"email": "a@b.c", "name": None}); m.customers.delete(i)
m.customer_portal.create_session("cus_1", return_url="https://a.example")
m.credits.get(i); m.credits.grant(i, {"amount": 1, "reason": "Thanks", "expires_at": "2027-01-01T00:00:00Z"})
m.unit_credits.get(i); m.unit_credits.grant(i, {"meter": "k", "quantity": 5, "reason": "Bonus", "expires_at": "2027-01-01T00:00:00Z"})
m.events.list(type="order.paid", limit=10, starting_after="evt_1"); m.events.get(i); m.events.redeliver(i, endpoint_id="whe_1"); m.events.catalog()
m.embed_origins.list(); m.embed_origins.create("https://shop.example"); m.embed_origins.verify(i); m.embed_origins.revoke(i)
m.licenses.list(customer_id="cus_1", limit=5, starting_after="lic_1"); m.licenses.get(i); m.licenses.revoke(i, "Shared"); m.licenses.restore(i)
m.licenses.validate("MQL-A", instance_id="m1"); m.licenses.activate("MQL-A", "m1", label="Laptop"); m.licenses.deactivate("MQL-A", "m1")
m.features.list(); m.features.create({"key": "k", "name": "n", "description": "d", "type": "limit"})
m.entitlements.check("f", customer_reference="r"); m.entitlements.for_customer(i)
m.entitlements.grant_override({"customer_id": "c", "feature": "f", "allowed": True, "limit": None, "expires_at": None, "reason": "Support"})
m.subscriptions.list(status="active", customer_id="c", limit=5, starting_after="sub_1"); m.subscriptions.get(i)
m.subscriptions.cancel(i, at_period_end=False); m.subscriptions.resume(i); m.subscriptions.pause(i); m.subscriptions.unpause(i)
m.subscriptions.change_preview(i, {"price_id": "p", "quantity": 2}); m.subscriptions.change(i, {"price_id": "p", "quantity": 2, "success_url": "https://a.example"})
m.subscriptions.payment_method_update_session(i, success_url="https://a.example"); m.subscriptions.invoices(i)
m.subscriptions.seats(i, assignee="a@b.c"); m.subscriptions.assign_seat(i, "a@b.c"); m.subscriptions.release_seat(i, "seat_1")
m.invoices.get(i)
m.organizations.list(limit=5, starting_after="org_x"); m.organizations.get(i)
m.organizations.create({"name": "Child", "type": "business", "external_reference": "e", "representative_email": "a@b.c", "requested_permissions": ["orders:read"]})
m.organizations.resend_claim_link(i, "a@b.c")
m.onboarding_sessions.create({"sections": ["verification"], "return_url": "https://a.example"})
m.verification.get(); m.business_profile.prepare({"legal_name": "L", "phone": "+201", "address_line": "Street 1", "city": "Cairo", "tax_id": "T"})
m.payouts.get(); m.payouts.account(); m.legal.get(); m.versions.get()
print(json.dumps(sent))
