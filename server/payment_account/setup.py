"""Checks on the keys a Razorpay person pastes in while setting up an account."""

import logging
import re
import secrets
from typing import Any, NamedTuple

import razorpay
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils.timezone import now

from server.core.models import User
from server.payment_account.emails import send_ready
from server.payment_account.models import (
    CHECK_AMOUNT,
    PaymentAccount,
    PaymentAccountCheck,
    PaymentAccountInvite,
)

CHECK_GIVE_UP_SECONDS = 180

logger = logging.getLogger(__name__)


class KeyProblem(NamedTuple):
    field: str  # "key_id" or "key_secret"
    message: str


def check_keys(
    key_id: str, key_secret: str, account: PaymentAccount | None = None
) -> KeyProblem | None:
    """The first thing wrong with these keys, or None if Razorpay accepts them."""
    if not re.fullmatch(r"rzp_(test|live)_\w+", key_id):
        return KeyProblem("key_id", "A Key ID starts with rzp_live_ (or rzp_test_ for testing).")
    ours = settings.RAZORPAY_KEY_ID
    server_is_test = not ours or ours.startswith("rzp_test_")
    if key_id.startswith("rzp_test_") != server_is_test:
        if server_is_test:
            return KeyProblem("key_id", "These are live keys. This Hub only takes test keys.")
        return KeyProblem(
            "key_id",
            "These are test keys. Hub needs Live mode keys: switch Razorpay to Live mode "
            "and generate keys there.",
        )
    if key_id == ours:
        return KeyProblem(
            "key_id", "That's India Ultimate's own Key ID. Use your association's Razorpay account."
        )
    others = PaymentAccount.objects.filter(Q(key_id=key_id) | Q(pending_key_id=key_id))
    if account:
        others = others.exclude(pk=account.pk)
    if others.exists():
        return KeyProblem(
            "key_id",
            "This Key ID is already connected to Hub. Ask the IU Tech Team if that's unexpected.",
        )
    try:
        razorpay.Client(auth=(key_id, key_secret)).order.all({"count": 1})
    except razorpay.errors.BadRequestError as error:
        if "authentication" in str(error).lower():
            return KeyProblem(
                "key_secret",
                "Razorpay didn't accept this Key ID and Key Secret together. "
                "Check you copied the secret for this Key ID.",
            )
        return KeyProblem("key_secret", f"Razorpay said: {error}")
    except Exception as error:
        return KeyProblem("key_secret", f"Razorpay said: {error}")
    return None


def new_webhook_secret() -> str:
    return secrets.token_urlsafe(32)


def webhook_url(account: PaymentAccount) -> str:
    return f"{settings.PUBLIC_URL}/api/transactions/razorpay/webhook/{account.slug}"


def check_client(account: PaymentAccount) -> razorpay.Client:
    return razorpay.Client(auth=(account.check_key_id(), account.check_key_secret()))


def start_check(account: PaymentAccount) -> tuple[PaymentAccountCheck, dict[str, Any]]:
    order = check_client(account).order.create(
        {"amount": CHECK_AMOUNT, "currency": "INR", "notes": {"hub_check": "1"}}
    )
    check = PaymentAccountCheck.objects.create(account=account, order_id=order["id"])
    return check, {
        "key": account.check_key_id(),
        "order_id": check.order_id,
        "amount": CHECK_AMOUNT,
        "currency": "INR",
        "name": "India Ultimate Hub",
        "description": "₹1 test, refunded automatically",
    }


def record_webhook(account: PaymentAccount, data: dict[str, Any]) -> bool:
    """True when the event was about one of this account's checks."""
    entity = data["payload"]["payment"]["entity"]
    check = account.checks.filter(order_id=entity.get("order_id")).first()
    if check is None:
        return False
    PaymentAccountCheck.objects.filter(pk=check.pk, refund_id="").update(
        payment_id=entity["id"], status=PaymentAccountCheck.Status.WEBHOOK
    )
    finish_check(check)
    return True


def finish_check(check: PaymentAccountCheck) -> str | None:
    """Refund the ₹1 and, the first time any check gets this far, switch the
    account on. Only a check whose webhook arrived is refunded, so this can't
    be used to skip that proof; a refunded check is left alone. Returns
    Razorpay's message when the refund failed."""
    status, problems = PaymentAccountCheck.Status, PaymentAccountCheck.Problem
    ready_for: tuple[PaymentAccount, User] | None = None
    with transaction.atomic():
        check = PaymentAccountCheck.objects.select_for_update().get(pk=check.pk)
        retry = check.status == status.FAILED and check.problem == problems.REFUND_FAILED
        if check.refund_id or not check.payment_id or not (check.status == status.WEBHOOK or retry):
            return None
        account = check.account
        try:
            refund = check_client(account).payment.refund(
                check.payment_id, {"amount": CHECK_AMOUNT}
            )
            failure = None if refund.get("status") in ("pending", "processed") else "not refunded"
        except Exception as error:
            logger.warning(
                "Refund of check %s failed: %s: %s", check.pk, type(error).__name__, error
            )
            failure = str(error) or type(error).__name__
        if failure:
            check.status = status.FAILED
            check.problem = problems.REFUND_FAILED
            check.save()
            return failure
        check.refund_id = refund["id"]
        check.status = status.REFUNDED
        check.problem = ""
        check.save()
        first = account.promote()
        invite = PaymentAccountInvite.objects.filter(account=account).first()
        if first and invite and invite.invited_by:
            ready_for = account, invite.invited_by
    # Outside the transaction: the refund happened at Razorpay and must stay recorded.
    if ready_for:
        try:
            send_ready(*ready_for)
        except Exception:
            logger.exception("Could not queue the ready email for account %s", ready_for[0].pk)
    return None


def _diagnose(check: PaymentAccountCheck) -> str:
    problems = PaymentAccountCheck.Problem
    account = check.account
    if account.last_bad_signature_at and account.last_bad_signature_at > check.created_at:
        return problems.BAD_SIGNATURE
    if account.last_other_event_at and account.last_other_event_at > check.created_at:
        return problems.WRONG_EVENTS
    try:
        authorized = (
            check_client(account).payment.fetch(check.payment_id).get("status") == "authorized"
        )
    except Exception as error:
        logger.warning(
            "Fetching payment of check %s failed: %s: %s", check.pk, type(error).__name__, error
        )
        authorized = False
    return problems.NOT_CAPTURED if authorized else problems.NO_WEBHOOK


def check_state(check: PaymentAccountCheck) -> dict[str, Any]:
    age = int((now() - check.created_at).total_seconds())
    if (
        check.status == PaymentAccountCheck.Status.PAID
        and not check.problem
        and age > CHECK_GIVE_UP_SECONDS
    ):
        # A conditional write: a refund may have landed while Razorpay was asked.
        PaymentAccountCheck.objects.filter(
            pk=check.pk, status=PaymentAccountCheck.Status.PAID, problem=""
        ).update(problem=_diagnose(check))
        check.refresh_from_db()
    return {"id": check.pk, "status": check.status, "problem": check.problem, "seconds": age}
