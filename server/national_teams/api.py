from typing import Any, Literal

from django.db import transaction
from django.db.models import CharField, Count, Value
from django.db.models.functions import Concat
from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from django.utils.text import slugify
from ninja import Router
from ninja.params.functions import Query

from server.core.models import Player, User
from server.schema import Response
from server.utils import full_name

from .access import can_manage_national_teams
from .matching import NameIndex, apply_match, normalise
from .models import (
    NEEDS_WORK,
    PLAYING_ROLES,
    InternationalEvent,
    Squad,
    SquadMember,
    order_squads,
)
from .schema import (
    EventInSchema,
    ImportInSchema,
    ImportReportSchema,
    ManageEventSchema,
    ManageMemberSchema,
    ManageSquadSchema,
    MemberCreateSchema,
    MemberInSchema,
    PasteInSchema,
    PasteResultSchema,
    PlayerPickSchema,
    SquadDetailSchema,
    SquadInSchema,
    SquadSchema,
)
from .wfdf import import_event, install_base

router = Router()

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


Message = dict[str, str]
JERSEY_MAX = 99
NAME_MAX = 150
NAME_JERSEY_ROLE = 3
JERSEY_PART = 1
ROLE_PART = 2
PASTE_MAX_LINES = 100
SEARCH_MIN = 3
SEARCH_MAX = 10


class AuthenticatedHttpRequest(HttpRequest):
    user: User


def _denied(request: AuthenticatedHttpRequest) -> tuple[int, Message] | None:
    if can_manage_national_teams(request.user):
        return None
    return 403, {"message": "Only staff and the national teams committee can do this"}


def _pick(player: Player) -> dict[str, Any]:
    return {
        "id": player.pk,
        "slug": player.slug,
        "full_name": full_name(player.user),
        "city": player.city,
        "state": player.get_state_ut_display() or "",
        "birth_year": player.date_of_birth.year,
    }


def _manage_members(members: Any) -> Any:
    return members.select_related("player__user").prefetch_related("candidates__user")


def _fresh(member: SquadMember) -> SquadMember:
    return _manage_members(SquadMember.objects.filter(pk=member.pk)).get()


def _in_squad(squad: Squad, player: Player, ignore: SquadMember | None = None) -> bool:
    others = SquadMember.objects.filter(squad=squad, player=player)
    return others.exclude(pk=ignore.pk).exists() if ignore else others.exists()


def _manage_member(member: SquadMember) -> dict[str, Any]:
    return {
        "id": member.pk,
        "name": member.name,
        "role": member.role,
        "jersey": member.jersey,
        "status": member.status,
        "set_by_editor": member.set_by_editor,
        "player": _pick(member.player) if member.player else None,
        "candidates": [_pick(p) for p in member.candidates.all()],
    }


def _manage_squad(squad: Squad) -> dict[str, Any]:
    members = _manage_members(squad.members.all())
    return {**_squad(squad), "members": [_manage_member(m) for m in members]}


def _manage_events(only: InternationalEvent | None = None) -> list[dict[str, Any]]:
    found = InternationalEvent.objects.prefetch_related("squads")
    events = list(found.filter(pk=only.pk) if only else found)
    needs_work = {
        row["squad_id"]: row["n"]
        for row in SquadMember.objects.filter(NEEDS_WORK).values("squad_id").annotate(n=Count("id"))
    }
    counts = {
        row["id"]: row["n"] for row in Squad.objects.annotate(n=Count("members")).values("id", "n")
    }
    return [
        {
            "slug": e.slug,
            "name": e.name,
            "start_date": e.start_date,
            "end_date": e.end_date,
            "location": e.location,
            "surface": e.surface,
            "wfdf_url": e.wfdf_url,
            "squads": [
                {
                    "slug": s.slug,
                    "name": s.name,
                    "placing": s.placing,
                    "member_count": counts.get(s.pk, 0),
                    "needs_work": needs_work.get(s.pk, 0),
                }
                for s in order_squads(e.squads.all())
            ],
        }
        for e in events
    ]


def _event_by_slug(slug: str) -> InternationalEvent:
    return get_object_or_404(InternationalEvent, slug=slug)


def _squad_by_slug(slug: str) -> Squad:
    return get_object_or_404(_squads(), slug=slug)


def _event_with_squads(event: InternationalEvent) -> dict[str, Any]:
    return _manage_events(event)[0]


def _new_event_slug(name: str) -> str:
    base = slugify(name) or "event"
    slug, number = base, 1
    while InternationalEvent.objects.filter(slug=slug).exists():
        slug = f"{base}-{number}"
        number += 1
    return slug


def _clean_wfdf_url(url: str | None) -> str | None:
    if not url or not url.strip():
        return None
    return install_base(url)


def _wfdf_url_taken(url: str | None, event: InternationalEvent | None = None) -> bool:
    url = url or None
    if not url:
        return False
    taken = InternationalEvent.objects.filter(wfdf_url=url)
    return taken.exclude(pk=event.pk).exists() if event else taken.exists()


def _squad_exists(event: InternationalEvent, data: SquadInSchema, squad: Squad | None) -> bool:
    twins = Squad.objects.filter(event=event, division=data.division, age=data.age)
    return twins.exclude(pk=squad.pk).exists() if squad else twins.exists()


IN_SQUAD = {"message": "That player is already in this squad"}
DUPLICATE_SQUAD = {"message": "This event already has that squad"}
DUPLICATE_URL = {"message": "Another event already uses that WFDF link"}
BLANK_NAME = {"message": "Name can't be blank"}
BAD_URL = {"message": "Not a results.wfdf.sport event link"}


@router.get("/manage/events", response={200: list[ManageEventSchema], 403: Response})
def manage_events(request: AuthenticatedHttpRequest) -> Any:
    return _denied(request) or (200, _manage_events())


@router.post("/manage/events", response={201: ManageEventSchema, 400: Response, 403: Response})
def create_event(request: AuthenticatedHttpRequest, data: EventInSchema) -> Any:
    if denied := _denied(request):
        return denied
    data.name = " ".join(data.name.split())
    if not data.name:
        return 400, BLANK_NAME
    url = _clean_wfdf_url(data.wfdf_url)
    if data.wfdf_url and data.wfdf_url.strip() and url is None:
        return 400, BAD_URL
    if _wfdf_url_taken(url):
        return 400, DUPLICATE_URL
    event = InternationalEvent.objects.create(
        slug=_new_event_slug(data.name),
        **{**data.dict(), "wfdf_url": url},
    )
    return 201, _event_with_squads(event)


@router.put(
    "/manage/events/{slug}", response={200: ManageEventSchema, 400: Response, 403: Response}
)
def update_event(request: AuthenticatedHttpRequest, slug: str, data: EventInSchema) -> Any:
    if denied := _denied(request):
        return denied
    event = _event_by_slug(slug)
    data.name = " ".join(data.name.split())
    if not data.name:
        return 400, BLANK_NAME
    url = _clean_wfdf_url(data.wfdf_url)
    if data.wfdf_url and data.wfdf_url.strip() and url is None:
        return 400, BAD_URL
    if _wfdf_url_taken(url, event):
        return 400, DUPLICATE_URL
    for key, value in {**data.dict(), "wfdf_url": url}.items():
        setattr(event, key, value)
    event.save()
    return 200, _event_with_squads(event)


@router.delete("/manage/events/{slug}", response={204: None, 403: Response})
def delete_event(request: AuthenticatedHttpRequest, slug: str) -> Any:
    if denied := _denied(request):
        return denied
    _event_by_slug(slug).delete()
    return 204, None


@router.post(
    "/manage/events/{slug}/squads",
    response={201: ManageSquadSchema, 400: Response, 403: Response},
)
def create_squad(request: AuthenticatedHttpRequest, slug: str, data: SquadInSchema) -> Any:
    if denied := _denied(request):
        return denied
    event = _event_by_slug(slug)
    if _squad_exists(event, data, None):
        return 400, DUPLICATE_SQUAD
    squad = Squad.objects.create(event=event, **data.dict())
    return 201, _manage_squad(_squad_by_slug(squad.slug))


@router.put(
    "/manage/squads/{slug}", response={200: ManageSquadSchema, 400: Response, 403: Response}
)
def update_squad(request: AuthenticatedHttpRequest, slug: str, data: SquadInSchema) -> Any:
    if denied := _denied(request):
        return denied
    squad = _squad_by_slug(slug)
    if _squad_exists(squad.event, data, squad):
        return 400, DUPLICATE_SQUAD
    squad.division, squad.age, squad.placing = data.division, data.age, data.placing
    squad.save()
    return 200, _manage_squad(_squad_by_slug(slug))


@router.delete("/manage/squads/{slug}", response={204: None, 403: Response})
def delete_squad(request: AuthenticatedHttpRequest, slug: str) -> Any:
    if denied := _denied(request):
        return denied
    _squad_by_slug(slug).delete()
    return 204, None


@router.get("/manage/squads/{slug}", response={200: ManageSquadSchema, 403: Response})
def manage_squad(request: AuthenticatedHttpRequest, slug: str) -> Any:
    return _denied(request) or (200, _manage_squad(_squad_by_slug(slug)))


@router.put(
    "/manage/members/{member_id}",
    response={200: ManageMemberSchema, 400: Response, 403: Response},
)
def update_member(request: AuthenticatedHttpRequest, member_id: int, data: MemberInSchema) -> Any:
    if denied := _denied(request):
        return denied
    member = get_object_or_404(SquadMember, pk=member_id)
    given = data.dict(exclude_unset=True)
    if given.get("name") is not None:
        given["name"] = " ".join(given["name"].split())
        if not given["name"]:
            return 400, {"message": "Name can't be blank"}
    renamed = "name" in given and given["name"] != member.name
    with transaction.atomic():
        if given.get("player_id") is not None:
            member.player = get_object_or_404(Player, pk=data.player_id)
            if _in_squad(member.squad, member.player, member):
                return 400, IN_SQUAD
            member.status = SquadMember.Status.LINKED
        elif data.status == "auto":
            member.player = None
            member.set_by_editor = False
        elif data.status:
            member.player = None
            member.status = SquadMember.Status(data.status)
        if given.get("player_id") is not None or data.status in ("none", "name_only"):
            member.set_by_editor = True
            member.candidates.clear()
        for key in ("role", "jersey", "name"):
            if key in given and (key == "jersey" or given[key] is not None):
                setattr(member, key, given[key])
        member.save()
        if (renamed or data.status == "auto") and not member.set_by_editor:
            apply_match(member)
    return 200, _manage_member(_fresh(member))


@router.delete("/manage/members/{member_id}", response={204: None, 403: Response})
def delete_member(request: AuthenticatedHttpRequest, member_id: int) -> Any:
    if denied := _denied(request):
        return denied
    squad_id = get_object_or_404(SquadMember, pk=member_id).squad_id
    with transaction.atomic():
        squad = Squad.objects.select_for_update().filter(pk=squad_id).first()
        member = SquadMember.objects.filter(pk=member_id).first()
        if squad is None or member is None:
            return 204, None
        removed = squad.removed_wfdf_ids or []
        if member.wfdf_player_id is not None and member.wfdf_player_id not in removed:
            squad.removed_wfdf_ids = [*removed, member.wfdf_player_id]
            squad.save(update_fields=["removed_wfdf_ids"])
        member.delete()
    return 204, None


@router.post(
    "/manage/squads/{slug}/members",
    response={201: ManageMemberSchema, 400: Response, 403: Response},
)
def add_member(request: AuthenticatedHttpRequest, slug: str, data: MemberCreateSchema) -> Any:
    if denied := _denied(request):
        return denied
    squad = _squad_by_slug(slug)
    player = get_object_or_404(Player, pk=data.player_id) if data.player_id else None
    name = " ".join(data.name.split())
    if not name:
        return 400, {"message": "Name can't be blank"}
    if player and _in_squad(squad, player):
        return 400, IN_SQUAD
    with transaction.atomic():
        member = SquadMember.objects.create(
            squad=squad,
            name=name,
            role=data.role,
            jersey=data.jersey,
            player=player,
            status=SquadMember.Status.LINKED if player else SquadMember.Status.NONE,
            set_by_editor=player is not None,
        )
        apply_match(member)
    return 201, _manage_member(_fresh(member))


def _parse_line(line: str) -> tuple[dict[str, Any] | None, str | None]:
    roles = {r.value.casefold(): r.value for r in SquadMember.Role}
    role = SquadMember.Role.PLAYER.value
    prefix, colon, rest = line.partition(":")
    if colon:
        if prefix.strip().casefold() not in roles:
            return None, f"Unknown role: {prefix.strip()}"
        role, line = roles[prefix.strip().casefold()], rest
    parts = [part.strip() for part in line.split(",")]
    if len(parts) > NAME_JERSEY_ROLE:
        return None, "Too many commas"
    name = " ".join(parts[0].split())
    if not name:
        return None, "Name is missing"
    if len(name) > NAME_MAX:
        return None, "Name is too long"
    jersey = None
    if len(parts) > JERSEY_PART and parts[1]:
        if not parts[1].isdecimal():
            return None, "Jersey must be a number"
        jersey = int(parts[1])
        if not 1 <= jersey <= JERSEY_MAX:
            return None, f"Jersey must be between 1 and {JERSEY_MAX}"
    if len(parts) > ROLE_PART and parts[2]:
        if parts[2].casefold() not in roles:
            return None, f"Unknown role: {parts[2]}"
        role = roles[parts[2].casefold()]
    return {"name": name, "jersey": jersey, "role": role}, None


@router.post(
    "/manage/squads/{slug}/paste", response={200: PasteResultSchema, 400: Response, 403: Response}
)
def paste_members(request: AuthenticatedHttpRequest, slug: str, data: PasteInSchema) -> Any:
    if denied := _denied(request):
        return denied
    lines = [line.strip() for line in data.text.splitlines() if line.strip()]
    if len(lines) > PASTE_MAX_LINES:
        return 400, {"message": f"Paste at most {PASTE_MAX_LINES} lines at a time"}
    squad = _squad_by_slug(slug)
    index = NameIndex()
    seen = {normalise(name) for name in squad.members.values_list("name", flat=True)}
    added: list[SquadMember] = []
    already: list[str] = []
    invalid: list[dict[str, str]] = []
    with transaction.atomic():
        for line in lines:
            parsed, reason = _parse_line(line)
            if parsed is None:
                invalid.append({"line": line, "reason": reason or ""})
                continue
            if normalise(parsed["name"]) in seen:
                already.append(line.split(",")[0].split(":")[-1].strip())
                continue
            seen.add(normalise(parsed["name"]))
            member = SquadMember.objects.create(squad=squad, **parsed)
            apply_match(member, index)
            added.append(member)
    return 200, {
        "added": [
            _manage_member(m)
            for m in _manage_members(
                SquadMember.objects.filter(pk__in=[a.pk for a in added])
            ).order_by("pk")
        ],
        "already_in_squad": already,
        "invalid": invalid,
    }


@router.post("/manage/import", response={200: ImportReportSchema, 400: Response, 403: Response})
def import_from_wfdf(request: AuthenticatedHttpRequest, data: ImportInSchema) -> Any:
    if denied := _denied(request):
        return denied
    report = import_event(data.url)
    if report.error and report.event is None:
        return 400, {"message": report.error}
    return 200, {
        "event_slug": report.event.slug if report.event else None,
        "created": report.created,
        "updated": report.updated,
        "counts": report.counts,
        "skipped": report.skipped,
        "missing": report.missing,
        "error": report.error,
    }


@router.get("/manage/players", response={200: list[PlayerPickSchema], 403: Response})
def search_players(request: AuthenticatedHttpRequest, text: str = "") -> Any:
    if denied := _denied(request):
        return denied
    text = " ".join(text.split())
    if len(text) < SEARCH_MIN:
        return 200, []
    players = (
        Player.objects.select_related("user")
        .annotate(
            full=Concat("user__first_name", Value(" "), "user__last_name", output_field=CharField())
        )
        .filter(full__icontains=text)
        .order_by("full", "pk")[:SEARCH_MAX]
    )
    return 200, [_pick(p) for p in players]
