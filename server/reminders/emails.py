"""One reminder email: a section per kind, with a one-click unsubscribe."""

from typing import TYPE_CHECKING

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from server.reminders import tokens
from server.reminders.kinds import KINDS, REASONS
from server.task.helpers import html_to_text

if TYPE_CHECKING:
    from server.reminders.run import Email

MAILTO = "mailto:operations@indiaultimate.org"


def build(email: "Email") -> EmailMultiAlternatives:
    kinds = [KINDS[name] for name in email.kinds]
    subject = (
        kinds[0].subject(email.items)
        if len(kinds) == 1
        else f"{len(email.items)} things to do on India Ultimate Hub"
    )
    groups = {kind.group for kind in kinds}
    settings_url = f"{settings.PUBLIC_URL}/settings/emails"
    headers = {"List-Unsubscribe": f"<{settings_url}>, <{MAILTO}>"}
    unsubscribe_url = settings_url
    if len(groups) == 1:
        token = tokens.mint(email.user, kinds[0].group)
        unsubscribe_url = f"{settings.PUBLIC_URL}/reminders/unsubscribe?t={token}"
        one_click = f"{settings.PUBLIC_URL}/api/reminders/unsubscribe/one-click?t={token}"
        headers = {
            "List-Unsubscribe": f"<{one_click}>, <{MAILTO}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        }
    context = {
        "first_name": email.user.first_name,
        "subject": subject,
        "reason": REASONS[kinds[0].group] if len(groups) == 1 else "",
        "site_url": settings.PUBLIC_URL,
        "sections": [
            {"kind": kind, "items": [i for i in email.items if i.kind == kind.name]}
            for kind in kinds
        ],
        "unsubscribe_url": unsubscribe_url,
        "settings_url": settings_url,
    }
    html = render_to_string("emails/reminders/email.html", context)
    message = EmailMultiAlternatives(
        subject=subject,
        body=html_to_text(html),
        from_email=settings.EMAIL_HOST_USER,
        to=[email.user.email],
        headers=headers,
    )
    message.attach_alternative(html, "text/html")
    return message
