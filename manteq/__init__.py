from __future__ import annotations

import base64
import binascii
import email.utils
import hashlib
import hmac
import json
import math
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import timezone
from typing import Any, Callable, Dict, Mapping, Optional, Tuple, Union

SDK_NAME = "manteq-python"
SDK_VERSION = "0.1.0"
API_VERSION = "2026-11-23"
TAX_CATEGORIES = ("digital_services", "software", "education", "special_rate", "zero_rated", "exempt")
DEFAULT_MAX_RESPONSE_BYTES = 10 * 1024 * 1024
_MAX_RETRY_WAIT_SECONDS = 30.0

Json = Dict[str, Any]
TransportResult = Union[Tuple[int, bytes], Tuple[int, bytes, Mapping[str, str]]]
Transport = Callable[[str, str, Dict[str, str], Optional[bytes]], TransportResult]

_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
_ASCII_TS_RE = re.compile(r"^[0-9]{1,12}$")

class ManteqApiError(Exception):

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        param: Optional[str] = None,
        request_id: Optional[str] = None,
        retry_after_seconds: Optional[float] = None,
    ):
        super().__init__(message)
        self.status = status
        self.code = code
        self.param = param
        self.request_id = request_id
        self.retry_after_seconds = retry_after_seconds

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        raise urllib.error.HTTPError(req.full_url, code, f"Unexpected redirect ({code})", headers, fp)

_OPENER = urllib.request.build_opener(_NoRedirect())

def _parse_retry_after(headers: Mapping[str, str]) -> Optional[float]:
    raw = None
    for k, v in headers.items():
        if k.lower() == "retry-after":
            raw = v
            break
    if not raw:
        return None
    trimmed = raw.strip()
    if not trimmed:
        return None
    if trimmed.isdigit():
        return float(int(trimmed))
    try:
        dt = email.utils.parsedate_to_datetime(trimmed)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, dt.timestamp() - time.time())
    except (TypeError, ValueError, OverflowError):
        return None

def _read_bounded(stream: Any, max_bytes: int, status: int) -> bytes:
    chunk = stream.read(max_bytes + 1)
    if len(chunk) > max_bytes:
        raise ManteqApiError(status or 502, "response_too_large", f"Manteq API response exceeded {max_bytes} bytes.")
    return chunk

def _validate_base_url(base_url: str) -> str:
    parsed = urllib.parse.urlsplit(base_url.strip())
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise ValueError("base_url must be a valid https URL.")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("base_url must not contain credentials, query, or fragment.")
    if parsed.scheme == "http" and parsed.hostname.lower() not in _LOOPBACK_HOSTS:
        raise ValueError("base_url must use https outside localhost.")
    return base_url.strip().rstrip("/")

def _make_urllib_transport(max_response_bytes: int) -> Transport:
    def _urllib_transport(method: str, url: str, headers: Dict[str, str], body: Optional[bytes]) -> Tuple[int, bytes, Mapping[str, str]]:
        safe_headers = {k: v for k, v in headers.items() if k.lower() != "authorization"}
        req = urllib.request.Request(url, data=body, headers=safe_headers, method=method)
        auth = headers.get("Authorization")
        if auth:
            req.add_unredirected_header("Authorization", auth)
        try:
            with _OPENER.open(req, timeout=30) as res:
                res_headers = dict(res.headers.items()) if res.headers else {}
                return res.status, _read_bounded(res, max_response_bytes, res.status), res_headers
        except urllib.error.HTTPError as err:
            try:
                res_headers = dict(err.headers.items()) if err.headers else {}
                return err.code, _read_bounded(err, max_response_bytes, err.code), res_headers
            finally:
                err.close()
    return _urllib_transport

def _q(path: str, params: Optional[Mapping[str, Any]]) -> str:
    clean = {k: v for k, v in (params or {}).items() if v is not None}
    return f"{path}?{urllib.parse.urlencode(clean)}" if clean else path

def _p(value: str) -> str:
    if not isinstance(value, str) or not value or value in (".", ".."):
        raise ValueError("Invalid path parameter.")
    return urllib.parse.quote(value, safe="")

class _Resource:
    def __init__(self, client: "Manteq"):
        self._c = client

class Manteq:

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://manteq.wareed.io",
        api_version: str = API_VERSION,
        transport: Optional[Transport] = None,
        max_retries: int = 2,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
    ):
        if not api_key or not api_key.strip():
            raise ValueError("Manteq needs an api_key (mq_test_... or mq_live_...).")
        if any(c in api_key for c in ("\r", "\n", "\x00")):
            raise ValueError("api_key contains invalid control characters.")
        self._api_key = api_key
        self.base_url = _validate_base_url(base_url)
        self.api_version = api_version
        self.max_response_bytes = max(1024, int(max_response_bytes))
        self._transport = transport or _make_urllib_transport(self.max_response_bytes)
        self.max_retries = max(0, min(3, max_retries))
        self.checkouts = _Checkouts(self)
        self.products = _Products(self)
        self.coupons = _Coupons(self)
        self.usage = _Usage(self)
        self.pricing_tables = _PricingTables(self)
        self.orders = _Orders(self)
        self.refunds = _Refunds(self)
        self.customers = _Customers(self)
        self.customer_portal = _CustomerPortal(self)
        self.credits = _Credits(self)
        self.unit_credits = _UnitCredits(self)
        self.embed_origins = _EmbedOrigins(self)
        self.events = _Events(self)
        self.licenses = _Licenses(self)
        self.features = _Features(self)
        self.entitlements = _Entitlements(self)
        self.subscriptions = _Subscriptions(self)
        self.invoices = _Invoices(self)
        self.organizations = _Organizations(self)
        self.onboarding_sessions = _OnboardingSessions(self)
        self.verification = _Verification(self)
        self.business_profile = _BusinessProfile(self)
        self.payouts = _Payouts(self)
        self.legal = _Legal(self)
        self.versions = _Versions(self)

    def __repr__(self) -> str:
        return f"Manteq(base_url={self.base_url!r}, api_version={self.api_version!r})"

    def request(self, method: str, path: str, body: Optional[Json] = None, idempotency_key: Optional[str] = None, organization_id: Optional[str] = None) -> Json:
        if idempotency_key is not None and not idempotency_key.strip():
            raise ValueError("idempotency_key cannot be blank.")
        headers = {"Authorization": f"Bearer {self._api_key}", "Manteq-Version": self.api_version, "Manteq-SDK": f"{SDK_NAME}/{SDK_VERSION}", "Accept": "application/json"}
        if organization_id:
            headers["Manteq-Organization-Id"] = organization_id
        data = None
        if method == "POST":
            headers["Content-Type"] = "application/json"
            headers["Idempotency-Key"] = idempotency_key or str(uuid.uuid4())
            data = json.dumps(body or {}).encode("utf-8")
        for attempt in range(self.max_retries + 1):
            result = self._transport(method, f"{self.base_url}/api/v1{path}", headers, data)
            if len(result) == 3:
                status, raw, res_headers = result
            else:
                status, raw = result
                res_headers = {}
            if len(raw) > self.max_response_bytes:
                raise ManteqApiError(status or 502, "response_too_large", f"Manteq API response exceeded {self.max_response_bytes} bytes.")
            retry_after = _parse_retry_after(res_headers)
            if (status == 429 or status >= 500) and attempt < self.max_retries and (retry_after is None or retry_after <= _MAX_RETRY_WAIT_SECONDS):
                wait = retry_after if retry_after is not None else min(2.0, 0.15 * (2 ** attempt))
                time.sleep(wait + random.uniform(0.0, 0.05))
                continue
            if 300 <= status < 400:
                raise ManteqApiError(status, "redirect_not_allowed", f"Unexpected redirect ({status})")
            try:
                payload = json.loads(raw.decode("utf-8") or "{}")
            except ValueError as err:
                if status < 400:
                    raise ManteqApiError(status, "invalid_response", "Manteq API returned invalid JSON.") from err
                payload = {}
            if status >= 400:
                err = payload.get("error") or {}
                raise ManteqApiError(
                    status,
                    err.get("code", "api_error"),
                    err.get("message", f"Manteq API error ({status})"),
                    err.get("param"),
                    err.get("request_id"),
                    retry_after,
                )
            return payload
        raise ManteqApiError(500, "api_error", "Manteq API request exhausted retries.")

class _Checkouts(_Resource):
    def create(self, params: Json, **kw: Any) -> Json:
        return self._c.request("POST", "/checkouts", params, **kw)

    def get(self, checkout_id: str, **kw: Any) -> Json:
        return self._c.request("GET", f"/checkouts/{_p(checkout_id)}", **kw)

    def pay(self, checkout_id: str, params: Json, **kw: Any) -> Json:
        return self._c.request("POST", f"/checkouts/{_p(checkout_id)}/pay", params, **kw)

    def embed_session(self, checkout_id: str, origin: str, **kw: Any) -> Json:
        return self._c.request("POST", f"/checkouts/{_p(checkout_id)}/embed-session", {"origin": origin}, **kw)

class _Products(_Resource):
    def list(self, **kw: Any) -> Json:
        return self._c.request("GET", "/products", **kw)

    def get(self, product_id: str, **kw: Any) -> Json:
        return self._c.request("GET", f"/products/{_p(product_id)}", **kw)

    def create(self, params: Json, **kw: Any) -> Json:
        return self._c.request("POST", "/products", params, **kw)

class _Coupons(_Resource):
    def list(self, **kw: Any) -> Json:
        return self._c.request("GET", "/coupons", **kw)

    def create(self, params: Json, **kw: Any) -> Json:
        return self._c.request("POST", "/coupons", params, **kw)

class _Usage(_Resource):
    def meters(self, **kw: Any) -> Json:
        return self._c.request("GET", "/meters", **kw)

    def create_meter(self, params: Json, **kw: Any) -> Json:
        return self._c.request("POST", "/meters", params, **kw)

    def record(self, events: "list[Json]", **kw: Any) -> Json:
        return self._c.request("POST", "/meter-events", {"events": events}, **kw)

class _PricingTables(_Resource):
    def get(self, table_id: str, **kw: Any) -> Json:
        return self._c.request("GET", f"/pricing-tables/{_p(table_id)}", **kw)

class _Orders(_Resource):
    def list(self, limit: Optional[int] = None, **kw: Any) -> Json:
        return self._c.request("GET", _q("/orders", {"limit": limit}), **kw)

    def get(self, order_id: str, **kw: Any) -> Json:
        return self._c.request("GET", f"/orders/{_p(order_id)}", **kw)

class _Refunds(_Resource):
    def list(self, order_id: str, **kw: Any) -> Json:
        return self._c.request("GET", f"/orders/{_p(order_id)}/refunds", **kw)

    def create(self, order_id: str, amount: int, reason: str, **kw: Any) -> Json:
        return self._c.request("POST", f"/orders/{_p(order_id)}/refunds", {"amount": amount, "reason": reason}, **kw)

class _Customers(_Resource):
    def create(self, external_reference: str, email: str, name: Optional[str] = None, **kw: Any) -> Json:
        """Create the customer for your user or organization id, or return the one that has it."""
        return self._c.request("POST", "/customers", {k: v for k, v in {"external_reference": external_reference, "email": email, "name": name}.items() if v is not None}, **kw)

    def get(self, customer_id_or_reference: str, **kw: Any) -> Json:
        return self._c.request("GET", f"/customers/{_p(customer_id_or_reference)}", **kw)

    def update(self, customer_id_or_reference: str, params: Json, **kw: Any) -> Json:
        return self._c.request("POST", f"/customers/{_p(customer_id_or_reference)}", params, **kw)

    def delete(self, customer_id_or_reference: str, **kw: Any) -> Json:
        """Anonymize the customer. Orders and invoices are kept. Cancel live subscriptions first (409 otherwise)."""
        return self._c.request("DELETE", f"/customers/{_p(customer_id_or_reference)}", **kw)

class _CustomerPortal(_Resource):
    def create_session(self, customer_id: str, return_url: Optional[str] = None, **kw: Any) -> Json:
        return self._c.request("POST", "/customer-portal-sessions", {k: v for k, v in {"customer_id": customer_id, "return_url": return_url}.items() if v is not None}, **kw)

class _Credits(_Resource):
    def get(self, customer_id: str, **kw: Any) -> Json:
        return self._c.request("GET", f"/customers/{_p(customer_id)}/credits", **kw)

    def grant(self, customer_id: str, params: Json, **kw: Any) -> Json:
        return self._c.request("POST", f"/customers/{_p(customer_id)}/credits", params, **kw)

class _UnitCredits(_Resource):
    def get(self, customer_id: str, **kw: Any) -> Json:
        return self._c.request("GET", f"/customers/{_p(customer_id)}/unit-credits", **kw)

    def grant(self, customer_id: str, params: Json, **kw: Any) -> Json:
        return self._c.request("POST", f"/customers/{_p(customer_id)}/unit-credits", params, **kw)

class _Events(_Resource):

    def list(self, type: Optional[str] = None, limit: Optional[int] = None, starting_after: Optional[str] = None, **kw: Any) -> Json:
        return self._c.request("GET", _q("/events", {"type": type, "limit": limit, "starting_after": starting_after}), **kw)

    def get(self, event_id: str, **kw: Any) -> Json:
        return self._c.request("GET", f"/events/{_p(event_id)}", **kw)

    def redeliver(self, event_id: str, endpoint_id: Optional[str] = None, **kw: Any) -> Json:
        return self._c.request("POST", f"/events/{_p(event_id)}/redeliver", {"endpoint_id": endpoint_id} if endpoint_id else {}, **kw)

    def catalog(self, **kw: Any) -> Json:
        return self._c.request("GET", "/events/schema", **kw)

class _EmbedOrigins(_Resource):
    def list(self, **kw: Any) -> Json:
        return self._c.request("GET", "/embed/origins", **kw)

    def create(self, origin: str, **kw: Any) -> Json:
        return self._c.request("POST", "/embed/origins", {"origin": origin}, **kw)

    def verify(self, origin_id: str, **kw: Any) -> Json:
        return self._c.request("POST", f"/embed/origins/{_p(origin_id)}/verify", {}, **kw)

    def revoke(self, origin_id: str, **kw: Any) -> Json:
        return self._c.request("POST", f"/embed/origins/{_p(origin_id)}/revoke", {}, **kw)

class _Licenses(_Resource):
    def list(self, customer_id: Optional[str] = None, limit: Optional[int] = None, starting_after: Optional[str] = None, **kw: Any) -> Json:
        return self._c.request("GET", _q("/licenses", {"customer_id": customer_id, "limit": limit, "starting_after": starting_after}), **kw)

    def get(self, license_id: str, **kw: Any) -> Json:
        return self._c.request("GET", f"/licenses/{_p(license_id)}", **kw)

    def revoke(self, license_id: str, reason: str, **kw: Any) -> Json:
        return self._c.request("POST", f"/licenses/{_p(license_id)}/revoke", {"reason": reason}, **kw)

    def restore(self, license_id: str, **kw: Any) -> Json:
        return self._c.request("POST", f"/licenses/{_p(license_id)}/restore", {}, **kw)

    def validate(self, key: str, instance_id: Optional[str] = None, **kw: Any) -> Json:
        return self._c.request("POST", "/licenses/validate", {k: v for k, v in {"key": key, "instance_id": instance_id}.items() if v is not None}, **kw)

    def activate(self, key: str, instance_id: str, label: Optional[str] = None, **kw: Any) -> Json:
        return self._c.request("POST", "/licenses/activate", {k: v for k, v in {"key": key, "instance_id": instance_id, "label": label}.items() if v is not None}, **kw)

    def deactivate(self, key: str, instance_id: str, **kw: Any) -> Json:
        return self._c.request("POST", "/licenses/deactivate", {"key": key, "instance_id": instance_id}, **kw)

class _Features(_Resource):
    def list(self, **kw: Any) -> Json:
        return self._c.request("GET", "/features", **kw)

    def create(self, params: Json, **kw: Any) -> Json:
        return self._c.request("POST", "/features", params, **kw)

class _Entitlements(_Resource):
    def check(self, feature: str, customer_id: Optional[str] = None, customer_reference: Optional[str] = None, **kw: Any) -> Json:
        return self._c.request("POST", "/entitlements/check", {k: v for k, v in {"feature": feature, "customer_id": customer_id, "customer_reference": customer_reference}.items() if v is not None}, **kw)

    def check_batch(self, features: "list[str]", customer_id: Optional[str] = None, customer_reference: Optional[str] = None, **kw: Any) -> Json:
        return self._c.request("POST", "/entitlements/check", {k: v for k, v in {"features": features, "customer_id": customer_id, "customer_reference": customer_reference}.items() if v is not None}, **kw)

    def for_customer(self, customer_id_or_reference: str, **kw: Any) -> Json:
        return self._c.request("GET", f"/customers/{_p(customer_id_or_reference)}/entitlements", **kw)

    def grant_override(self, params: Json, **kw: Any) -> Json:
        return self._c.request("POST", "/entitlements/overrides", params, **kw)

class _Subscriptions(_Resource):
    def list(self, status: Optional[str] = None, customer_id: Optional[str] = None, limit: Optional[int] = None, starting_after: Optional[str] = None, **kw: Any) -> Json:
        return self._c.request("GET", _q("/subscriptions", {"status": status, "customer_id": customer_id, "limit": limit, "starting_after": starting_after}), **kw)

    def get(self, subscription_id: str, **kw: Any) -> Json:
        return self._c.request("GET", f"/subscriptions/{_p(subscription_id)}", **kw)

    def cancel(self, subscription_id: str, at_period_end: bool = True, **kw: Any) -> Json:
        return self._c.request("POST", f"/subscriptions/{_p(subscription_id)}/cancel", {"at_period_end": at_period_end}, **kw)

    def resume(self, subscription_id: str, **kw: Any) -> Json:
        return self._c.request("POST", f"/subscriptions/{_p(subscription_id)}/resume", {}, **kw)

    def pause(self, subscription_id: str, resumes_at: Optional[str] = None, **kw: Any) -> Json:
        return self._c.request("POST", f"/subscriptions/{_p(subscription_id)}/pause", {"resumes_at": resumes_at}, **kw)

    def unpause(self, subscription_id: str, **kw: Any) -> Json:
        return self._c.request("POST", f"/subscriptions/{_p(subscription_id)}/unpause", {}, **kw)

    def change_preview(self, subscription_id: str, params: Json, **kw: Any) -> Json:
        return self._c.request("POST", f"/subscriptions/{_p(subscription_id)}/change-preview", params, **kw)

    def change(self, subscription_id: str, params: Json, **kw: Any) -> Json:
        return self._c.request("POST", f"/subscriptions/{_p(subscription_id)}/change", params, **kw)

    def payment_method_update_session(self, subscription_id: str, success_url: Optional[str] = None, **kw: Any) -> Json:
        return self._c.request("POST", f"/subscriptions/{_p(subscription_id)}/payment-method-update-session", {k: v for k, v in {"success_url": success_url}.items() if v is not None}, **kw)

    def invoices(self, subscription_id: str, **kw: Any) -> Json:
        return self._c.request("GET", f"/subscriptions/{_p(subscription_id)}/invoices", **kw)

    def seats(self, subscription_id: str, assignee: Optional[str] = None, **kw: Any) -> Json:
        return self._c.request("GET", _q(f"/subscriptions/{_p(subscription_id)}/seats", {"assignee": assignee}), **kw)

    def assign_seat(self, subscription_id: str, assignee: str, **kw: Any) -> Json:
        return self._c.request("POST", f"/subscriptions/{_p(subscription_id)}/seats", {"assignee": assignee}, **kw)

    def release_seat(self, subscription_id: str, seat_id: str, **kw: Any) -> Json:
        return self._c.request("DELETE", f"/subscriptions/{_p(subscription_id)}/seats/{_p(seat_id)}", **kw)

class _Invoices(_Resource):
    def get(self, invoice_id: str, **kw: Any) -> Json:
        return self._c.request("GET", f"/invoices/{_p(invoice_id)}", **kw)

class _Organizations(_Resource):
    def list(self, limit: Optional[int] = None, starting_after: Optional[str] = None, **kw: Any) -> Json:
        return self._c.request("GET", _q("/organizations", {"limit": limit, "starting_after": starting_after}), **kw)

    def get(self, organization_id: str, **kw: Any) -> Json:
        return self._c.request("GET", f"/organizations/{_p(organization_id)}", **kw)

    def create(self, params: Json, **kw: Any) -> Json:
        return self._c.request("POST", "/organizations", params, **kw)

    def resend_claim_link(self, organization_id: str, representative_email: str, **kw: Any) -> Json:
        return self._c.request("POST", f"/organizations/{_p(organization_id)}/claim-link", {"representative_email": representative_email}, **kw)

class _OnboardingSessions(_Resource):
    def create(self, params: Json, **kw: Any) -> Json:
        return self._c.request("POST", "/onboarding-sessions", params, **kw)

class _Verification(_Resource):
    def get(self, **kw: Any) -> Json:
        return self._c.request("GET", "/verification", **kw)

class _BusinessProfile(_Resource):
    def prepare(self, params: Json, **kw: Any) -> Json:
        return self._c.request("POST", "/verification/profile", params, **kw)

class _Payouts(_Resource):
    def get(self, **kw: Any) -> Json:
        return self._c.request("GET", "/payouts", **kw)

    def account(self, **kw: Any) -> Json:
        return self._c.request("GET", "/payout-account", **kw)

class _Legal(_Resource):
    def get(self, **kw: Any) -> Json:
        return self._c.request("GET", "/legal", **kw)

class _Versions(_Resource):
    def get(self, **kw: Any) -> Json:
        return self._c.request("GET", "/versions", **kw)

def verify_webhook(
    raw_body: str,
    headers: Mapping[str, str],
    secret: str,
    tolerance_seconds: int = 300,
    now: Optional[float] = None,
    ignore_timestamp: bool = False,
) -> bool:
    lower = {k.lower(): v for k, v in headers.items()}
    msg_id, ts, sig_header = lower.get("webhook-id"), lower.get("webhook-timestamp"), lower.get("webhook-signature")
    if not msg_id or not ts or not sig_header or not secret:
        return False
    if not _ASCII_TS_RE.match(ts):
        return False
    ts_int = int(ts)
    if not ignore_timestamp:
        if isinstance(tolerance_seconds, bool) or not isinstance(tolerance_seconds, int) or tolerance_seconds <= 0:
            return False
        raw_now = time.time() if now is None else now
        if isinstance(raw_now, bool) or not isinstance(raw_now, (int, float)) or not math.isfinite(raw_now):
            return False
        current = int(raw_now)
        if abs(current - ts_int) > tolerance_seconds:
            return False
    try:
        key = base64.b64decode(secret[len("whsec_"):] if secret.startswith("whsec_") else secret, validate=True)
    except (binascii.Error, ValueError):
        return False
    if not key:
        return False
    expected = hmac.new(key, f"{msg_id}.{ts}.{raw_body}".encode("utf-8"), hashlib.sha256).digest()
    for part in sig_header.split(" ")[:20]:
        fields = part.split(",")
        if len(fields) != 2 or fields[0] != "v1" or not fields[1]:
            continue
        try:
            got = base64.b64decode(fields[1].encode("ascii"), validate=True)
        except (UnicodeEncodeError, binascii.Error, ValueError):
            continue
        if len(got) == len(expected) and hmac.compare_digest(got, expected):
            return True
    return False

__all__ = ["Manteq", "ManteqApiError", "verify_webhook", "SDK_VERSION", "API_VERSION"]
