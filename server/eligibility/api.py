"""Who can play: every team for directors and staff, one team for its people."""

from dataclasses import asdict
from typing import Any

from django.http import HttpRequest
from ninja import Router

from server.core.models import Guardianship, Player, Team, User
from server.duplicates.teams.models import team_by_slug
from server.eligibility.check import EventCheck, PlayerCheck, TeamCheck, check_event
from server.registration.models import RosterEntry
from server.tournament.models import Registration, Tournament
from server.tournament.utils import can_manage_tournament
from server.types import message_response

router = Router()


class AuthenticatedHttpRequest(HttpRequest):
    user: User


def _tournament(slug: str) -> Tournament | None:
    return (
        Tournament.objects.select_related("event")
        .filter(event__slug=slug, use_uc_registrations=False)
        .first()
    )


def _event(check: EventCheck) -> dict[str, Any]:
    event = check.event
    return {
        "event": {
            "slug": event.slug,
            "title": event.title,
            "college": "college_id" in check.requirements,
            "needs_subscription": "membership" in check.requirements,
        },
        "requirements": check.requirements,
    }


def _mine(user: User) -> set[int]:
    """The viewer's own player and their wards: the people they may act for."""
    return set(Player.objects.filter(user=user).values_list("id", flat=True)) | set(
        Guardianship.objects.filter(user=user).values_list("player_id", flat=True)
    )


def _person(p: PlayerCheck, mine: set[int]) -> dict[str, Any]:
    # Anyone may pay for a membership; the rest only the person or their guardian can do.
    missing = [
        {**asdict(i), "action": i.action if p.player_id in mine or i.key == "membership" else None}
        for i in p.missing
    ]
    return {**asdict(p), "missing": missing, "ready": p.ready}


def _team(team: TeamCheck, mine: set[int]) -> dict[str, Any]:
    return {
        "id": team.id,
        "slug": team.slug,
        "name": team.name,
        "ready": team.ready,
        "total": team.total,
        "unpaid": team.unpaid,
        "missing_counts": team.missing_counts,
        "players": [_person(p, mine) for p in team.players],
    }


@router.get(
    "/{event_slug}", response={200: dict[str, Any], 403: message_response, 404: message_response}
)
def every_team(
    request: AuthenticatedHttpRequest, event_slug: str
) -> tuple[int, dict[str, Any] | message_response]:
    tournament = _tournament(event_slug)
    if tournament is None:
        return 404, {"message": "No such tournament"}
    if not can_manage_tournament(request.user, tournament):
        return 403, {"message": "Only this tournament's directors and staff can see this."}
    check = check_event(tournament.event)
    # The page has no fix buttons, so whom the viewer may act for doesn't matter.
    return 200, {**_event(check), "teams": [_team(t, set()) for t in check.teams]}


@router.get(
    "/{event_slug}/team/{team_slug}",
    response={200: dict[str, Any], 403: message_response, 404: message_response},
)
def one_team(
    request: AuthenticatedHttpRequest, event_slug: str, team_slug: str
) -> tuple[int, dict[str, Any] | message_response]:
    tournament = _tournament(event_slug)
    team: Team | None
    try:
        team = team_by_slug(team_slug)
    except Team.DoesNotExist:
        team = None
    if tournament is None or team is None:
        return 404, {"message": "No such team at this tournament"}
    user = request.user
    mine = _mine(user)
    manages = can_manage_tournament(user, tournament) or team.admins.filter(pk=user.pk).exists()
    # Turn others away cheaply: every signed-in visitor to a roster asks.
    if not manages and not (
        Registration.objects.filter(event=tournament.event, team=team, player_id__in=mine).exists()
        or RosterEntry.objects.filter(
            event=tournament.event, team=team, player_id__in=mine
        ).exists()
    ):
        return 403, {"message": "Only this team's admins, directors and staff can see this."}
    check = check_event(tournament.event, [team.id])
    if not check.teams:
        return 404, {"message": "No such team at this tournament"}
    result = check.teams[0]
    scope = "team"
    if not manages:
        result.players = [p for p in result.players if p.player_id in mine]
        scope = "self"
    return 200, {**_event(check), "scope": scope, "team": _team(result, mine)}
