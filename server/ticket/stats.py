"""Numbers for staff on how the Help Center is doing."""

import datetime
import math
import statistics
from typing import Any

from django.db.models import Count, Prefetch

from server.ticket.access import can_handle
from server.ticket.models import Ticket, TicketCategory, TicketMessage
from server.ticket.reminders import IST, business_days_since
from server.utils import today

WEEKS = 12
OVERDUE_BUSINESS_DAYS = 3


def _day(moment: datetime.datetime) -> datetime.date:
    return moment.astimezone(IST).date()


def _monday(day: datetime.date) -> datetime.date:
    return day - datetime.timedelta(days=day.weekday())


def _spread(hours: list[float]) -> dict[str, float] | None:
    if not hours:
        return None
    ordered = sorted(hours)
    p90 = ordered[math.ceil(0.9 * len(ordered)) - 1]
    return {"median": round(statistics.median(ordered), 1), "p90": round(p90, 1)}


def _weekly(tickets: list[Ticket]) -> list[dict[str, Any]]:
    first = _monday(today()) - datetime.timedelta(weeks=WEEKS - 1)
    weeks = {first + datetime.timedelta(weeks=n): [0, 0] for n in range(WEEKS)}
    for ticket in tickets:
        if (week := weeks.get(_monday(_day(ticket.created_at)))) is not None:
            week[0] += 1
        if ticket.resolved_at and (week := weeks.get(_monday(_day(ticket.resolved_at)))):
            week[1] += 1
    return [
        {"week_start": start.isoformat(), "opened": opened, "resolved": resolved}
        for start, (opened, resolved) in weeks.items()
    ]


def _first_reply_hours(ticket: Ticket, handles: dict[tuple[int, str | None], bool]) -> float | None:
    """Hours from creation to the first message by someone who can handle it."""
    for message in ticket.messages.all():
        if message.sender_id == ticket.created_by_id:
            continue
        key = (message.sender_id, ticket.category_id)
        if key not in handles:
            handles[key] = can_handle(message.sender, ticket)
        if handles[key]:
            return (message.created_at - ticket.created_at).total_seconds() / 3600
    return None


def ticket_stats() -> dict[str, Any]:
    tickets = list(Ticket.objects.all())
    resolved = list(
        Ticket.objects.filter(resolved_at__isnull=False).prefetch_related(
            Prefetch(
                "messages",
                TicketMessage.objects.filter(is_deleted=False).select_related("sender"),
            )
        )
    )
    handles: dict[tuple[int, str | None], bool] = {}
    first_replies = [h for t in resolved if (h := _first_reply_hours(t, handles)) is not None]
    by_category = dict(Ticket.objects.values_list("category_id").annotate(n=Count("pk")).order_by())
    names = dict(TicketCategory.objects.values_list("key", "name"))
    open_now = [t for t in tickets if t.status != Ticket.Status.RESOLVED]
    return {
        "by_status": {s: sum(t.status == s for t in tickets) for s in Ticket.Status.values},
        "by_category": [
            {"key": key, "name": names.get(key, "No category"), "count": count}
            for key, count in sorted(by_category.items(), key=lambda kv: -kv[1])
        ],
        "weekly": _weekly(tickets),
        "resolved_count": len(resolved),
        "hours_to_resolve": _spread(
            [
                (t.resolved_at - t.created_at).total_seconds() / 3600
                for t in resolved
                if t.resolved_at
            ]
        ),
        "first_reply_count": len(first_replies),
        "hours_to_first_reply": _spread(first_replies),
        "open_over_three_business_days": sum(
            business_days_since(_day(t.created_at), today()) > OVERDUE_BUSINESS_DAYS
            for t in open_now
        ),
    }
