# Manteq Python SDK

Official server-side Python SDK for [Manteq by Wareed](https://manteq.wareed.io).

## Quickstart

```python
import os
from manteq import Manteq

client = Manteq(api_key=os.environ["MANTEQ_API_KEY"])

checkout = client.checkouts.create({
    "mode": "subscription",
    "amount": 19900,
    "currency": "EGP",
    "description": "Pro monthly plan",
    "recurring": {"interval": "month", "interval_count": 1},
})
```

## Idempotency for refunds and financial writes

Every `POST` request sends an `Idempotency-Key` within its internal retry loop, **but a separate invocation or restarted worker generates a fresh key unless you pass your own durable key**. Always persist and supply `idempotency_key` on `refunds.create`, `credits.grant`, `unit_credits.grant`, and `checkouts.create`:

```python
client.refunds.create(
    order_id,
    amount=5000,
    reason="Customer requested partial refund",
    idempotency_key=f"refund:{local_refund_id}",
)
```

## Webhook Verification

```python
import os
from manteq import verify_webhook

ok = verify_webhook(
    raw_body=request.body.decode("utf-8"),
    headers=request.headers,
    secret=os.environ["MANTEQ_WEBHOOK_SECRET"],
)
```
