"""Videos for the Watch page, and (later) the director's tools to link them."""

from django.http import HttpRequest
from ninja import Router

from server.schema import Response
from server.tournament.models import Tournament
from server.types import message_response
from server.videos.models import Video
from server.videos.schema import (
    LiveVideoSchema,
    MatchVideoSchema,
    MatchVideosSchema,
    TournamentVideosSchema,
    public_videos,
    video_order,
)

router = Router()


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
        if video.status == Video.Status.LIVE:  # Live ones go on top, not into the lists below.
            live.append(
                LiveVideoSchema(**shown.dict(), match_id=match_ids[0] if match_ids else None)
            )
        elif match_ids:
            for match_id in match_ids:
                by_match.setdefault(match_id, []).append(shown)
        elif video.tournament_id == tournament.id and not video.links.all():
            more.append(shown)
    return 200, TournamentVideosSchema(
        live=live,
        matches=[MatchVideosSchema(match_id=m, videos=v) for m, v in sorted(by_match.items())],
        more=more,
    )
