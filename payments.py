"""
Real payments through Lemon Squeezy (a "merchant of record": it charges the card, adds the right sales tax /
VAT for each country, sends receipts and handles refunds, so you don't have to).

Until these are set, the plans page keeps using manual requests that the admin activates.

  LEMONSQUEEZY_API_KEY         API key (Settings -> API)
  LEMONSQUEEZY_STORE_ID        your store's number
  LEMONSQUEEZY_WEBHOOK_SECRET  the signing secret you type when adding the webhook
  LS_VARIANT_PLUS / LS_VARIANT_PRO / LS_VARIANT_PREMIUM                       monthly variant IDs
  LS_VARIANT_PLUS_YEARLY / LS_VARIANT_PRO_YEARLY / LS_VARIANT_PREMIUM_YEARLY  yearly variant IDs (optional)

Webhook URL: https://<your-site>/api/payments/webhook   events: subscription_created, subscription_updated,
subscription_cancelled, subscription_resumed, subscription_expired, subscription_paused, subscription_unpaused
"""
import hashlib
import hmac
import json
import os
import urllib.error
import urllib.request

from memory import accounts

API = os.environ.get("LEMONSQUEEZY_API_BASE", "https://api.lemonsqueezy.com")
KEY = os.environ.get("LEMONSQUEEZY_API_KEY", "")
STORE = os.environ.get("LEMONSQUEEZY_STORE_ID", "")
SECRET = os.environ.get("LEMONSQUEEZY_WEBHOOK_SECRET", "")
VARIANTS = {(plan, period): os.environ.get(f"LS_VARIANT_{plan.upper()}{'_YEARLY' if period == 'yearly' else ''}", "")
            for plan in ("plus", "pro", "premium") for period in ("monthly", "yearly")}
LIVE = {"active", "on_trial", "past_due", "cancelled"}   # 'cancelled' still runs until the period ends


class PaymentError(Exception):
    pass


def enabled() -> bool:
    return bool(KEY and STORE and any(VARIANTS.values()))


def available(plan: str, period: str) -> bool:
    return enabled() and bool(VARIANTS.get((plan, period)))


def _call(method: str, path: str, body: dict = None) -> dict:
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body else None, method=method, headers={
        "Authorization": f"Bearer {KEY}", "Accept": "application/vnd.api+json",
        "Content-Type": "application/vnd.api+json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        print(f"[payments] {method} {path} -> {e.code}: {e.read()[:400]!r}", flush=True)
        raise PaymentError("The payment service returned an error. Please try again in a minute.")
    except urllib.error.URLError as e:
        print(f"[payments] unreachable: {e}", flush=True)
        raise PaymentError("Couldn't reach the payment service. Please try again.")


def checkout_url(user: dict, plan: str, period: str, base_url: str) -> str:
    variant = VARIANTS.get((plan, period))
    if not (enabled() and variant):
        raise PaymentError("Online payment isn't set up for this plan yet.")
    body = {"data": {"type": "checkouts", "attributes": {
        "checkout_data": {"email": user["email"], "name": user["name"],
                          "custom": {"user_id": user["user_id"], "plan": plan, "period": period}},
        "product_options": {"redirect_url": f"{base_url}/#/plans?paid=1"}},
        "relationships": {"store": {"data": {"type": "stores", "id": str(STORE)}},
                          "variant": {"data": {"type": "variants", "id": str(variant)}}}}}
    return _call("POST", "/v1/checkouts", body)["data"]["attributes"]["url"]


def cancel(user: dict):
    """Account deleted: stop billing."""
    sub = user.get("pay_subscription_id")
    if sub and KEY and user.get("pay_status") in LIVE - {"cancelled"}:
        try:
            _call("DELETE", f"/v1/subscriptions/{sub}")
        except PaymentError:
            print(f"[payments] couldn't cancel {sub} for a deleted account", flush=True)


def verify(payload: bytes, signature: str) -> dict:
    if not SECRET:
        raise PaymentError("Webhook secret not set.")
    expected = hmac.new(SECRET.encode(), payload, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, (signature or "").strip()):
        raise PaymentError("Bad signature.")
    return json.loads(payload)


def _plan_for_variant(variant_id) -> tuple:
    for (plan, period), v in VARIANTS.items():
        if v and str(v) == str(variant_id):
            return plan, period
    return None, None


def handle(event: dict) -> str:
    meta, data = event.get("meta") or {}, event.get("data") or {}
    name = meta.get("event_name", "")
    if not name.startswith("subscription_"):
        return "ignored"
    a = data.get("attributes") or {}
    custom = meta.get("custom_data") or {}
    user = accounts.get_user(custom.get("user_id", "")) if custom.get("user_id") else None
    if not user and a.get("user_email"):
        user = accounts.get_user_by_email(a["user_email"])
    if not user:
        return "unknown user"
    if STORE and str(a.get("store_id", STORE)) != str(STORE):
        return "ignored"                         # another store's product
    # The plan comes only from the product (variant) that was actually paid for. Custom data on a checkout
    # link can be typed by the buyer, so it is never trusted for the plan or the period.
    plan, period = _plan_for_variant(a.get("variant_id"))
    if not plan:
        print(f"[payments] {name}: unknown variant {a.get('variant_id')!r} for {user['email']}, ignored", flush=True)
        return "ignored"
    # Ignore events older than the last one applied (replayed or out of order).
    stamp = str(a.get("updated_at") or "")
    if stamp and user.get("pay_updated_at") and stamp < str(user["pay_updated_at"]):
        return "stale"
    status = a.get("status")
    live = status in LIVE
    accounts.update_user(user["user_id"], plan=plan if live else "free", billing_period=period, pay_updated_at=stamp or None,
                         pay_subscription_id=str(data.get("id") or ""), pay_status=status,
                         pay_renews_at=(a.get("ends_at") if status == "cancelled" else a.get("renews_at")),
                         pay_portal_url=(a.get("urls") or {}).get("customer_portal"))
    print(f"[payments] {name}: {user['email']} -> {plan if live else 'free'} ({status})", flush=True)
    return "updated"
