"""Emails for the payment account self-setup flow."""

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from server.core.models import User
from server.payment_account.models import INVITE_DAYS, PaymentAccount, PaymentAccountInvite
from server.task.helpers import html_to_text, queue_emails


def _queue(subject: str, template: str, to: str, context: dict[str, object]) -> None:
    html = render_to_string(template, context)
    message = EmailMultiAlternatives(
        subject=subject,
        body=html_to_text(html),
        from_email=settings.EMAIL_HOST_USER,
        to=[to],
    )
    message.attach_alternative(html, "text/html")
    queue_emails([message])


def send_invite(invite: PaymentAccountInvite) -> None:
    _queue(
        f"Connect {invite.name}'s Razorpay account to India Ultimate Hub",
        "payment_account_invite_email.html",
        invite.invitee.email,
        {
            "first_name": invite.invitee.first_name,
            "name": invite.name,
            "setup_url": f"{settings.PUBLIC_URL}/payments/setup/{invite.token}",
            "guide_url": f"{settings.PUBLIC_URL}/guides/razorpay",
            "valid_days": INVITE_DAYS,
        },
    )


def send_ready(account: PaymentAccount, inviter: User) -> None:
    _queue(
        f"{account.name}'s payment account is ready",
        "payment_account_ready_email.html",
        inviter.email,
        {"first_name": inviter.first_name, "name": account.name},
    )
