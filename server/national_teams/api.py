from typing import Any, Literal

from django.db.models import Count
from django.http import HttpRequest
from ninja import Router
from ninja.params.functions import Query

from server.schema import Response
from server.utils import full_name

from .models import Squad, SquadMember, order_squads
from .schema import SquadDetailSchema, SquadSchema

router = Router()

PLAYING_ROLES = {
    SquadMember.Role.PLAYER,
    SquadMember.Role.CAPTAIN,
    SquadMember.Role.SPIRIT_CAPTAIN,
}

Division = Literal["Mixed", "Open", "Women's"]
Age = Literal["Open", "U17", "U20", "U24", "Masters", "Grand Masters", "Great Grand Masters"]
Surface = Literal["Grass", "Beach", "Indoor"]


def _squad(squad: Squad) -> dict[str, Any]:
    return {
        "slug": squad.slug,
        "name": squad.name,
        "division": squad.division,
        "age": squad.age,
        "surface": squad.event.surface,
        "placing": squad.placing,
        "member_count": squad.member_count,
        "event": squad.event,
    }


def _member(member: SquadMember) -> dict[str, Any]:
    player = None
    if member.is_linked and member.player is not None:
        player = {"slug": member.player.slug, "full_name": full_name(member.player.user)}
    return {
        "name": member.name,
        "role": member.role,
        "jersey": member.jersey,
        "games": member.games,
        "goals": member.goals,
        "assists": member.assists,
        "player": player,
    }


def _member_order(member: SquadMember) -> tuple[bool, bool, int, str]:
    return (
        member.role not in PLAYING_ROLES,
        member.jersey is None,
        member.jersey or 0,
        member.name,
    )


def _squads() -> Any:
    return Squad.objects.select_related("event").annotate(member_count=Count("members"))


@router.get("", auth=None, response=list[SquadSchema])
def list_squads(
    request: HttpRequest,
    division: Division | None = None,
    age: Age | None = None,
    surface: Surface | None = None,
    year: int | None = Query(None, ge=1900, le=2200),
    latest: bool = False,
) -> list[dict[str, Any]]:
    squads = _squads()
    if division:
        squads = squads.filter(division=division)
    if age:
        squads = squads.filter(age=age)
    if surface:
        squads = squads.filter(event__surface=surface)
    if year:
        squads = squads.filter(event__start_date__year=year)
    ordered = order_squads(squads)
    if latest:
        seen: set[tuple[str, str, str]] = set()
        kept = []
        for squad in ordered:
            kind = (squad.division, squad.age, squad.event.surface)
            if kind not in seen:
                seen.add(kind)
                kept.append(squad)
        ordered = kept
    return [_squad(s) for s in ordered]


@router.get("/{slug}", auth=None, response={200: SquadDetailSchema, 404: Response})
def get_squad(request: HttpRequest, slug: str) -> Any:
    squad = _squads().filter(slug=slug).first()
    if squad is None:
        return 404, {"message": "Squad not found"}
    members = sorted(
        squad.members.select_related("player__user"),
        key=_member_order,
    )
    return 200, {**_squad(squad), "members": [_member(m) for m in members]}
