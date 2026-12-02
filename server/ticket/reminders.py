"""The daily digest of tickets nobody who can handle them has answered."""

import datetime
from collections import defaultdict

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from server.core.models import User
from server.task.helpers import html_to_text
from server.ticket.access import can_handle, handlers
from server.ticket.models import Ticket
from server.utils import today

SUBJECT = "Help tickets waiting for a reply"
SATURDAY = 5
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def business_days_since(start: datetime.date, end: datetime.date) -> int:
    """Monday to Friday days after `start`, up to and including `end`."""
    days = (start + datetime.timedelta(days=n) for n in range(1, (end - start).days + 1))
    return sum(day.weekday() < SATURDAY for day in days)


def waiting_since(ticket: Ticket) -> datetime.datetime:
    """When the ticket last needed a reply: its newest message, unless a handler other
    than the ticket's creator wrote it."""
    latest = ticket.messages.filter(is_deleted=False).select_related("sender").last()
    if (
        latest is not None
        and latest.sender_id != ticket.created_by_id
        and can_handle(latest.sender, ticket)
    ):
        raise LookupError
    return latest.created_at if latest is not None else ticket.created_at


def overdue_by_recipient() -> dict[User, list[tuple[Ticket, int]]]:
    """Each person to remind, with their overdue tickets and how many business days old."""
    now = today()
    staff = list(User.objects.filter(is_staff=True, is_active=True))
    digests: dict[User, list[tuple[Ticket, int]]] = defaultdict(list)
    open_tickets = Ticket.objects.exclude(status=Ticket.Status.RESOLVED).order_by("id")
    for ticket in open_tickets.prefetch_related("assignees"):
        try:
            since = waiting_since(ticket)
        except LookupError:
            continue
        age = business_days_since(since.astimezone(IST).date(), now)
        if age < settings.TICKET_REPLY_REMINDER_DAYS:
            continue
        recipients = [user for user in ticket.assignees.all() if user.is_active]
        if ticket.is_private:
            allowed = set(handlers(ticket).values_list("pk", flat=True))
            recipients = [user for user in recipients if user.pk in allowed]
        for user in recipients or staff:
            digests[user].append((ticket, age))
    return digests


def build_digest(user: User, overdue: list[tuple[Ticket, int]]) -> EmailMultiAlternatives:
    context = {
        "site_url": settings.PUBLIC_URL,
        "first_name": user.first_name,
        "tickets": [
            {
                "id": t.id,
                "title": t.title,
                "days": age,
                "url": f"{settings.PUBLIC_URL}/tickets/{t.id}",
            }
            for t, age in overdue
        ],
    }
    html = render_to_string("emails/ticket_reminder.html", context)
    message = EmailMultiAlternatives(
        subject=SUBJECT,
        body=html_to_text(html),
        from_email=settings.EMAIL_HOST_USER,
        to=[user.email],
    )
    message.attach_alternative(html, "text/html")
    return message
