"""Checks on the keys a Razorpay person pastes in while setting up an account."""

import re
import secrets
from typing import NamedTuple

import razorpay
from django.conf import settings
from django.db.models import Q

from server.payment_account.models import PaymentAccount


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
