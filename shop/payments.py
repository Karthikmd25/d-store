"""Razorpay helpers (no extra package needed)."""
import base64
import hashlib
import hmac
import json
import urllib.error
import urllib.request
from decimal import Decimal

from django.conf import settings

ORDERS_URL = "https://api.razorpay.com/v1/orders"


class PaymentError(Exception):
    """Something went wrong while talking to Razorpay."""


def practice_mode():
    """Fake payments for testing on your own computer. Can never be on when DEBUG is False."""
    return bool(settings.DEBUG and getattr(settings, "PRACTICE_PAYMENTS", False))


def is_configured():
    return practice_mode() or bool(settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET)


def to_paise(amount):
    """Razorpay wants the amount in paise (Rs 1 = 100 paise)."""
    return int((Decimal(amount) * 100).to_integral_value())


def create_order(order):
    """Create a payment order at Razorpay and return its id (looks like 'order_Abc123')."""
    body = json.dumps({
        "amount": to_paise(order.total),
        "currency": "INR",
        "receipt": order.order_number,
        "notes": {"order_number": order.order_number},
    }).encode()
    token = base64.b64encode(f"{settings.RAZORPAY_KEY_ID}:{settings.RAZORPAY_KEY_SECRET}".encode()).decode()
    request = urllib.request.Request(
        ORDERS_URL, data=body, method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Basic {token}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            data = json.loads(response.read().decode())
    except urllib.error.HTTPError as e:
        raise PaymentError(f"Razorpay refused the request (error {e.code}). Please check the API keys.") from e
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise PaymentError("Could not reach Razorpay. Please try again in a moment.") from e
    if "id" not in data:
        raise PaymentError("Unexpected reply from Razorpay.")
    return data["id"]


def _sign(secret, message):
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def _same(a, b):
    return hmac.compare_digest(a.encode(), (b or "").encode())


def verify_payment_signature(razorpay_order_id, payment_id, signature):
    """Checks that the payment really comes from Razorpay and was not faked."""
    if not settings.RAZORPAY_KEY_SECRET:
        return False
    expected = _sign(settings.RAZORPAY_KEY_SECRET, f"{razorpay_order_id}|{payment_id}".encode())
    return _same(expected, signature)


def verify_webhook_signature(raw_body, signature):
    if not settings.RAZORPAY_WEBHOOK_SECRET:
        return False
    return _same(_sign(settings.RAZORPAY_WEBHOOK_SECRET, raw_body), signature)
