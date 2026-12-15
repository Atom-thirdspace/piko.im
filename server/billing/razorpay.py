import hashlib
import hmac
import os

import razorpay


class RazorpayNotConfigured(Exception):
    """Razorpay keys are missing from the environment."""


def key_id():
    return (os.environ.get("RAZORPAY_KEY_ID") or "").strip()


def _key_secret():
    return (os.environ.get("RAZORPAY_KEY_SECRET") or "").strip()


def is_configured():
    return bool(key_id() and _key_secret())


def client():
    if not is_configured():
        raise RazorpayNotConfigured("Razorpay keys are not configured.")
    return razorpay.Client(auth=(key_id(), _key_secret()))


def create_order(amount, currency, receipt):
    return client().order.create({
        "amount": int(amount),
        "currency": currency,
        "receipt": receipt,
    })


def fetch_order(order_id):
    return client().order.fetch(order_id)


def fetch_payment(payment_id):
    return client().payment.fetch(payment_id)


def verify_signature(order_id, payment_id, signature):
    secret = _key_secret()
    if not secret:
        raise RazorpayNotConfigured("Razorpay keys are not configured.")
    generated = hmac.new(
        secret.encode("utf-8"),
        ("%s|%s" % (order_id, payment_id)).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(generated, str(signature or ""))
