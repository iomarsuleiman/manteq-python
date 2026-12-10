import base64
import hashlib
import hmac
import json
import time
import unittest

from manteq import Manteq, ManteqApiError, verify_webhook

def recorder(status=200, payload=None):
    calls = []

    def transport(method, url, headers, body):
        calls.append({"method": method, "url": url, "headers": headers, "body": json.loads(body) if body else None})
        return status, json.dumps(payload if payload is not None else {}).encode()

    return calls, transport

SECRET = "whsec_" + base64.b64encode(b"python-test-secret").decode()

def sign(body, msg_id="msg_1", ts=None):
    ts = ts or int(time.time())
    key = base64.b64decode(SECRET[len("whsec_"):])
    sig = base64.b64encode(hmac.new(key, f"{msg_id}.{ts}.{body}".encode(), hashlib.sha256).digest()).decode()
    return {"webhook-id": msg_id, "webhook-timestamp": str(ts), "Webhook-Signature": f"v1,{sig}"}

class ClientTest(unittest.TestCase):
    def test_posts_are_idempotent_and_identify_the_sdk(self):
        calls, transport = recorder(201, {"id": "co_1"})
        m = Manteq(api_key="mq_test_x", base_url="https://m.example", transport=transport)
        m.checkouts.create({"price_id": "price_1"}, idempotency_key="retry-1")
        h = calls[0]["headers"]
        self.assertEqual(calls[0]["url"], "https://m.example/api/v1/checkouts")
        self.assertEqual(h["Idempotency-Key"], "retry-1")
        self.assertEqual(h["Authorization"], "Bearer mq_test_x")
        self.assertTrue(h["Manteq-SDK"].startswith("manteq-python/"))

    def test_errors_carry_the_stable_code(self):
        _, transport = recorder(409, {"error": {"code": "seats_full", "message": "Every seat is taken.", "param": None}})
        m = Manteq(api_key="mq_test_x", transport=transport)
        with self.assertRaises(ManteqApiError) as ctx:
            m.subscriptions.assign_seat("sub_1", "a@b.c")
        self.assertEqual((ctx.exception.status, ctx.exception.code), (409, "seats_full"))

    def test_path_ids_are_escaped(self):
        calls, transport = recorder()
        Manteq(api_key="mq_test_x", transport=transport).orders.get("ord_1/../../admin")
        self.assertTrue(calls[0]["url"].endswith("/orders/ord_1%2F..%2F..%2Fadmin"))

    def test_refuses_an_empty_key(self):
        with self.assertRaises(ValueError):
            Manteq(api_key="")

    def test_repr_hides_api_key_and_supports_org_id_and_batch_entitlements(self):
        calls, transport = recorder(200, {"results": []})
        m = Manteq(api_key="mq_live_supersecretkey1234567890", base_url="https://m.example", transport=transport)  # oss-allow-secret: fake key, the test checks repr hides it
        self.assertNotIn("mq_live_supersecretkey", repr(m))  # oss-allow-secret: same fake key
        m.orders.get("ord_1", organization_id="org_child123")
        self.assertEqual(calls[0]["headers"]["Manteq-Organization-Id"], "org_child123")
        m.entitlements.check_batch(["pro", "api"], customer_reference="usr_1")
        self.assertEqual(calls[1]["body"]["features"], ["pro", "api"])

    def test_rejects_oversized_responses_and_long_retry_after(self):
        def huge_transport(method, url, headers, body):
            return 200, b"x" * 2048

        m = Manteq(api_key="mq_test_x", base_url="https://m.example", transport=huge_transport, max_response_bytes=1024)
        with self.assertRaises(ManteqApiError) as ctx:
            m.orders.list()
        self.assertEqual(ctx.exception.code, "response_too_large")

        attempts = []

        def throttled_transport(method, url, headers, body):
            attempts.append(1)
            return 429, b'{"error":{"code":"rate_limited","message":"Slow down"}}', {"Retry-After": "120"}

        m2 = Manteq(api_key="mq_test_x", base_url="https://m.example", transport=throttled_transport, max_retries=2)
        with self.assertRaises(ManteqApiError) as ctx2:
            m2.orders.list()
        self.assertEqual(len(attempts), 1)
        self.assertEqual(ctx2.exception.code, "rate_limited")
        self.assertEqual(ctx2.exception.retry_after_seconds, 120.0)

class WebhookTest(unittest.TestCase):
    def test_accepts_a_valid_signature_and_rejects_tampering(self):
        body = json.dumps({"id": "evt_1", "type": "order.paid"})
        headers = sign(body)
        self.assertTrue(verify_webhook(body, headers, SECRET))
        self.assertFalse(verify_webhook(body.replace("evt_1", "evt_2"), headers, SECRET))
        self.assertFalse(verify_webhook(body, headers, "whsec_" + base64.b64encode(b"other").decode()))

    def test_rejects_a_malformed_base64_secret(self):
        body = "{}"
        self.assertFalse(verify_webhook(body, sign(body), "whsec_invalid!"))

    def test_rejects_stale_and_missing_headers(self):
        body = "{}"
        self.assertFalse(verify_webhook(body, sign(body, ts=int(time.time()) - 3600), SECRET))
        self.assertFalse(verify_webhook(body, {}, SECRET))

    def test_rejects_invalid_tolerance_and_non_finite_clock(self):
        body = "{}"
        stale = sign(body, ts=int(time.time()) - 3600)
        for bad_tol in (0, -5, False, True, float("nan"), float("inf")):
            self.assertFalse(verify_webhook(body, stale, SECRET, tolerance_seconds=bad_tol))  # type: ignore[arg-type]
        fresh = sign(body)
        self.assertFalse(verify_webhook(body, fresh, SECRET, now=float("nan")))
        self.assertFalse(verify_webhook(body, fresh, SECRET, now=float("inf")))
        self.assertTrue(verify_webhook(body, stale, SECRET, ignore_timestamp=True))

if __name__ == "__main__":
    unittest.main()
