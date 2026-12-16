import time
from functools import wraps
from flask import (Blueprint, current_app, flash, jsonify, redirect,
                   render_template, request, url_for)
from razorpay.errors import BadRequestError, GatewayError, ServerError
from ..models import is_verified_student, owned_teams
from ..session import current_user, login_required
from . import service
from .plans import PERKS, PLANS
from .razorpay import (RazorpayNotConfigured,
                       create_order as razorpay_create,
                       fetch_order as razorpay_fetch_order,
                       fetch_payment as razorpay_fetch_payment,
                       is_configured as razorpay_is_configured,
                       key_id as razorpay_key_id, verify_signature)

billing_bp = Blueprint("billing", __name__)

RAZORPAY_ERRORS = (BadRequestError, GatewayError, ServerError)

INR_MAP = {
    "monthly": 50000,   # ₹500
    "yearly": 400000,   # ₹4,000
    "student": 200000,  # ₹2,000
}


def _expected_amount(plan_key, currency):
    """Return the expected amount in the subunit of the given currency."""
    if currency.upper() == "INR":
        return INR_MAP.get(plan_key, 0)
    # USD and other currencies use the plan's price_minor (dollars * 100)
    spec = PLANS.get(plan_key or "") or {}
    return int(spec.get("price_minor") or 0)


def pro_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if user is None:
            return redirect(url_for("auth.login_page", next=request.full_path))
        if not service.is_pro(user):
            flash("That is a Pro feature.", "error")
            return redirect(url_for("billing.pricing"))
        return view(*args, **kwargs)
    return wrapped


@billing_bp.route("/pricing/")
def pricing():
    user = current_user()
    state = service.subscription_state(user) if user else {"pro": False}
    configured = razorpay_is_configured()
    plans = [dict(p) for p in PLANS.values()] if configured else []
    return render_template("billing/pricing.html", plans=plans,
                           perks=PERKS, state=state,
                           configured=configured,
                           razorpay_key_id=(razorpay_key_id()
                                            if configured else ""),
                           my_teams=owned_teams(user) if user else [],
                           student=is_verified_student(user) if user else False)


@billing_bp.route("/pricing/tell-your-boss/")
def tell_boss():
    return render_template("billing/tell-boss.html")


INR_MAP = {
    "monthly": 50000,   # ₹500
    "yearly": 400000,   # ₹4,000
    "student": 200000,  # ₹2,000
}

@billing_bp.route("/api/create-order", methods=["POST"])
def razorpay_create_order():
    user = current_user()
    if user is None:
        return jsonify(error="Please sign in to continue."), 401

    data = request.get_json(silent=True) or {}
    plan_key = data.get("plan")
    country = (data.get("country") or "US").upper()
    is_indian = country == "IN"

    if plan_key:
        spec = PLANS.get(plan_key) or {}
        if not spec.get("price_minor"):
            return jsonify(error="Unknown plan."), 400
        # Checked here and not only in the template: this endpoint can be
        # called directly, so the discount has to be enforced server-side.
        if spec.get("requires") == "student" \
                and not is_verified_student(user):
            return (jsonify(error="Verify your academic email before "
                                   "taking the student price."), 400)
        amount = int(spec["price_minor"])
        currency = (spec.get("currency") or "USD").upper()
        # If the user is Indian, switch to INR with appropriate paise amount.
        if is_indian:
            inr_amount = INR_MAP.get(plan_key)
            if inr_amount is None:
                return jsonify(error="INR not configured for this plan."), 400
            amount = inr_amount
            currency = "INR"
    else:
        try:
            amount = int(data.get("amount"))
        except (TypeError, ValueError):
            return jsonify(error="A valid amount is required."), 400
        currency = str(data.get("currency") or "INR").upper()
        if len(currency) != 3 or not currency.isalpha():
            return jsonify(error="A valid currency is required."), 400
        if is_indian and currency != "INR":
            return jsonify(error="Indian users must pay in INR."), 400

    if amount < 100:
        return jsonify(error="Amount must be at least 100."), 400

    if not razorpay_is_configured():
        return jsonify(error="Payments are not switched on yet."), 401

    receipt = str(data.get("receipt") or
                  "piko-%s-%s" % (user.id, int(time.time())))[:40]
    try:
        order = razorpay_create(amount, currency, receipt)
    except RazorpayNotConfigured:
        return jsonify(error="Payments are not switched on yet."), 401
    except RAZORPAY_ERRORS as exc:
        current_app.logger.warning("razorpay order failed for user %s: %s",
                                   user.id, exc)
        message = "Could not start the payment. Please try again."
        if "401" in str(exc):
            status = 401
        elif isinstance(exc, BadRequestError):
            status = 400
        else:
            status = 500
        return jsonify(error=message), status

    return jsonify(order_id=order.get("id"),
                   amount=int(order.get("amount") or amount),
                   currency=order.get("currency") or currency,
                   key_id=razorpay_key_id())


@billing_bp.route("/api/verify-payment", methods=["POST"])
def razorpay_verify_payment():
    user = current_user()
    if user is None:
        return jsonify(error="Please sign in to continue."), 401

    data = request.get_json(silent=True) or {}
    order_id = data.get("razorpay_order_id") or data.get("order_id")
    payment_id = data.get("razorpay_payment_id") or data.get("payment_id")
    signature = data.get("razorpay_signature") or data.get("signature")
    if not order_id or not payment_id or not signature:
        return jsonify(success=False, error="Missing payment details."), 400

    # A signature proves Razorpay processed this payment for this order, but
    # not what the plan should cost - the amount checks below are what stop
    # a cheap generic order from being redeemed for a year of Pro.
    plan_key = data.get("plan")
    spec = PLANS.get(plan_key or "") or {}
    if not spec.get("price_minor"):
        return jsonify(success=False, error="Unknown plan."), 400
    if spec.get("requires") == "student" and not is_verified_student(user):
        return (jsonify(success=False,
                        error="Verify your academic email before taking "
                              "the student price."), 400)

    try:
        matched = verify_signature(order_id, payment_id, signature)
    except RazorpayNotConfigured:
        return (jsonify(success=False,
                        error="Payments are not switched on yet."), 401)

    if not matched:
        return (jsonify(success=False,
                        error="Payment signature verification failed."), 400)

    try:
        order = razorpay_fetch_order(order_id)
        payment = razorpay_fetch_payment(payment_id)
    except RazorpayNotConfigured:
        return (jsonify(success=False,
                        error="Payments are not switched on yet."), 401)
    except RAZORPAY_ERRORS as exc:
        current_app.logger.warning(
            "razorpay confirmation failed for user %s: %s", user.id, exc)
        return (jsonify(success=False,
                        error="Could not confirm this payment with "
                              "Razorpay."), 400)

    expected = _expected_amount(plan_key, currency)
    if int(order.get("amount") or -1) != expected \
            or str(order.get("currency") or "").upper() != currency.upper() \
            or str(payment.get("order_id") or "") != str(order_id) \
            or int(payment.get("amount") or -1) != expected \
            or payment.get("status") != "captured":
        return (jsonify(success=False,
                        error="Payment could not be confirmed for this "
                              "plan."), 400)

    row = service.grant_razorpay(user, plan_key, payment_id, order_id,
                                 expected, currency)
    return jsonify(success=True, verified=True, plan=plan_key,
                   order_id=order_id, payment_id=payment_id,
                   pro_until=(row.current_period_end.isoformat()
                              if row is not None
                              and row.current_period_end else None))


@billing_bp.route("/billing/success")
@login_required
def success():
    state = service.subscription_state(current_user())
    return render_template("billing/success.html", state=state)
