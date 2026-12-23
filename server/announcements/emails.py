"""
Email functions for announcements
"""

import re
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from typing import Any

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db.models import QuerySet
from django.template.loader import render_to_string

from server.announcements.access import members_only_readers
from server.announcements.models import Announcement
from server.core.models import User
from server.reminders import tokens
from server.reminders.emails import MAILTO
from server.reminders.models import ReminderOptOut
from server.subscription.models import Subscription
from server.task.helpers import queue_emails
from server.task.models import Task

CONTENT_PREVIEW_LENGTH = 300
LOCKED_PREVIEW = "This announcement is for India Ultimate members."
GROUP = "announcements"


def _opted_out() -> QuerySet[ReminderOptOut, Any]:
    return ReminderOptOut.objects.filter(group=GROUP).values("user_id")


def send_announcement_to_all_users(announcement: Announcement) -> list[Task]:
    """
    Queue announcement emails to users with player profiles

    :param announcement: Announcement instance
    :return: List of created Task objects
    """
    users = (
        User.objects.filter(email__isnull=False, player_profile__isnull=False)
        .exclude(email="")
        .exclude(pk__in=_opted_out())
    )
    recipients = list(users.values_list("email", "pk"))
    if not announcement.is_members_only:
        return _queue_announcement_emails(announcement, recipients)

    # Readers get the usual preview; everyone else only hears the post exists.
    readers = set(members_only_readers(users).values_list("email", flat=True))
    return _queue_announcement_emails(
        announcement,
        sorted(recipients, key=lambda recipient: recipient[0] not in readers),
        locked={email for email, _ in recipients} - readers,
    )


def send_announcement_to_members(announcement: Announcement) -> list[Task]:
    """
    Queue announcement emails to users with active subscriptions

    :param announcement: Announcement instance
    :return: List of created Task objects
    """
    active_subscriptions = (
        Subscription.objects.current().filter(is_active=True).exclude(player__user__in=_opted_out())
    )
    recipients = list(
        active_subscriptions.values_list("player__user__email", "player__user_id").distinct()
    )
    return _queue_announcement_emails(announcement, recipients)


def send_announcement_to_email(announcement: Announcement, email: str) -> list[Task]:
    """
    Queue announcement email to a single email address

    :param announcement: Announcement instance
    :param email: Email address
    :return: List of created Task objects (single task)
    """
    user_id = User.objects.filter(email=email).values_list("pk", flat=True).first()
    return _queue_announcement_emails(announcement, [(email, user_id)])


def _normalize_email(email: str) -> str:
    """
    Normalize email by removing plus addressing (user+tag@domain.com -> user@domain.com)

    :param email: Email address
    :return: Normalized email address
    """
    if "+" in email and "@" in email:
        local_part, domain = email.rsplit("@", 1)
        if "+" in local_part:
            local_part = local_part.split("+")[0]
        return f"{local_part}@{domain}"
    return email


def _queue_announcement_emails(
    announcement: Announcement,
    recipients: Sequence[tuple[str, int | None]],
    *,
    locked: AbstractSet[str] = frozenset(),
) -> list[Task]:
    """
    Create and queue announcement email tasks

    :param announcement: Announcement instance
    :param recipients: Recipient email addresses, each with its user's id if known
    :param locked: Recipients who get a members-only note instead of a preview
    :return: List of created Task objects
    """
    if not recipients:
        return []

    # Deduplicate recipients by normalizing emails (handle plus addressing)
    seen_normalized: set[str] = set()
    unique_recipients = []

    for email, user_id in recipients:
        normalized = _normalize_email(email.lower())
        if normalized not in seen_normalized:
            seen_normalized.add(normalized)
            unique_recipients.append((email, user_id))

    site_url = settings.PUBLIC_URL
    announcement_url = f"{site_url}/announcement/{announcement.slug}"

    # Strip HTML tags for plain text version
    plain_text_content = re.sub(r"<[^>]+>", "", announcement.content)
    plain_text_content = re.sub(r"\s+", " ", plain_text_content).strip()
    plain_text_preview = plain_text_content[:CONTENT_PREVIEW_LENGTH]
    if len(plain_text_content) > CONTENT_PREVIEW_LENGTH:
        plain_text_preview += "..."

    # For HTML preview, escape HTML characters and wrap in paragraph tags
    from django.utils.html import escape

    messages: list[EmailMultiAlternatives] = []
    for recipient_email, user_id in unique_recipients:
        unsubscribe_url, headers = "", {}
        if user_id is not None:
            token = tokens.mint(User(pk=user_id), GROUP)
            unsubscribe_url = f"{site_url}/reminders/unsubscribe?t={token}"
            one_click = f"{site_url}/api/reminders/unsubscribe/one-click?t={token}"
            headers = {
                "List-Unsubscribe": f"<{one_click}>, <{MAILTO}>",
                "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
            }
        preview = LOCKED_PREVIEW if recipient_email in locked else plain_text_preview
        content_preview = f"<p>{escape(preview)}</p>"
        html_content = render_to_string(
            "emails/announcement_notification.html",
            {
                "announcement": announcement,
                "content_preview": content_preview,
                "site_url": site_url,
                "announcement_url": announcement_url,
                "unsubscribe_url": unsubscribe_url,
            },
        )

        plain_content = f"""
New Announcement: {announcement.title}

Category: {announcement.get_type_display()}

{preview}

Read the full announcement at: {announcement_url}

---
Posted by: {announcement.author.get_full_name()}
India Ultimate Hub
"""
        if unsubscribe_url:
            plain_content += f"\nUnsubscribe from announcement emails: {unsubscribe_url}\n"

        msg = EmailMultiAlternatives(
            subject=f"📢 {announcement.title}",
            body=plain_content,
            from_email=None,
            to=[recipient_email],
            headers=headers,
        )
        msg.attach_alternative(html_content, "text/html")
        messages.append(msg)

    return queue_emails(messages)
