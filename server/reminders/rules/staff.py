"""Every morning: what is waiting on staff."""

import datetime
from collections.abc import Callable
from typing import Any

from django.conf import settings
from django.db.models import Q, QuerySet

from server.core.models import User
from server.mcp.shape import full_name, money
from server.mcp.tools.staff_members import admin_url
from server.mcp.tools.staff_ops import OLDEST, inbox_rows
from server.reminders.kinds import Kind, register
from server.reminders.models import ReminderSent
from server.reminders.rules.teams import team_status
from server.reminders.run import IST, Item, current_step
from server.ticket.models import Ticket
from server.tournament.models import Tournament
from server.transaction.models import RazorpayRefund

STALE_TICKET_DAYS = 2
NEW_TICKET_FALLBACK = datetime.timedelta(hours=24)
ACCREDITATION_DAYS = 14


def _section(rows: QuerySet[Any], line: Callable[[Any], dict[str, str]]) -> dict[str, Any]:
    return {"count": rows.count(), "oldest": [line(r) for r in rows[:OLDEST]]}


def _ticket(t: Ticket) -> dict[str, str]:
    return {
        "text": f"{t.title} ({full_name(t.created_by)})",
        "url": f"{settings.PUBLIC_URL}/tickets/{t.pk}",
    }


def _refund(r: RazorpayRefund) -> dict[str, str]:
    return {
        "text": f"{money(r.amount)['amount']} for order {r.transaction_id}",
        "note": r.error,
        "url": admin_url("server_razorpaytransaction_change", r.transaction_id),
    }


def _accreditation(at: datetime.datetime) -> list[dict[str, Any]]:
    first = at.date()
    tournaments = (
        Tournament.objects.filter(
            event__start_date__gte=first,
            event__start_date__lte=first + datetime.timedelta(days=ACCREDITATION_DAYS),
        )
        .exclude(status=Tournament.Status.COMPLETED)
        .select_related("event")
    )
    out = []
    for tournament in tournaments:
        count = sum(s.no_accreditation for s in team_status(tournament))
        if count:
            out.append({"name": tournament.event.title, "count": count})
    return out


def staff_daily(at: datetime.datetime) -> list[Item]:
    day = at.date()
    due = datetime.datetime.combine(day, datetime.time(9))
    step = current_step([(day.isoformat(), due)], due + datetime.timedelta(days=1), at)
    if step is None:
        return []
    stamp = (at - IST).replace(tzinfo=datetime.UTC)
    rows = inbox_rows(stamp)
    staff = list(User.objects.filter(is_staff=True, is_active=True))
    last_sent: dict[int, datetime.datetime] = {}
    for user_id, sent_at in (
        ReminderSent.objects.filter(user__in=staff, kind="staff_daily")
        .order_by("sent_at")
        .values_list("user_id", "sent_at")
    ):
        last_sent[user_id] = sent_at
    shared: dict[str, Any] = {
        "stale_tickets": _section(
            rows["open_tickets"]
            .filter(created_at__lt=stamp - datetime.timedelta(days=STALE_TICKET_DAYS))
            .select_related("created_by"),
            _ticket,
        ),
        "service_requests": _section(
            rows["service_requests"],
            lambda r: {
                "text": f"{r.type} from {full_name(r.user)}",
                "url": admin_url("server_servicerequest_change", r.pk),
            },
        ),
        "lines": _section(
            rows["lines_needing_review"],
            lambda line: {
                "text": f"{full_name(line.player.user)}: {line.review_note}",
                "url": admin_url("server_razorpaytransaction_change", line.transaction_id),
            },
        ),
        "tasks": _section(
            rows["failed_tasks"].filter(failed_at__gte=stamp - datetime.timedelta(days=1)),
            lambda t: {"text": t.type, "url": admin_url("server_task_change", t.pk)},
        ),
        "accreditation": _accreditation(at),
        "manager_url": f"{settings.PUBLIC_URL}/tournament-manager",
        "inbox_url": f"{settings.PUBLIC_URL}/tickets/manage",
    }
    counts = [shared[k]["count"] for k in ("service_requests", "lines", "tasks")]
    counts += [shared["stale_tickets"]["count"], len(shared["accreditation"])]
    items = []
    for user in staff:
        since = last_sent.get(user.pk, stamp - NEW_TICKET_FALLBACK)
        new = _section(
            Ticket.objects.exclude(status=Ticket.Status.RESOLVED)
            .filter(created_at__gt=since)
            .select_related("created_by")
            .order_by("created_at"),
            _ticket,
        )
        # Only refunds that failed since their last email: older ones were
        # already shown, and the admin still lists them.
        failed_since = Q(failed_at__gt=since) | Q(failed_at=None, created_at__gt=since)
        refunds = _section(rows["failed_refunds"].filter(failed_since), _refund)
        if not any(counts) and not new["count"] and not refunds["count"]:
            continue
        context = {**shared, "new_tickets": new, "refunds": refunds}
        items.append(Item(user, "staff_daily", "staff", step, context))
    return items


def _subject(items: list[Item]) -> str:
    return "Staff to-do for today"


register(
    Kind(
        "staff_daily",
        "staff",
        True,
        True,
        _subject,
        "emails/reminders/staff_daily.html",
        per_tournament=False,
    ),
    staff_daily,
)
