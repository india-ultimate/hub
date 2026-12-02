"""On match days: who still owes a score or a spirit score, and what directors must sort out."""

import datetime
from typing import Any, cast

from django.conf import settings

from server.core.models import Team, User
from server.reminders.kinds import Kind, register
from server.reminders.run import Item, current_step, in_scope
from server.tournament.models import Match, Registration, Tournament
from server.tournament.utils import ROLES_ELIGIBLE_TO_SUBMIT_SCORES

SCORE_GRACE = datetime.timedelta(minutes=30)
LATE_AFTER = datetime.timedelta(hours=2)
WINDOW = datetime.timedelta(days=7)
SPIRIT_FROM = datetime.time(8)
SPIRIT_UNTIL = datetime.time(21)


def _ist(match: Match) -> datetime.datetime:
    return cast(datetime.datetime, match.time).replace(tzinfo=None)


def _slot_end(match: Match) -> datetime.datetime:
    return _ist(match) + datetime.timedelta(minutes=match.duration_mins)


def _score_users(tournament: Tournament) -> dict[int, tuple[list[User], bool]]:
    """Who to email per team, and whether they can submit: eligible roster roles, else the admins.

    Only roster roles can submit; admins are told how to fix the roster instead.
    """
    by_team: dict[int, list[User]] = {}
    for reg in Registration.objects.filter(event=tournament.event).select_related("player__user"):
        if Registration.Role(reg.role).label.lower() in ROLES_ELIGIBLE_TO_SUBMIT_SCORES:
            by_team.setdefault(reg.team_id, []).append(reg.player.user)
    out = {team_id: (users, True) for team_id, users in by_team.items()}
    for team in tournament.teams.prefetch_related("admins"):
        if team.pk not in out:
            out[team.pk] = (list(team.admins.all()), False)
    return out


def _links(tournament: Tournament, team: Team, can_submit: bool) -> dict[str, Any]:
    event = tournament.event
    page = f"{settings.PUBLIC_URL}/tournament/{event.slug}"
    return {
        "can_submit": can_submit,
        "score_url": page if can_submit else f"{page}/team/{team.slug}/registration",
    }


def _matches(tournament: Tournament) -> list[Match]:
    return list(
        Match.objects.filter(
            tournament=tournament,
            time__isnull=False,
            team_1__isnull=False,
            team_2__isnull=False,
        ).select_related("team_1", "team_2", "suggested_score_team_1", "suggested_score_team_2")
    )


def _live() -> list[Tournament]:
    return list(
        in_scope(Tournament.objects.all())
        .filter(status=Tournament.Status.LIVE)
        .select_related("event")
        .prefetch_related("directors")
    )


def _teams(match: Match) -> tuple[Team, Team]:
    return cast(Team, match.team_1), cast(Team, match.team_2)


def _title(match: Match) -> str:
    team_1, team_2 = _teams(match)
    return f"{team_1.name} vs {team_2.name}"


def score_due(at: datetime.datetime) -> list[Item]:
    items = []
    for tournament in _live():
        users = None
        event = tournament.event
        for match in _matches(tournament):
            due = _slot_end(match) + SCORE_GRACE
            if match.status != Match.Status.SCHEDULED:
                continue
            if current_step([("due", due)], due + WINDOW, at) is None:
                continue
            users = users or _score_users(tournament)
            for number, team in zip((1, 2), _teams(match), strict=True):
                if getattr(match, f"suggested_score_team_{number}") is not None:
                    continue
                recipients, can_submit = users.get(team.pk, ([], True))
                context = {
                    "tournament": event.title,
                    "match": _title(match),
                    "team": team.name,
                    **_links(tournament, team, can_submit),
                }
                items += [
                    Item(
                        user,
                        "score_due",
                        f"m{match.pk}:team{team.pk}",
                        "due",
                        context,
                        tournament.pk,
                    )
                    for user in recipients
                ]
    return items


def _problems(match: Match, at: datetime.datetime) -> list[tuple[str, str]]:
    # Teams can only enter scores for a scheduled match.
    if match.status != Match.Status.SCHEDULED:
        return []
    out = []
    first, second = match.suggested_score_team_1, match.suggested_score_team_2
    if (
        first
        and second
        and (first.score_team_1, first.score_team_2)
        != (
            second.score_team_1,
            second.score_team_2,
        )
    ):
        out.append(("disagree", "The two teams entered different scores."))
    if at >= _slot_end(match) + LATE_AFTER:
        out.append(("late", "No final score two hours after the match was due to end."))
    return out


def director_scores(at: datetime.datetime) -> list[Item]:
    items = []
    for tournament in _live():
        event = tournament.event
        directors = list(tournament.directors.all())
        for match in _matches(tournament):
            for reason, text in _problems(match, at):
                context = {
                    "tournament": event.title,
                    "match": _title(match),
                    "reason": reason,
                    "text": text,
                    "time": _ist(match),
                    "manager_url": f"{settings.PUBLIC_URL}/tournament-manager",
                }
                items += [
                    Item(d, "director_scores", f"m{match.pk}", reason, context, tournament.pk)
                    for d in directors
                ]
    return items


def spirit_due(at: datetime.datetime) -> list[Item]:
    yesterday = at.date() - datetime.timedelta(days=1)
    steps = [(yesterday.isoformat(), datetime.datetime.combine(at.date(), SPIRIT_FROM))]
    if current_step(steps, datetime.datetime.combine(at.date(), SPIRIT_UNTIL), at) is None:
        return []
    items = []
    for tournament in (
        in_scope(Tournament.objects.all())
        .filter(
            status__in=[Tournament.Status.LIVE, Tournament.Status.COMPLETED],
            event__end_date__gte=yesterday,
        )
        .select_related("event")
    ):
        owed: dict[int, tuple[Team, list[str]]] = {}
        for match in _matches(tournament):
            if match.status != Match.Status.COMPLETED or _ist(match).date() != yesterday:
                continue
            first, second = _teams(match)
            # spirit_score_team_N is the score team N received, given by the other team.
            if match.spirit_score_team_2_id is None:
                owed.setdefault(first.pk, (first, []))[1].append(f"against {second.name}")
            if match.spirit_score_team_1_id is None:
                owed.setdefault(second.pk, (second, []))[1].append(f"against {first.name}")
        if not owed:
            continue
        users = _score_users(tournament)
        event = tournament.event
        for team, matches in owed.values():
            recipients, can_submit = users.get(team.pk, ([], True))
            context: dict[str, Any] = {
                "tournament": event.title,
                "team": team.name,
                "matches": matches,
                **_links(tournament, team, can_submit),
            }
            items += [
                Item(
                    user,
                    "spirit_due",
                    f"t{tournament.pk}:team{team.pk}",
                    yesterday.isoformat(),
                    context,
                    tournament.pk,
                )
                for user in recipients
            ]
    return items


def _score_subject(items: list[Item]) -> str:
    if len(items) == 1:
        return f"Submit your score: {items[0].context['match']}"
    return f"Submit your scores: {len(items)} matches"


def _director_subject(items: list[Item]) -> str:
    count = len({(i.key, i.step) for i in items})
    return f"{count} score problem{'s' * (count != 1)} to check"


def _spirit_subject(items: list[Item]) -> str:
    names = {i.context["tournament"] for i in items}
    return f"Spirit scores missing at {names.pop() if len(names) == 1 else 'your tournaments'}"


register(
    Kind("score_due", "match_day", True, False, _score_subject, "emails/reminders/score_due.html"),
    score_due,
)
register(
    Kind(
        "director_scores",
        "director",
        True,
        False,
        _director_subject,
        "emails/reminders/director_scores.html",
    ),
    director_scores,
)
register(
    Kind(
        "spirit_due", "match_day", False, True, _spirit_subject, "emails/reminders/spirit_due.html"
    ),
    spirit_due,
)
