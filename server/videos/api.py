"""Videos for the Watch page, and the directors' tools to link them."""

import datetime

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import transaction
from django.db.models import Prefetch, Q
from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Router

from server.core.models import User
from server.schema import Response
from server.tournament.models import Match, Tournament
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
    public_videos,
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
    with transaction.atomic():
        VideoRejection.objects.filter(video=video, match=match).delete()
        VideoLink.objects.update_or_create(
            video=video,
            match=match,
            defaults={"source": VideoLink.Source.DIRECTOR, "linked_by": user},
        )
        # Only this tournament's links and hide: another event's choices stay theirs.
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
    old = list(video.links.select_related("match__tournament"))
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
        match_ids = sorted(
            link.match_id for link in video.links.all() if link.match.tournament_id == tournament.id
        )
        shown = MatchVideoSchema.from_orm(video)
        if not match_ids and video.links.all():
            continue  # Moved to another tournament's match.
        if video.status == Video.Status.LIVE:  # Live ones go on top, not into the lists below.
            live.append(
                LiveVideoSchema(**shown.dict(), match_id=match_ids[0] if match_ids else None)
            )
        elif match_ids:
            for match_id in match_ids:
                by_match.setdefault(match_id, []).append(shown)
        elif video.tournament_id == tournament.id:
            more.append(shown)
    return 200, TournamentVideosSchema(
        live=live,
        matches=[MatchVideosSchema(match_id=m, videos=v) for m, v in sorted(by_match.items())],
        more=more,
    )
