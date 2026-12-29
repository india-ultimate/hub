"""Emails about a team's roster."""

from urllib.parse import quote

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from server.core.models import Team
from server.registration.limits import Over, describe, removal, removal_ticket_href, to_remove
from server.task.helpers import queue_emails
from server.tournament.models import Event


def email_team_over_limit(event: Event, team: Team, overs: list[Over]) -> int:
    """Queue one email to the team's admins; returns how many were queued."""
    admins = [a for a in team.admins.all() if a.email]
    if not admins:
        return 0
    site = settings.PUBLIC_URL
    page = f"{site}/tournament/{quote(event.slug or '')}/team/{quote(team.slug or '')}/registration"
    ticket = site + removal_ticket_href(event, team, overs)
    over = to_remove(overs)
    who = "player" if over == 1 else "players"
    context = {
        "event": event,
        "team": team,
        "limits": describe(overs),
        "over": over,
        "removal": removal(overs),
        "who": who,
        "page": page,
        "ticket": ticket,
    }
    text = (
        f"Hi,\n\n{team.name}'s roster for {event.title} is over the limit: "
        f"{describe(overs)}. Its registration is not valid until "
        f"{removal(overs)} {'is' if over == 1 else 'are'} removed.\n\n"
        "To fix it, raise a ticket that names the players to remove. Each removed "
        f"player is refunded to whoever paid.\n\nRaise the ticket: {ticket}\n"
        f"Your registration page: {page}\n"
    )
    html = render_to_string("emails/roster_over_limit.html", context)
    messages = []
    for admin in admins:
        msg = EmailMultiAlternatives(
            subject=f"Your roster for {event.title} is over the limit",
            body=text,
            from_email=settings.EMAIL_HOST_USER,
            to=[admin.email],
        )
        msg.attach_alternative(html, "text/html")
        messages.append(msg)
    queue_emails(messages)
    return len(messages)
