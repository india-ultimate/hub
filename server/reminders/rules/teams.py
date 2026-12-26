"""Before a tournament: what each team admin and player still has to do."""

import datetime
from dataclasses import dataclass, field

from django.conf import settings

from server.core.models import Player, Team
from server.eligibility.check import check_event
from server.receipts.money import rupees
from server.registration.models import RosterEntry
from server.registration.state import Reason, build_context, entry_reasons, row_fee
from server.reminders import run
from server.reminders.kinds import Kind, register
from server.reminders.run import Item, current_step, in_scope, recipients_for
from server.tournament.models import Registration, Tournament
from server.tournament.utils import ROLES_ELIGIBLE_TO_SUBMIT_SCORES

TEAM_STEPS = {"7": 7, "3": 3, "1": 1}
PLAYER_STEPS = {"7": 7, "2": 2}
DEADLINE_STEPS = {"3": 3, "1": 1}
WINDOW_DAYS = 7

# Each of these is something the player does themselves, on their own page.
PLAYER_PAGES = {
    "action.subscription": "subscription",
    "action.upgrade": "subscription",
    "waiting.waiver": "waiver",
    "waiting.coc": "code-of-conduct",
}


@dataclass
class PlayerStatus:
    player: Player
    team: Team
    todo: list[dict[str, str]]
    no_accreditation: bool


@dataclass
class TeamStatus:
    team: Team
    no_score_role: bool
    unpaid: int
    owing: (
        int  # listed, fee above 0, not paid or in checkout: they pay the late fee, held up or not
    )
    not_added: int
    cant_play: list[str]
    no_accreditation: int
    players: list[PlayerStatus] = field(default_factory=list)


def _blocks_play(reason: Reason) -> bool:
    return reason.kind == "action" or reason.code in PLAYER_PAGES


def team_status(tournament: Tournament) -> list[TeamStatus]:
    """Shared across the rules of one `collect()` run."""
    cache = run.status_cache.get()
    if cache is None:
        return _team_status(tournament)
    if tournament.pk not in cache:
        cache[tournament.pk] = _team_status(tournament)
    return cache[tournament.pk]


def _team_status(tournament: Tournament) -> list[TeamStatus]:
    event = tournament.event
    teams = list(tournament.teams.order_by("pk").prefetch_related("admins"))
    registrations = list(Registration.objects.filter(event=event).select_related("player__user"))
    entries = list(RosterEntry.objects.filter(event=event).select_related("player__user"))
    unaccredited = {
        (team.id, p.player_id)
        for team in check_event(event, [t.id for t in teams]).teams
        for p in team.players
        if any(i.key == "accreditation" for i in p.missing)
    }
    out = []
    for team in teams:
        admins = list(team.admins.all())
        rostered = [r for r in registrations if r.team_id == team.id]
        listed = [e for e in entries if e.team_id == team.id]
        unpaid = not_added = owing = 0
        names: list[str] = []
        players: dict[int, PlayerStatus] = {}
        viewer = admins[0] if admins else listed[0].player.user if listed else None
        ctx = build_context(event, team, viewer) if viewer else None
        reasons = entry_reasons(ctx) if ctx else {}
        for entry in listed:
            reason = reasons.get(entry.player_id)
            unpaid += reason is not None and reason.code == "ready"
            not_added += reason is not None and reason.code == "ready.free"
            owing += (
                ctx is not None
                and reason is not None
                and reason.kind not in ("done", "progress")
                and reason.code != "blocked.elsewhere"
                and row_fee(ctx, entry.player_id) > 0
            )
            todo = []
            if reason is not None and _blocks_play(reason):
                names.append(entry.player.user.get_full_name())
                # Other reasons, like a missing series invite, are the admin's to fix.
                if page := PLAYER_PAGES.get(reason.code):
                    url = f"{settings.PUBLIC_URL}/{page}/{entry.player_id}"
                    todo.append({"text": reason.text, "url": url})
            players[entry.player_id] = PlayerStatus(
                entry.player, team, todo, (team.id, entry.player_id) in unaccredited
            )
        for r in rostered:
            players[r.player_id] = PlayerStatus(
                r.player, team, [], (team.id, r.player_id) in unaccredited
            )
        out.append(
            TeamStatus(
                team=team,
                no_score_role=not any(
                    Registration.Role(r.role).label.lower() in ROLES_ELIGIBLE_TO_SUBMIT_SCORES
                    for r in rostered
                ),
                unpaid=unpaid,
                owing=owing,
                not_added=not_added,
                cant_play=names,
                no_accreditation=sum(p.no_accreditation for p in players.values()),
                players=list(players.values()),
            )
        )
    return out


def _closes(tournament: Tournament) -> datetime.datetime:
    return datetime.datetime.combine(tournament.event.start_date, datetime.time.min)


def team_steps(tournament: Tournament) -> list[tuple[str, datetime.datetime]]:
    return _steps(tournament, TEAM_STEPS)


def player_steps(tournament: Tournament) -> list[tuple[str, datetime.datetime]]:
    return _steps(tournament, PLAYER_STEPS)


def deadline_steps(tournament: Tournament) -> list[tuple[str, datetime.datetime]]:
    """Empty unless the event charges a late fee after the regular deadline."""
    event = tournament.event
    if not (
        event.player_late_penalty
        and event.player_late_penalty_end_date
        and event.player_late_penalty_end_date > event.player_registration_end_date
    ):
        return []
    return _steps(tournament, DEADLINE_STEPS, event.player_registration_end_date)


def _steps(
    tournament: Tournament, days: dict[str, int], day: datetime.date | None = None
) -> list[tuple[str, datetime.datetime]]:
    start = day or tournament.event.start_date
    return [
        (name, datetime.datetime.combine(start - datetime.timedelta(days=n), datetime.time(8)))
        for name, n in days.items()
    ]


def _tournaments(at: datetime.datetime) -> list[Tournament]:
    first = at.date()
    return list(
        in_scope(Tournament.objects.all())
        .filter(
            event__start_date__gt=first,
            event__start_date__lte=first + datetime.timedelta(days=WINDOW_DAYS),
        )
        .exclude(status=Tournament.Status.COMPLETED)
        .select_related("event")
    )


def team_ready(at: datetime.datetime) -> list[Item]:
    items = []
    for tournament in _tournaments(at):
        step = current_step(team_steps(tournament), _closes(tournament), at)
        if step is None:
            continue
        event = tournament.event
        for status in team_status(tournament):
            if not (
                status.no_score_role
                or status.unpaid
                or status.not_added
                or status.cant_play
                or status.no_accreditation
            ):
                continue
            context = {
                "tournament": event.title,
                "event_url": f"{settings.PUBLIC_URL}/tournament/{event.slug}",
                "team": status.team.name,
                "roster_url": (
                    f"{settings.PUBLIC_URL}/tournament/{event.slug}"
                    f"/team/{status.team.slug}/registration"
                ),
                "no_score_role": status.no_score_role,
                "unpaid": status.unpaid,
                "not_added": status.not_added,
                "cant_play": status.cant_play,
                "no_accreditation": status.no_accreditation,
                "start_date": event.start_date,
            }
            key = f"t{tournament.pk}:team{status.team.pk}"
            items += [
                Item(admin, "team_ready", key, step, context, tournament.pk)
                for admin in status.team.admins.all()
            ]
    return items


def roster_deadline(at: datetime.datetime) -> list[Item]:
    items = []
    first = at.date()
    tournaments = (
        in_scope(Tournament.objects.all())
        .filter(
            event__player_late_penalty__gt=0,
            event__player_registration_end_date__gte=first,
            event__player_registration_end_date__lte=first + datetime.timedelta(days=3),
        )
        .exclude(status=Tournament.Status.COMPLETED)
        .select_related("event")
    )
    for tournament in tournaments:
        event = tournament.event
        deadline = event.player_registration_end_date
        closes = datetime.datetime.combine(deadline + datetime.timedelta(days=1), datetime.time.min)
        step = current_step(deadline_steps(tournament), closes, at)
        if step is None:
            continue
        for status in team_status(tournament):
            if not status.owing:
                continue
            context = {
                "tournament": event.title,
                "event_url": f"{settings.PUBLIC_URL}/tournament/{event.slug}",
                "team": status.team.name,
                "roster_url": (
                    f"{settings.PUBLIC_URL}/tournament/{event.slug}"
                    f"/team/{status.team.slug}/registration"
                ),
                "unpaid": status.owing,
                "deadline": deadline,
                "penalty": rupees(event.player_late_penalty),
                "late_end": event.player_late_penalty_end_date,
            }
            key = f"t{tournament.pk}:team{status.team.pk}:deadline"
            items += [
                Item(admin, "roster_deadline", key, step, context, tournament.pk)
                for admin in status.team.admins.all()
            ]
    return items


def player_ready(at: datetime.datetime) -> list[Item]:
    items = []
    for tournament in _tournaments(at):
        step = current_step(player_steps(tournament), _closes(tournament), at)
        if step is None:
            continue
        event = tournament.event
        seen: set[int] = set()
        for status in team_status(tournament):
            for p in status.players:
                if p.player.pk in seen or not (p.todo or p.no_accreditation):
                    continue
                seen.add(p.player.pk)
                context = {
                    "tournament": event.title,
                    "event_url": f"{settings.PUBLIC_URL}/tournament/{event.slug}",
                    "team": p.team.name,
                    "player": p.player.user.get_full_name(),
                    "todo": p.todo,
                    "no_accreditation": p.no_accreditation,
                    "accreditation_url": f"{settings.PUBLIC_URL}/accreditation/{p.player.pk}",
                    "start_date": event.start_date,
                }
                key = f"t{tournament.pk}:p{p.player.pk}"
                items += [
                    Item(user, "player_ready", key, step, context, tournament.pk)
                    for user in recipients_for(p.player)
                ]
    return items


def _team_subject(items: list[Item]) -> str:
    count = sum(
        i.context["no_score_role"]
        + i.context["unpaid"]
        + i.context["not_added"]
        + len(i.context["cant_play"])
        + i.context["no_accreditation"]
        for i in items
    )
    names = {i.context["tournament"] for i in items}
    where = names.pop() if len(names) == 1 else "your tournaments"
    return f"{count} thing{'s' * (count != 1)} to do before {where}"


def _deadline_subject(items: list[Item]) -> str:
    count = sum(i.context["unpaid"] for i in items)
    names = {i.context["tournament"] for i in items}
    where = names.pop() if len(names) == 1 else "your tournaments"
    return f"{count} player{'s' * (count != 1)} still to pay before the late fee at {where}"


def _player_subject(items: list[Item]) -> str:
    names = {i.context["tournament"] for i in items}
    return f"Get ready to play at {names.pop() if len(names) == 1 else 'your tournaments'}"


register(
    Kind(
        "team_ready",
        "team_admin",
        False,
        True,
        _team_subject,
        "emails/reminders/team_ready.html",
    ),
    team_ready,
)
register(
    Kind(
        "player_ready",
        "playing",
        False,
        True,
        _player_subject,
        "emails/reminders/player_ready.html",
    ),
    player_ready,
)
register(
    Kind(
        "roster_deadline",
        "team_admin",
        False,
        True,
        _deadline_subject,
        "emails/reminders/roster_deadline.html",
    ),
    roster_deadline,
)
