"""Email settings, unsubscribe links and the director's per-tournament switch."""

import datetime
from collections import Counter
from typing import Any

from django.conf import settings
from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from ninja import Router, Schema

from server.core.models import User
from server.reminders import tokens
from server.reminders.kinds import GROUPS, KIND_LABELS, KINDS, PHRASES
from server.reminders.models import PausedTournament, ReminderOptOut, ReminderSent
from server.reminders.rules.directors import director_steps, first_match
from server.reminders.rules.teams import deadline_steps, player_steps, team_steps
from server.reminders.run import already_sent, collect
from server.tournament.models import Match, Tournament
from server.tournament.utils import can_manage_tournament
from server.types import message_response
from server.utils import ist_now

router = Router()


class AuthenticatedHttpRequest(HttpRequest):
    user: User


class PreferenceSchema(Schema):
    group: str
    label: str
    on: bool


class PreferenceIn(Schema):
    group: str
    on: bool


class UnsubscribeSchema(Schema):
    group: str
    label: str
    phrase: str
    on: bool


class UnsubscribeIn(Schema):
    token: str
    on: bool = False


class NextSchema(Schema):
    kind: str
    label: str
    when_ist: str
    count: int | None = None


class SentSchema(Schema):
    kind: str
    label: str
    count: int


class TournamentRemindersSchema(Schema):
    paused: bool
    enabled: bool
    next: list[NextSchema]
    sent_24h: list[SentSchema]


class PausedIn(Schema):
    paused: bool


def _applicable(user: User) -> list[str]:
    groups = ["playing", "match_day", "announcements"]
    if user.admin_teams.exists():
        groups.append("team_admin")
    if user.directed_tournaments.exists():
        groups.append("director")
    if user.is_staff:
        groups.append("staff")
    return [g for g in GROUPS if g in groups]


def _preferences(user: User) -> list[dict[str, Any]]:
    off = set(ReminderOptOut.objects.filter(user=user).values_list("group", flat=True))
    return [{"group": g, "label": GROUPS[g], "on": g not in off} for g in _applicable(user)]


def _set(user: User, group: str, on: bool) -> None:
    if on:
        ReminderOptOut.objects.filter(user=user, group=group).delete()
    else:
        ReminderOptOut.objects.get_or_create(user=user, group=group)


@router.get("/preferences", response={200: list[PreferenceSchema]})
def get_preferences(request: AuthenticatedHttpRequest) -> Any:
    return 200, _preferences(request.user)


@router.put("/preferences", response={200: list[PreferenceSchema], 400: message_response})
def put_preferences(request: AuthenticatedHttpRequest, body: PreferenceIn) -> Any:
    if body.group not in _applicable(request.user):
        return 400, {"message": "Unknown email group"}
    _set(request.user, body.group, body.on)
    return 200, _preferences(request.user)


def _unsubscribe_state(user: User, group: str) -> dict[str, Any]:
    on = not ReminderOptOut.objects.filter(user=user, group=group).exists()
    return {"group": group, "label": GROUPS[group], "phrase": PHRASES[group], "on": on}


@router.get("/unsubscribe", auth=None, response={200: UnsubscribeSchema, 400: message_response})
def unsubscribe_state(request: HttpRequest, t: str) -> Any:
    found = tokens.read(t)
    user = User.objects.filter(pk=found[0]).first() if found else None
    if not found or not user or found[1] not in GROUPS:
        return 400, {"message": "This link is not valid."}
    return 200, _unsubscribe_state(user, found[1])


@router.post("/unsubscribe", auth=None, response={200: UnsubscribeSchema, 400: message_response})
@csrf_exempt
def unsubscribe(request: HttpRequest, body: UnsubscribeIn) -> Any:
    found = tokens.read(body.token)
    user = User.objects.filter(pk=found[0]).first() if found else None
    if not found or not user or found[1] not in GROUPS:
        return 400, {"message": "This link is not valid."}
    _set(user, found[1], body.on)
    return 200, _unsubscribe_state(user, found[1])


@router.post(
    "/unsubscribe/one-click", auth=None, response={200: message_response, 400: message_response}
)
@csrf_exempt
def one_click(request: HttpRequest, t: str) -> Any:
    """RFC 8058: mail providers POST `List-Unsubscribe=One-Click` here, no cookies."""
    found = tokens.read(t)
    user = User.objects.filter(pk=found[0]).first() if found else None
    if not found or not user or found[1] not in GROUPS:
        return 400, {"message": "This link is not valid."}
    _set(user, found[1], False)
    return 200, {"message": "Unsubscribed"}


def _label(kind: str) -> str:
    return KIND_LABELS.get(kind, kind)


START_LABEL = "Directors' check before the first match"


def _upcoming(tournament: Tournament, at: datetime.datetime) -> list[dict[str, Any]]:
    steps = [("team_ready", _label("team_ready"), when) for _, when in team_steps(tournament)]
    steps += [
        ("roster_deadline", _label("roster_deadline"), when)
        for _, when in deadline_steps(tournament)
    ]
    steps += [
        ("player_ready", _label("player_ready"), when) for _, when in player_steps(tournament)
    ]
    steps += [
        ("director_ready", START_LABEL if name == "start" else _label("director_ready"), when)
        for name, when in director_steps(tournament, first_match(tournament))
    ]
    return [
        {
            "kind": kind,
            "label": label,
            "when_ist": when.strftime("%Y-%m-%d %H:%M"),
            "count": None,
        }
        for kind, label, when in sorted(steps, key=lambda step: step[2])
        if when > at
    ]


def _state(tournament: Tournament) -> dict[str, Any]:
    at = ist_now()
    # Ignores the pause, so a paused director still sees what would go out.
    items = collect(
        at,
        only={n for n, k in KINDS.items() if k.per_tournament},
        tournament_id=tournament.pk,
    )
    done = already_sent(items)
    opted_out = set(ReminderOptOut.objects.values_list("user_id", "group"))
    due: dict[str, set[int]] = {}
    for item in items:
        if (
            (item.user.pk, item.kind, item.key, item.step) in done
            or (item.user.pk, KINDS[item.kind].group) in opted_out
            or not item.user.is_active
            or "@" not in item.user.email
        ):
            continue
        due.setdefault(item.kind, set()).add(item.user.pk)
    mine = f"t{tournament.pk}"
    matches = {
        f"m{pk}" for pk in Match.objects.filter(tournament=tournament).values_list("pk", flat=True)
    }
    rows = ReminderSent.objects.filter(
        sent_at__gte=timezone.now() - datetime.timedelta(hours=24)
    ).values_list("kind", "key")
    sent = Counter(
        kind for kind, key in rows if (key.split(":")[0] in matches or key.split(":")[0] == mine)
    )
    return {
        "paused": PausedTournament.objects.filter(tournament=tournament).exists(),
        "enabled": settings.REMINDERS_ENABLED,
        "next": [
            {"kind": k, "label": _label(k), "when_ist": "now", "count": len(users)}
            for k, users in due.items()
        ]
        + _upcoming(tournament, at),
        "sent_24h": sorted(
            ({"kind": k, "label": _label(k), "count": n} for k, n in sent.items()),
            key=lambda row: row["label"],
        ),
    }


def _tournament(request: AuthenticatedHttpRequest, tournament_id: int) -> Tournament | None:
    tournament = get_object_or_404(Tournament.objects.select_related("event"), pk=tournament_id)
    return tournament if can_manage_tournament(request.user, tournament) else None


@router.get(
    "/tournaments/{tournament_id}",
    response={200: TournamentRemindersSchema, 403: message_response},
)
def get_tournament(request: AuthenticatedHttpRequest, tournament_id: int) -> Any:
    tournament = _tournament(request, tournament_id)
    if tournament is None:
        return 403, {"message": "Not allowed"}
    return 200, _state(tournament)


@router.put(
    "/tournaments/{tournament_id}",
    response={200: TournamentRemindersSchema, 403: message_response},
)
def put_tournament(request: AuthenticatedHttpRequest, tournament_id: int, body: PausedIn) -> Any:
    tournament = _tournament(request, tournament_id)
    if tournament is None:
        return 403, {"message": "Not allowed"}
    if body.paused:
        PausedTournament.objects.get_or_create(
            tournament=tournament, defaults={"paused_by": request.user}
        )
    else:
        PausedTournament.objects.filter(tournament=tournament).delete()
    return 200, _state(tournament)
