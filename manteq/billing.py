"""Provider-neutral identity and billing helpers, the Python twin of @manteq/sdk/billing.

Build a BillingSubject only from an identity your auth provider verified on the
server. Customers are keyed by the provider's stable id, never by email.
"""

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Literal, Optional

from . import Manteq, ManteqApiError

Json = Dict[str, Any]
_LIVE_STATUSES = {"active", "trialing", "past_due"}


@dataclass(frozen=True)
class BillingSubject:
    kind: Literal["user", "organization"]
    id: str
    email: str
    name: Optional[str] = None


def default_reference(kind: str, id: str) -> str:
    return f"org:{id}" if kind == "organization" else id


class Billing:
    def __init__(self, client: Manteq, reference: Callable[[str, str], str] = default_reference):
        self._c = client
        self._ref = reference

    def reference(self, subject: BillingSubject) -> str:
        return self._ref(subject.kind, subject.id)

    @staticmethod
    def _check(subject: BillingSubject) -> None:
        if subject.kind not in ("user", "organization") or not subject.id.strip() or "@" not in subject.email:
            raise ValueError("A billing subject needs a kind, a provider id and an email.")

    def ensure_customer(self, subject: BillingSubject) -> Json:
        self._check(subject)
        ref = self.reference(subject)
        return self._c.customers.create(ref, subject.email, name=subject.name, idempotency_key=f"customer:{ref}:{subject.email}")

    def sync_profile(self, subject: BillingSubject) -> Json:
        self._check(subject)
        try:
            return self._c.customers.update(self.reference(subject), {"email": subject.email, "name": subject.name})
        except ManteqApiError as err:
            if err.status == 404:
                return self.ensure_customer(subject)
            raise

    def checkout(self, subject: BillingSubject, params: Json) -> Json:
        """Hosted checkout. Grant access from verified webhooks or can(), never the success redirect."""
        customer = self.ensure_customer(subject)
        return self._c.checkouts.create({**params, "customer_email": customer["email"], "customer_reference": self.reference(subject)})

    def portal(self, subject: BillingSubject, return_url: Optional[str] = None) -> Json:
        customer = self.ensure_customer(subject)
        return self._c.customer_portal.create_session(customer["id"], return_url=return_url)

    def subscriptions(self, subject: BillingSubject, limit: Optional[int] = None) -> Json:
        customer = self.ensure_customer(subject)
        return self._c.subscriptions.list(customer_id=customer["id"], limit=limit)

    def entitlements(self, subject: BillingSubject) -> Json:
        return self._c.entitlements.for_customer(self.reference(subject))

    def can(self, subject: BillingSubject, feature: str) -> bool:
        """True only when Manteq confirms access. Errors and outages deny."""
        try:
            return self._c.entitlements.check(feature, customer_reference=self.reference(subject)).get("allowed") is True
        except Exception:
            return False

    def record_usage(self, subject: BillingSubject, meter: str, quantity: float, event_id: str) -> Json:
        customer = self.ensure_customer(subject)
        scoped = f"{customer['id']}:{event_id}"
        return self._c.usage.record([{"meter": meter, "event_id": scoped, "customer_id": customer["id"], "quantity": quantity}], idempotency_key=f"usage:{scoped}")

    def sync_seat(self, organization: BillingSubject, member: str, action: Literal["add", "remove"]) -> Json:
        """Adds or releases a member's seat on the organization's live seat-based subscriptions."""
        if not member.strip():
            raise ValueError("A seat needs the member's provider id.")
        try:
            customer = self._c.customers.get(self.reference(organization))
        except ManteqApiError as err:
            if err.status == 404:
                return {"changed": [], "skipped": []}
            raise
        changed: List[str] = []
        skipped: List[str] = []
        for sub in self._c.subscriptions.list(customer_id=customer["id"], limit=100).get("data", []):
            if sub.get("status") not in _LIVE_STATUSES:
                continue
            try:
                seats = self._c.subscriptions.seats(sub["id"], assignee=member)
            except ManteqApiError as err:
                if err.status in (400, 404, 409):
                    skipped.append(sub["id"])
                    continue
                raise
            if not seats.get("limit"):
                skipped.append(sub["id"])
                continue
            # The API stores assignees trimmed and lowercased.
            held = [s for s in seats.get("data", []) if s.get("assignee") == member.strip().lower() and s.get("released_at") is None]
            if action == "add" and not held:
                self._c.subscriptions.assign_seat(sub["id"], member, idempotency_key=f"seat:{sub['id']}:{member}:add")
                changed.append(sub["id"])
            if action == "remove" and held:
                for seat in held:
                    self._c.subscriptions.release_seat(sub["id"], seat["id"])
                changed.append(sub["id"])
        return {"changed": changed, "skipped": skipped}
