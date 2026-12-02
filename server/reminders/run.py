"""Collect what is due, decide who is emailed, and queue the emails once."""

import datetime
import logging
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from django.db import transaction
from django.db.models import QuerySet

from server.core.models import Guardianship, Player, User
from server.reminders.emails import build
from server.reminders.kinds import KINDS, RULES
from server.reminders.models import PausedTournament, ReminderOptOut, ReminderSent
from server.task.helpers import queue_emails
from server.tournament.models import Tournament

logger = logging.getLogger(__name__)

IST = datetime.timedelta(hours=5, minutes=30)
QUIET_FROM = 21
QUIET_UNTIL = 8


@dataclass(frozen=True)
class Item:
    user: User
    kind: str
    key: str
    step: str
    context: dict[str, Any]
    tournament_id: int | None = None
    # Sent even in quiet hours.
    urgent: bool = False


@dataclass
class Email:
    user: User
    kinds: list[str]
    items: list[Item]


# Per collect() call, so overlapping calls on threaded workers never share it.
status_cache: ContextVar[dict[int, Any] | None] = ContextVar("status_cache", default=None)
scope: ContextVar[int | None] = ContextVar("scope", default=None)


def in_scope(tournaments: "QuerySet[Tournament]") -> "QuerySet[Tournament]":
    """Only the one tournament when collect() was asked for one."""
    pk = scope.get()
    return tournaments if pk is None else tournaments.filter(pk=pk)


def collect(
    at: datetime.datetime,
    only: set[str] | None = None,
    failures: list[str] | None = None,
    tournament_id: int | None = None,
) -> list[Item]:
    """Every rule's items. A rule that raises is logged and recorded in `failures`."""
    token = status_cache.set({})
    scoped = scope.set(tournament_id)
    items: list[Item] = []
    try:
        for name, rule in RULES.items():
            if only is not None and name not in only:
                continue
            try:
                items += rule(at)
            except Exception:
                logger.exception("Reminder rule %s failed", name)
                if failures is not None:
                    failures.append(name)
    finally:
        status_cache.reset(token)
        scope.reset(scoped)
    return items


def recipients_for(player: Player) -> list[User]:
    users = [player.user] if "@" in player.user.email else []
    users += [g.user for g in Guardianship.objects.filter(player=player).select_related("user")]
    return list({user.pk: user for user in users}.values())


def current_step(
    steps: list[tuple[str, datetime.datetime]], closes: datetime.datetime, at: datetime.datetime
) -> str | None:
    """The step whose window holds `at`: from its due time to the next step's."""
    due = [name for name, when in steps if when <= at]
    return due[-1] if due and at < closes else None


def already_sent(items: list[Item]) -> set[tuple[int, str, str, str]]:
    return set(
        ReminderSent.objects.filter(user_id__in={i.user.pk for i in items}).values_list(
            "user_id", "kind", "key", "step"
        )
    )


def _ist_day_bounds(at: datetime.datetime) -> tuple[datetime.datetime, datetime.datetime]:
    start = datetime.datetime.combine(at.date(), datetime.time.min, tzinfo=datetime.UTC) - IST
    return start, start + datetime.timedelta(days=1)


def plan(items: list[Item], at: datetime.datetime) -> list[Email]:
    sent = already_sent(items)
    opted_out = set(ReminderOptOut.objects.values_list("user_id", "group"))
    paused = set(PausedTournament.objects.values_list("tournament_id", flat=True))
    quiet_now = at.hour >= QUIET_FROM or at.hour < QUIET_UNTIL
    personal_kinds = [name for name, kind in KINDS.items() if not kind.operational]
    start, end = _ist_day_bounds(at)
    digested = set(
        ReminderSent.objects.filter(
            kind__in=personal_kinds, sent_at__gte=start, sent_at__lt=end
        ).values_list("user_id", flat=True)
    )

    digests: dict[int, Email] = {}
    operational: dict[tuple[int, str], Email] = {}
    for item in items:
        kind = KINDS[item.kind]
        ident = (item.user.pk, item.kind, item.key, item.step)
        if (
            ident in sent
            or (item.user.pk, kind.group) in opted_out
            or item.tournament_id in paused
            or "@" not in item.user.email
            or not item.user.is_active
            or (kind.quiet and quiet_now and not item.urgent)
            or (not kind.operational and item.user.pk in digested)
        ):
            continue
        sent.add(ident)
        if kind.operational:
            email = operational.setdefault(
                (item.user.pk, item.kind), Email(item.user, [item.kind], [])
            )
        else:
            email = digests.setdefault(item.user.pk, Email(item.user, [], []))
            if item.kind not in email.kinds:
                email.kinds.append(item.kind)
        email.items.append(item)
    return [*digests.values(), *operational.values()]


def send(emails: list[Email], failures: list[str] | None = None) -> int:
    """Queue each email in its own transaction. One that raises is logged and skipped."""
    queued = 0
    for email in emails:
        try:
            queued += _send_one(email)
        except Exception:
            logger.exception("Reminder email to user %s failed", email.user.pk)
            if failures is not None:
                failures.append(f"user {email.user.pk}")
    return queued


def _send_one(email: Email) -> int:
    with transaction.atomic():
        # Held so two runs at once cannot both email this person.
        User.objects.select_for_update().filter(pk=email.user.pk).first()
        sent = already_sent(email.items)
        items = [i for i in email.items if (i.user.pk, i.kind, i.key, i.step) not in sent]
        if not items:
            return 0
        ReminderSent.objects.bulk_create(
            [ReminderSent(user=i.user, kind=i.kind, key=i.key, step=i.step) for i in items]
        )
        kinds = [k for k in email.kinds if any(i.kind == k for i in items)]
        queue_emails([build(Email(email.user, kinds, items))])
        return 1


import server.reminders.rules  # noqa: F401
