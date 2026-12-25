"""Who follows a ticket, and the emails they get when it changes."""

from typing import Any

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from server.core.models import User
from server.task.helpers import html_to_text, queue_emails
from server.ticket.access import handlers
from server.ticket.models import Ticket

RAISED = "You get this because you raised this ticket."
ASSIGNED = "You get this because you are assigned to this ticket."
REPLIED = "You get this because you replied on this ticket."
UPVOTED = "You get this because you upvoted this ticket. Remove your upvote to stop these emails."


def followers(ticket: Ticket, actor: User) -> dict[str, str]:
    """Each follower's email and the line saying why they get it: the ticket's creator,
    assignees, repliers and upvoters, in that order, never `actor`. A private ticket
    goes only to its creator and those who can open it."""
    groups = [
        (User.objects.filter(pk=ticket.created_by_id), RAISED),
        (ticket.assignees.all(), ASSIGNED),
        (User.objects.filter(ticketmessage__ticket=ticket), REPLIED),
        (ticket.upvoters.all(), UPVOTED),
    ]
    found: dict[str, str] = {}
    for users, reason in groups:
        people = users.exclude(pk=actor.pk).exclude(email="").exclude(email__isnull=True)
        # Someone who replied or upvoted while it was public must not keep reading it
        if ticket.is_private and reason != RAISED:
            people = people.filter(pk__in=handlers(ticket).values("pk"))
        for email in people.values_list("email", flat=True):
            found.setdefault(email, reason)
    return found


def _queue(
    ticket: Ticket, actor: User, subject: str, template: str, context: dict[str, Any]
) -> None:
    """One email per follower, so no one sees another's address."""
    messages = []
    for email, reason in followers(ticket, actor).items():
        html = render_to_string(
            template,
            {**context, "ticket": ticket, "reason": reason, "site_url": settings.PUBLIC_URL},
        )
        message = EmailMultiAlternatives(
            subject=subject,
            body=html_to_text(html),
            from_email=settings.EMAIL_HOST_USER,
            to=[email],
        )
        message.attach_alternative(html, "text/html")
        messages.append(message)
    queue_emails(messages)


def email_message(ticket: Ticket, sender: User, message: str) -> None:
    """Tell the ticket's followers about a new message on it."""
    _queue(
        ticket,
        sender,
        f"New message on Ticket #{ticket.id}: {ticket.title}",
        "emails/ticket_message.html",
        {"sender": sender, "message": message},
    )


def email_status(ticket: Ticket, actor: User) -> None:
    """Tell the ticket's followers its status changed."""
    _queue(
        ticket,
        actor,
        f"Ticket #{ticket.id} is now {ticket.get_status_display()}: {ticket.title}",
        "emails/ticket_status.html",
        {"actor": actor},
    )
