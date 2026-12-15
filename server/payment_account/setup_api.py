"""A Razorpay person connecting their own account: invite, keys, webhook secret."""

from typing import Any, cast

import razorpay
from django.db import transaction
from django.http import Http404, HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Router, Schema

from server.core.models import User
from server.payment_account.models import (
    PaymentAccount,
    PaymentAccountCheck,
    PaymentAccountInvite,
    slug_for,
)
from server.payment_account.setup import (
    check_client,
    check_keys,
    check_state,
    finish_check,
    new_webhook_secret,
    start_check,
    webhook_url,
)

router = Router()

EVENTS = ["payment.captured", "order.paid"]


class KeysBody(Schema):
    key_id: str
    key_secret: str


def _can_manage(user: User, account: PaymentAccount) -> bool:
    return user.is_staff or account.managers.filter(pk=user.pk).exists()


def managed(request: HttpRequest, slug: str) -> PaymentAccount:
    """The account if the caller may change it; not found otherwise, so an
    outsider can't tell which accounts exist."""
    user = cast(User, request.user)
    account = PaymentAccount.objects.filter(slug=slug).first()
    if account is None or not _can_manage(user, account):
        raise Http404
    return account


@router.get("/invites/{token}", response={200: dict[str, Any]})
def invite_state(request: HttpRequest, token: str) -> dict[str, Any]:
    user = cast(User, request.user)
    invite = get_object_or_404(PaymentAccountInvite, token=token)
    slug = None
    if invite.invitee_id != user.pk:
        state = "not_yours"
    elif invite.status == invite.Status.USED:
        state = "used"
        if invite.account and _can_manage(user, invite.account):
            slug = invite.account.slug
    elif invite.status == invite.Status.CANCELLED:
        state = "cancelled"
    else:
        state = "expired" if invite.is_expired else "ready"
    return {"name": invite.name, "state": state, "slug": slug}


@router.post(
    "/invites/{token}/keys",
    response={200: dict[str, Any], 400: dict[str, str], 403: dict[str, str], 409: dict[str, str]},
)
def invite_keys(request: HttpRequest, token: str, body: KeysBody) -> tuple[int, dict[str, Any]]:
    user = cast(User, request.user)
    key_id, key_secret = body.key_id.strip(), body.key_secret.strip()
    invite = get_object_or_404(PaymentAccountInvite, token=token)
    if invite.invitee_id != user.pk:
        return 403, {"message": "This invite is for someone else."}
    if invite.status != invite.Status.PENDING or invite.is_expired:
        return 409, {"message": "This invite can't be used any more."}
    problem = check_keys(key_id, key_secret)
    if problem:
        return 400, problem._asdict()
    with transaction.atomic():
        invite = PaymentAccountInvite.objects.select_for_update().get(pk=invite.pk)
        if invite.status != invite.Status.PENDING or invite.is_expired:
            return 409, {"message": "This invite can't be used any more."}
        account = PaymentAccount(
            name=invite.name, slug=slug_for(invite.name), key_id=key_id, is_active=False
        )
        account.key_secret = key_secret
        account.save()
        account.managers.add(user)
        account.viewers.add(user)
        invite.status = invite.Status.USED
        invite.account = account
        invite.save()
    return 200, {"slug": account.slug}


@router.get("/{slug}", response={200: dict[str, Any]})
def state(request: HttpRequest, slug: str) -> dict[str, Any]:
    account = managed(request, slug)
    return {
        "name": account.name,
        "slug": account.slug,
        "is_active": account.is_active,
        "verified": account.verified_at is not None,
        "key_id": account.key_id,
        "has_pending_keys": bool(account.pending_key_id),
        "has_webhook_secret": bool(account.webhook_secret_encrypted),
        "webhook_url": webhook_url(account),
        "events": EVENTS,
        "check": (
            check_state(latest) if (latest := account.checks.order_by("-pk").first()) else None
        ),
    }


@router.post("/{slug}/keys", response={200: dict[str, Any], 400: dict[str, str]})
def keys(request: HttpRequest, slug: str, body: KeysBody) -> tuple[int, dict[str, Any]]:
    account = managed(request, slug)
    key_id, key_secret = body.key_id.strip(), body.key_secret.strip()
    problem = check_keys(key_id, key_secret, account=account)
    if problem:
        return 400, problem._asdict()
    if account.is_active:
        account.pending_key_id = key_id
        account.pending_key_secret = key_secret
    else:
        account.key_id = key_id
        account.key_secret = key_secret
        account.verified_at = None
        account.pending_key_id = ""
        account.pending_key_secret_encrypted = ""
        account.pending_webhook_secret_encrypted = ""
    account.save()
    return 200, {}


@router.post("/{slug}/webhook-secret", response={200: dict[str, str]})
def webhook_secret(request: HttpRequest, slug: str) -> dict[str, str]:
    account = managed(request, slug)
    secret = new_webhook_secret()
    if account.is_active:
        account.pending_webhook_secret = secret
    else:
        account.webhook_secret = secret
    account.save()
    return {"secret": secret}


class CallbackBody(Schema):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


def _check(request: HttpRequest, slug: str, check_id: int) -> PaymentAccountCheck:
    return get_object_or_404(managed(request, slug).checks, pk=check_id)


@router.post("/{slug}/checks", response={200: dict[str, Any], 502: dict[str, str]})
def create_check(request: HttpRequest, slug: str) -> tuple[int, dict[str, Any]]:
    account = managed(request, slug)
    try:
        check, order = start_check(account)
    except Exception as error:
        return 502, {"message": f"Razorpay couldn't start the test payment: {error}"}
    return 200, {"check": check_state(check), "order": order}


@router.post(
    "/{slug}/checks/{check_id}/callback", response={200: dict[str, Any], 422: dict[str, str]}
)
def check_callback(
    request: HttpRequest, slug: str, check_id: int, body: CallbackBody
) -> tuple[int, dict[str, Any]]:
    check = _check(request, slug, check_id)
    try:
        if body.razorpay_order_id != check.order_id:
            raise razorpay.errors.SignatureVerificationError("Wrong order")
        check_client(check.account).utility.verify_payment_signature(body.dict())
    except razorpay.errors.SignatureVerificationError:
        return 422, {"message": "Razorpay's payment signature didn't match your Key Secret."}
    # A webhook may have got here first and moved the check on already.
    PaymentAccountCheck.objects.filter(
        pk=check.pk, status=PaymentAccountCheck.Status.STARTED
    ).update(payment_id=body.razorpay_payment_id, status=PaymentAccountCheck.Status.PAID)
    check.refresh_from_db()
    return 200, check_state(check)


@router.get("/{slug}/checks/{check_id}", response={200: dict[str, Any]})
def read_check(request: HttpRequest, slug: str, check_id: int) -> dict[str, Any]:
    return check_state(_check(request, slug, check_id))


@router.post("/{slug}/checks/{check_id}/refund", response={200: dict[str, Any]})
def retry_refund(request: HttpRequest, slug: str, check_id: int) -> dict[str, Any]:
    check = _check(request, slug, check_id)
    failure = finish_check(check)
    check.refresh_from_db()
    return {**check_state(check), **({"message": failure} if failure else {})}
