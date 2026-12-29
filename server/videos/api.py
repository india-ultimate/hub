"""Videos for the Watch page, and the directors' tools to link them."""

import datetime
from collections import Counter
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import transaction
from django.db.models import Prefetch, Q
from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Router

from server.core.models import Team, User
from server.duplicates.teams.models import team_by_slug
from server.national_teams.models import Squad
from server.schema import Response
from server.tournament.models import Event, Match, Tournament
from server.tournament.utils import can_manage_tournament
from server.types import message_response
from server.videos.models import Video, VideoLink, VideoRejection, youtube_id_from_url
from server.videos.schema import (
    AddVideoSchema,
    HiddenSchema,
    LiveVideoSchema,
    MatchVideoSchema,
    MatchVideosSchema,
    MoveVideoSchema,
    TournamentVideosSchema,
    UnmatchedVideoSchema,
    WatchFiltersSchema,
    WatchVideosSchema,
    public_videos,
    stage_label,
    video_order,
)

router = Router()

URL_MAX = 255  # Video.url
HTTP_URL = URLValidator(schemes=["http", "https"])
NOT_A_LINK = "Paste a YouTube or other video link"
DENIED: message_response = {"message": "Only staff or assigned tournament directors can do this"}


class AuthedRequest(HttpRequest):
    user: User


def is_video_url(url: str) -> bool:
    url = url.strip()
    if youtube_id_from_url(url):
        return True
    try:
        HTTP_URL(url)
    except ValidationError:
        return False
    return len(url) <= URL_MAX


def _video_for(url: str) -> Video | None:
    from server.videos.sync import save_video
    from server.videos.youtube import YouTubeError, videos

    url = url.strip()
    if youtube_id := youtube_id_from_url(url):
        if settings.YOUTUBE_API_KEY:
            try:
                found = videos([youtube_id])
            except YouTubeError:
                found = []
            if found and not found[0].private:
                return save_video(found[0])
        return Video.objects.get_or_create(youtube_id=youtube_id)[0]
    if not is_video_url(url):
        return None
    return Video.objects.get_or_create(url=url)[0]


def _link(user: User, match: Match, video: Video) -> None:
    from server.videos.sync import is_field_stream, start_in

    at = match.time.replace(tzinfo=None) if match.time else None  # IST digits
    with transaction.atomic():
        VideoRejection.objects.filter(video=video, match=match).delete()
        VideoLink.objects.update_or_create(
            video=video,
            match=match,
            defaults={
                "source": VideoLink.Source.DIRECTOR,
                "linked_by": user,
                "start_s": start_in(video, at),
            },
        )
        # Only this tournament's links and hide: another event's choices stay theirs.
        # A field stream's other games are other matches, not wrong guesses.
        if not is_field_stream(video):
            video.links.filter(
                source=VideoLink.Source.AUTO, match__tournament=match.tournament
            ).exclude(match=match).delete()
        if video.tournament_id in (None, match.tournament_id):
            video.hidden = False  # A director who adds a video wants it seen.
            video.tournament = match.tournament
        video.save()


def add_link(user: User, match: Match, url: str) -> Video | None:
    """A director shows `url` on `match`; the sync never overrides it."""
    video = _video_for(url)
    if video is not None:
        _link(user, match, video)
    return video


@router.post(
    "/match/{match_id}/videos",
    response={200: MatchVideoSchema, 400: Response, 401: Response},
)
def add_match_video(
    request: AuthedRequest, match_id: int, body: AddVideoSchema
) -> tuple[int, Video | message_response]:
    match = get_object_or_404(Match, id=match_id)
    if not can_manage_tournament(request.user, match.tournament):
        return 401, DENIED
    video = add_link(request.user, match, body.url)
    return (200, video) if video else (400, {"message": NOT_A_LINK})


@router.delete("/match/{match_id}/videos/{video_id}", response={200: Response, 401: Response})
def remove_match_video(
    request: AuthedRequest, match_id: int, video_id: int
) -> tuple[int, message_response]:
    match = get_object_or_404(Match, id=match_id)
    if not can_manage_tournament(request.user, match.tournament):
        return 401, DENIED
    video = get_object_or_404(Video, id=video_id)
    with transaction.atomic():
        VideoLink.objects.filter(video=video, match=match).delete()
        VideoRejection.objects.get_or_create(video=video, match=match)
        # Unlinked, it would show under More videos; it may be another event's video.
        if not video.links.exists() and video.tournament_id == match.tournament_id:
            video.tournament = None
            video.save()
    return 200, {"message": "Removed"}


@router.post("/videos/{video_id}/move", response={200: MatchVideoSchema, 401: Response})
def move_video(
    request: AuthedRequest, video_id: int, body: MoveVideoSchema
) -> tuple[int, Video | message_response]:
    video = get_object_or_404(Video, id=video_id)
    target = get_object_or_404(Match, id=body.match_id)
    old = [
        link
        for link in video.links.select_related("match__tournament")
        if body.from_match_id in (None, link.match_id)
    ]
    owners = [target.tournament] + [link.match.tournament for link in old]
    if not old and video.tournament:
        owners.append(video.tournament)
    if not all(can_manage_tournament(request.user, t) for t in owners):
        return 401, DENIED
    with transaction.atomic():
        for link in old:
            if link.match_id != target.id:
                link.delete()
                VideoRejection.objects.get_or_create(video=video, match_id=link.match_id)
        _link(request.user, target, video)
    return 200, video


@router.post("/videos/{video_id}/hidden", response={200: MatchVideoSchema, 401: Response})
def hide_video(
    request: AuthedRequest, video_id: int, body: HiddenSchema
) -> tuple[int, Video | message_response]:
    video = get_object_or_404(Video, id=video_id)
    from server.videos.sync import window_tournaments

    when = video.actual_start or video.published_at
    unlinked = not video.links.exists()  # A linked video belongs to its matches' tournaments.
    tournaments = Tournament.objects.filter(
        Q(video=video)
        | Q(match__video_links__video=video)
        | Q(id__in=window_tournaments(when, bool(video.actual_start)) if when and unlinked else [])
    ).distinct()
    if not any(can_manage_tournament(request.user, t) for t in tournaments):
        return 401, DENIED
    video.hidden = body.hidden
    video.save()
    return 200, video


@router.get(
    "/tournament/{tournament_id}/videos/unmatched",
    response={200: list[UnmatchedVideoSchema], 401: Response},
)
def unmatched_videos(
    request: AuthedRequest, tournament_id: int
) -> tuple[int, list[Video] | message_response]:
    from server.videos.sync import naive_ist, span

    tournament = get_object_or_404(Tournament, id=tournament_id)
    if not can_manage_tournament(request.user, tournament):
        return 401, DENIED
    first, last = tournament.event.start_date, tournament.event.end_date
    # A day's margin each side, then the exact IST-date window below.
    pad = span(False) + datetime.timedelta(days=1)
    day = datetime.timedelta(days=1)
    unlinked = Video.objects.filter(links=None)
    candidates = unlinked.filter(
        Q(actual_start__date__range=(first - day, last + pad))
        | Q(actual_start=None, published_at__date__range=(first - day, last + pad))
    )
    shown = [
        v
        for v in candidates
        if (when := v.actual_start or v.published_at)
        and first <= naive_ist(when).date() <= last + span(bool(v.actual_start))
    ]
    own = list(unlinked.filter(tournament=tournament).exclude(id__in=[v.id for v in shown]))
    # Linked videos the public page skips (hidden, gone, upcoming, short clips): the
    # director still needs to see them, to unhide or remove.
    linked = Video.objects.filter(links__match__tournament=tournament)
    fix = (
        linked.exclude(id__in=public_videos(linked).values("id"))
        .distinct()
        .prefetch_related(
            Prefetch(
                "links",
                queryset=VideoLink.objects.filter(match__tournament=tournament),
                to_attr="tournament_links",
            )
        )
    )
    return 200, sorted(
        shown + own + list(fix),
        key=lambda v: (
            v.actual_start or v.published_at or datetime.datetime.max.replace(tzinfo=datetime.UTC),
            v.id,
        ),
    )


@router.get(
    "/tournament/slug/{slug}/videos",
    auth=None,
    response={200: TournamentVideosSchema, 400: Response},
)
def tournament_videos(
    request: HttpRequest, slug: str
) -> tuple[int, TournamentVideosSchema | message_response]:
    tournament = Tournament.objects.filter(event__slug=slug).first()
    if tournament is None:
        return 400, {"message": "Tournament does not exist"}
    videos = (
        public_videos(Video.objects.filter(tournament=tournament))
        | public_videos(Video.objects.filter(links__match__tournament=tournament))
    ).distinct()
    live: list[LiveVideoSchema] = []
    by_match: dict[int, list[MatchVideoSchema]] = {}
    more: list[MatchVideoSchema] = []
    for video in videos.order_by(*video_order()).prefetch_related("links__match"):
        links = sorted(
            (link for link in video.links.all() if link.match.tournament_id == tournament.id),
            key=lambda link: link.match_id,
        )
        shown = MatchVideoSchema.from_orm(video)
        if not links and video.links.all():
            continue  # Moved to another tournament's match.
        if video.status == Video.Status.LIVE:  # Live ones go on top, not into the lists below.
            live.append(
                LiveVideoSchema(**shown.dict(), match_id=links[0].match_id if links else None)
            )
        elif links:
            for link in links:
                at = MatchVideoSchema.from_orm(link.shown_video)
                by_match.setdefault(link.match_id, []).append(at)
        elif video.tournament_id == tournament.id:
            more.append(shown)
    return 200, TournamentVideosSchema(
        live=live,
        matches=[MatchVideosSchema(match_id=m, videos=v) for m, v in sorted(by_match.items())],
        more=more,
    )


PAGE_MAX = 48
K = Video.Kind
# ?type=: talks and committee videos have their own filter, out of the match results.
TYPES: dict[str, tuple[str, set[str]]] = {
    "matches": ("Matches & streams", {K.MATCH, K.STREAM, K.CEREMONY}),  # The default.
    "talks": ("Talks & more", {K.TALK, K.FEATURE}),
    "all": ("Everything", set(K.values)),
}


def _kinds(type: str) -> set[str]:
    """The kinds a ?type= value lists; an unknown type lists nothing."""
    return TYPES[type or "matches"][1] if (type or "matches") in TYPES else set()


ID_DIGITS_MAX = 18  # Past this it can't be an id; int() refuses past 4300 digits.
NO_TIME = datetime.datetime.min.replace(tzinfo=datetime.UTC)
Card = dict[str, Any]


def _wall_clock(video: Video) -> datetime.datetime | None:
    """IST wall-clock time stored as UTC, the way match times are."""
    from server.videos.sync import naive_ist

    when = video.actual_start or video.published_at
    return naive_ist(when).replace(tzinfo=datetime.UTC) if when else None


def _match_card(m: Match, videos: list[Video]) -> Card:
    event = m.tournament.event
    names = [t.name if t else "TBD" for t in (m.team_1, m.team_2)]
    return {
        "match_id": m.id,
        "kind": videos[0].kind,
        "title": " v ".join(names),
        "stage": stage_label(m),
        "score": ([m.score_team_1, m.score_team_2] if m.status == Match.Status.COMPLETED else None),
        "at": m.time or _wall_clock(videos[0]),
        "tournament": {"slug": event.slug, "title": event.title, "division": event.type},
        "division": event.type,
        "team_india": any(v.team_india for v in videos),
        **_india_tags(next((v for v in videos if v.squad), videos[0]), event.title),
        "videos": videos,
        "team_ids": {m.team_1_id, m.team_2_id} - {None},
        "teams": [t for t in (m.team_1, m.team_2) if t],
        "start_date": event.start_date,
    }


SQUAD_DIVISION: dict[str, str] = {
    Squad.Division.MIXED: Event.Type.MIXED,
    Squad.Division.OPEN: Event.Type.OPENS,
    Squad.Division.WOMENS: Event.Type.WOMENS,
}


def _india_tags(video: Video, fallback: str | None) -> Card:
    """The international event and age group a Team India video files under.

    By the event's name, so a squad's videos and those naming the event share a choice.
    """
    if video.squad:
        event = video.squad.event.name
        return {"india_event": (event, event), "age": video.squad.age}
    name = video.event_name or fallback
    return {"india_event": name and (name, name), "age": None}


def _loose_card(video: Video) -> Card:
    """A video of no match; its tags place it under a tournament, an old event or India."""
    # An old event has no tournament; a draft's videos never get here.
    tournament = video.tournament or getattr(video.event, "tournament", None)
    event = tournament.event if tournament else None
    title = video.title or "Video"
    if video.opponent:
        title = f"{video.squad.name if video.squad else 'India'} v {video.opponent}"
    teams = list(video.teams.all())
    name = event.title if event else video.event and video.event.title
    return {
        "match_id": None,
        "kind": video.kind,
        "title": title,
        "stage": "",
        "score": None,
        "at": _wall_clock(video),
        "tournament": event and {"slug": event.slug, "title": event.title, "division": event.type},
        "division": event.type if event else video.squad and SQUAD_DIVISION[video.squad.division],
        "team_india": video.team_india,
        **_india_tags(video, name),
        "event": (
            None
            if event
            else (video.event and video.event.title)
            or (video.squad and video.squad.event.name)
            or video.event_name
            or None
        ),
        "videos": [video],
        "team_ids": {t.id for t in teams},
        "teams": teams,
        "start_date": event and event.start_date,
    }


def _watch_cards() -> tuple[list[Card], list[Card]]:
    """Live cards and the rest, newest first: one card per match, then videos of no match.

    shortcut: builds every card in memory (~500 videos in 2026), fine below a few
    thousand; page in SQL once it gets slow.
    """
    public = public_videos(Video.objects.all())
    links = (
        VideoLink.objects.filter(video__in=public)
        .exclude(match__tournament__status=Tournament.Status.DRAFT)
        .select_related(
            "video",
            "match__team_1",
            "match__team_2",
            "match__tournament__event",
            "match__pool",
            "match__bracket",
            "match__position_pool",
            "match__swiss_round",
            "video__squad__event",
        )
        .order_by(*video_order("video__"))
    )
    live: list[Card] = []
    by_match: dict[int, tuple[Match, list[Video]]] = {}
    for link in links:
        if link.video.status == Video.Status.LIVE:
            live.append(_match_card(link.match, [link.video]))
        else:
            by_match.setdefault(link.match_id, (link.match, []))[1].append(link.shown_video)
    cards = [_match_card(m, videos) for m, videos in by_match.values()]
    loose = (
        public.filter(links=None)
        .exclude(tournament__status=Tournament.Status.DRAFT)
        .exclude(event__tournament__status=Tournament.Status.DRAFT)
        .select_related("tournament__event", "event__tournament", "squad__event")
        .prefetch_related("teams")
        .order_by(*video_order())
    )
    for video in loose:
        (live if video.status == Video.Status.LIVE else cards).append(_loose_card(video))
    for group in (live, cards):
        for c in group:
            c["date"] = c["at"] and c["at"].date()
        group.sort(key=lambda c: (c["at"] or NO_TIME, c["videos"][0].id), reverse=True)
    return live, cards


def _team_id(value: str) -> int | None:
    """A slug first (a team named "2024" has the slug 2024), then an id."""
    try:
        return team_by_slug(value).id
    except Team.DoesNotExist:
        pass
    # isdigit() also passes "\u00b2", which int() refuses.
    digits = value.isascii() and value.isdigit() and len(value) <= ID_DIGITS_MAX
    return int(value) if digits else None


@router.get("/videos", auth=None, response=WatchVideosSchema)
def watch_videos(
    request: HttpRequest,
    team: str = "",
    tournament: str = "",
    year: str = "",
    division: str = "",
    type: str = "",
    india: str = "",
    event: str = "",
    age: str = "",
    offset: int = 0,
    limit: int = 24,
) -> WatchVideosSchema | dict[str, Any]:
    """Every public match video; each filter narrows, and a video lacking its tag drops out.

    Two views: club and state videos, or Team India ones with ?india=1. Team and
    tournament narrow only the first, event and age only the second.
    """
    team_id = _team_id(team) if team else None
    kinds = _kinds(type)
    indian = india == "1"

    def keep(card: Card) -> bool:
        hub = card["tournament"] or {}
        return (
            card["kind"] in kinds
            and card["team_india"] == indian
            and (indian or not team or team_id in card["team_ids"])
            and (indian or not tournament or hub.get("slug") == tournament)
            and (not indian or not event or (card["india_event"] or ("",))[0] == event)
            and (not indian or not age or card["age"] == age)
            and (not division or card["division"] == division)
            and (not year or (card["date"] is not None and str(card["date"].year) == year))
        )

    live, cards = _watch_cards()
    cards = [c for c in cards if keep(c)]
    offset = max(offset, 0)
    return {
        "live": [c for c in live if keep(c)],
        "items": cards[offset : offset + min(max(limit, 1), PAGE_MAX)],
        "total": len(cards),
    }


@router.get("/videos/filters", auth=None, response=WatchFiltersSchema)
def watch_filters(request: HttpRequest, type: str = "", india: str = "") -> dict[str, Any]:
    """The Watch page's filter choices: only values some public video of the type has."""
    live, cards = _watch_cards()
    # None hides the views; a Team India video of any type shows them, so picking
    # a type never takes them away. A live stream alone still counts 0, like total.
    views = any(c["team_india"] for c in cards + live)
    types = Counter(value for c in cards for value, (_, ks) in TYPES.items() if c["kind"] in ks)
    kinds = _kinds(type)
    live = [c for c in live if c["kind"] in kinds]
    cards = [c for c in cards if c["kind"] in kinds]
    team_india = sum(c["team_india"] for c in cards) if views else None
    live = [c for c in live if c["team_india"] == (india == "1")]
    cards = [c for c in cards if c["team_india"] == (india == "1")]
    tournaments: dict[str, Card] = {}
    events: dict[str, tuple[str, int]] = {}  # Newest first, as the cards come.
    ages: Counter[str] = Counter()
    divisions: Counter[str] = Counter()
    teams: dict[int, tuple[Team, int]] = {}
    # Counted the way total counts: live streams apart, but still offered.
    for n, card in [(1, c) for c in cards] + [(0, c) for c in live]:
        if event := card["tournament"]:
            tournaments[event["slug"]] = {
                **event,
                "year": card["start_date"].year,
                "start": card["start_date"],
            }
        if card["division"]:
            divisions[card["division"]] += n
        if card["team_india"] and card["india_event"]:
            value, label = card["india_event"]
            events[value] = (label, events.get(value, (label, 0))[1] + n)
        if card["team_india"] and card["age"]:
            ages[card["age"]] += n
        for t in card["teams"]:
            teams[t.id] = (t, teams.get(t.id, (t, 0))[1] + n)
    return {
        "tournaments": sorted(tournaments.values(), key=lambda t: t["start"], reverse=True),
        "years": sorted({c["date"].year for c in cards + live if c["date"]}, reverse=True),
        "types": [
            {"value": value, "label": label, "count": types[value]}
            for value, (label, _) in TYPES.items()
        ],
        "divisions": [
            {"value": d.value, "label": str(d.label), "count": divisions[d.value]}
            for d in Event.Type
            if d.value in divisions
        ],
        "teams": sorted(
            (
                {"slug": t.slug, "name": t.name, "city": t.city, "count": n}
                for t, n in teams.values()
            ),
            key=lambda t: (t["name"].lower(), t["slug"]),
        ),
        "events": [{"value": v, "label": label, "count": n} for v, (label, n) in events.items()],
        "ages": [
            {"value": a.value, "label": str(a.label), "count": ages[a.value]}
            for a in Squad.Age
            if a.value in ages
        ],
        "india": team_india,
    }
