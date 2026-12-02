"""Before and at the start of a tournament: what directors still have to check."""

import datetime
from typing import Any

from django.conf import settings
from django.db.models import Min, Q

from server.reminders.kinds import Kind, register
from server.reminders.rules.teams import team_status
from server.reminders.run import Item, current_step, in_scope
from server.tournament.models import Match, Tournament

WINDOW_DAYS = 7


def first_match(tournament: Tournament) -> datetime.datetime | None:
    first = Match.objects.filter(tournament=tournament, time__isnull=False).aggregate(
        first=Min("time")
    )["first"]
    return first.replace(tzinfo=None) if first else None


def director_steps(
    tournament: Tournament, first: datetime.datetime | None
) -> list[tuple[str, datetime.datetime]]:
    start = tournament.event.start_date
    steps = [
        ("7", datetime.datetime.combine(start - datetime.timedelta(days=7), datetime.time(8))),
        ("1", datetime.datetime.combine(start - datetime.timedelta(days=1), datetime.time(18))),
    ]
    if first and tournament.status != Tournament.Status.LIVE:
        steps.append(("start", first - datetime.timedelta(hours=1)))
    return steps


def _sections(tournament: Tournament, step: str) -> dict[str, Any]:
    statuses = team_status(tournament)
    teams = [
        {
            "name": s.team.name,
            "issues": [
                text
                for text in (
                    "no one can enter scores" if s.no_score_role else "",
                    f"{s.unpaid} not paid for" if s.unpaid else "",
                    f"{s.not_added} accepted but not added" if s.not_added else "",
                    f"can't play yet: {', '.join(s.cant_play)}" if s.cant_play else "",
                )
                if text
            ],
        }
        for s in statuses
    ]
    return {
        "teams": [t for t in teams if t["issues"]],
        "accreditation": [
            {"name": s.team.name, "count": s.no_accreditation}
            for s in statuses
            if s.no_accreditation
        ],
        "unscheduled": Match.objects.filter(
            Q(time__isnull=True) | Q(field__isnull=True), tournament=tournament
        ).count(),
        "no_volunteers": not tournament.volunteers.exists(),
        "not_live": step == "start",
    }


def director_ready(at: datetime.datetime) -> list[Item]:
    first = at.date()
    tournaments = (
        in_scope(Tournament.objects.all())
        .filter(
            event__start_date__gte=first,
            event__start_date__lte=first + datetime.timedelta(days=WINDOW_DAYS),
        )
        .exclude(status=Tournament.Status.COMPLETED)
        .select_related("event")
    )
    items = []
    for tournament in tournaments:
        event = tournament.event
        start = event.start_date
        match = first_match(tournament)
        closes = match or datetime.datetime.combine(start, datetime.time.min)
        step = current_step(director_steps(tournament, match), closes, at)
        if step is None:
            continue
        sections = _sections(tournament, step)
        count = (
            sum(len(t["issues"]) for t in sections["teams"])
            + len(sections["accreditation"])
            + bool(sections["unscheduled"])
            + bool(sections["no_volunteers"])
            + bool(sections["not_live"])
        )
        if not count:
            continue
        context = {
            "tournament": event.title,
            "start_date": start,
            "count": count,
            "manager_url": f"{settings.PUBLIC_URL}/tournament-manager",
            **sections,
        }
        items += [
            Item(
                director,
                "director_ready",
                f"t{tournament.pk}",
                step,
                context,
                tournament.pk,
                # The first match can be at 8:00, inside quiet hours an hour before.
                urgent=step == "start",
            )
            for director in tournament.directors.all()
        ]
    return items


def _subject(items: list[Item]) -> str:
    names = {i.context["tournament"] for i in items}
    count = sum(i.context["count"] for i in items)
    return f"{names.pop() if len(names) == 1 else 'Your tournaments'}: {count} thing{'s' * (count != 1)} to check"


register(
    Kind(
        "director_ready",
        "director",
        True,
        True,
        _subject,
        "emails/reminders/director_ready.html",
    ),
    director_ready,
)
