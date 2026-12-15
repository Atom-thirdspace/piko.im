import uuid
from datetime import timedelta

from sqlalchemy.exc import IntegrityError

from ..models import (Subscription, _utcnow, active_seat,
                      active_subscription, db, licensed_team,
                      owned_licensed_team, owned_live_classroom)
from .plans import PLAN_DAYS


# --------------------------------------------------------------------------- #
# entitlement
# --------------------------------------------------------------------------- #

def is_pro(user):
    return pro_source(user) is not None


def pro_source(user):
    """Why this user has Pro: (kind, row) or None.

    Order matters. Their own subscription wins, so a teacher who also sits in
    a colleague's class still sees their own billing. Owning a classroom
    comes next - whoever pays for the room is never the one locked out of it.
    """
    sub = active_subscription(user)
    if sub is not None:
        return ("subscription", sub)
    owned_room = owned_live_classroom(user)
    if owned_room is not None:
        return ("classroom_owner", owned_room)

    owned_team = owned_licensed_team(user)
    if owned_team is not None:
        return ("team_owner", owned_team)

    seat = active_seat(user)
    if seat is not None:
        return ("classroom", seat)

    team = licensed_team(user)
    if team is not None:
        return ("team", team)

    return None


def subscription_state(user):
    kind_row = pro_source(user)
    kind = kind_row[0] if kind_row else None
    sub = kind_row[1] if kind == "subscription" else None
    seat = kind_row[1] if kind == "classroom" else None
    room = (kind_row[1] if kind == "classroom_owner"
            else (seat.classroom if seat else None))
    team = kind_row[1] if kind in ("team", "team_owner") else None

    owns = kind in ("classroom_owner", "team_owner")
    group = room or team
    return {
        "pro": kind is not None,
        "via": kind,
        "subscription": sub,
        "classroom": room,
        "team": team,
        # Whichever group is paying, so a template can branch on one value.
        "group": group,
        "group_kind": "team" if team else ("classroom" if room else None),
        # True when the group is theirs, so the UI offers the roster rather
        # than telling them to ask whoever runs it.
        "owns_classroom": kind == "classroom_owner",
        "owns_group": owns,
        "plan": sub.plan if sub else (
            "team" if team else ("classroom" if room else "")),
        "renews_at": sub.current_period_end if sub else (
            room.expires_at if room else (
                team.licence_expires_at if team else None)),
        "ending": bool(sub and sub.cancel_at_period_end),
        # Razorpay payments are one-time: there is no provider portal and
        # nothing renews, so there is nothing for a user to manage.
        "manageable": False,
    }


# --------------------------------------------------------------------------- #
# complimentary access
# --------------------------------------------------------------------------- #

def grant_manual(user, admin, months=12, note=""):
    ends = _utcnow() + timedelta(days=30 * max(1, int(months)))
    row = Subscription(
        user_id=user.id,
        # polar_subscription_id is the legacy unique provider-reference
        # column; manual and Razorpay rows store their own reference there
        # ("manual:<uuid>" / "razorpay:<payment_id>") so no schema
        # migration is needed.
        polar_subscription_id="manual:" + uuid.uuid4().hex,
        source="manual",
        status="active",
        plan="complimentary",
        amount=0,
        note=(note or "")[:2000],
        granted_by_id=admin.id,
        started_at=_utcnow(),
        current_period_start=_utcnow(),
        current_period_end=ends,
        event_at=_utcnow(),
    )
    db.session.add(row)
    db.session.commit()
    return row


def end_manual(row):
    if not row.is_manual:
        return False
    row.status = "canceled"
    row.ends_at = _utcnow()
    row.canceled_at = _utcnow()
    db.session.commit()
    return True


# --------------------------------------------------------------------------- #
# Razorpay payments
# --------------------------------------------------------------------------- #

def grant_razorpay(user, plan_key, payment_id, order_id, amount, currency):
    """Record a verified Razorpay payment and activate Pro for its period.

    Idempotent on the payment id: the modal handler can be retried without
    granting twice. A repurchase while Pro is still running stacks onto the
    current period end instead of replacing it.
    """
    provider_id = ("razorpay:" + str(payment_id))[:64]
    row = db.session.execute(
        db.select(Subscription).filter_by(polar_subscription_id=provider_id)
    ).scalar_one_or_none()
    if row is not None:
        return row

    now = _utcnow()
    current = active_subscription(user)
    base = now
    if current is not None and current.current_period_end \
            and current.current_period_end > now:
        base = current.current_period_end
    days = PLAN_DAYS.get(plan_key, 30)

    row = Subscription(
        user_id=user.id,
        polar_subscription_id=provider_id,
        source="razorpay",
        status="active",
        plan=str(plan_key)[:32],
        amount=int(amount or 0),
        currency=str(currency or "usd").lower()[:8],
        recurring_interval="month" if plan_key == "monthly" else "year",
        recurring_interval_count=1,
        started_at=now,
        current_period_start=now,
        current_period_end=base + timedelta(days=days),
        event_at=now,
        note=("razorpay order %s" % order_id)[:2000],
    )
    db.session.add(row)
    try:
        db.session.commit()
    except IntegrityError:
        # A concurrent retry recorded the same payment first.
        db.session.rollback()
        return db.session.execute(
            db.select(Subscription).filter_by(
                polar_subscription_id=provider_id)
        ).scalar_one_or_none()
    return row
