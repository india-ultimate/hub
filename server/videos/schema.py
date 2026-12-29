"""What the public pages get to know about videos."""

import datetime
from typing import Literal

from django.db.models import OrderBy, Q, QuerySet
from django.db.models.functions import Coalesce
from ninja import Schema

from server.tournament.models import Match
from server.videos.models import Video

# Under this a finished stream is a stub (a stream that never really started), not a match.
MIN_COMPLETED_S = 300


def public_videos(videos: QuerySet[Video], prefix: str = "") -> QuerySet[Video]:
    """Videos a visitor may watch; `prefix` reaches them through a relation ("video__")."""
    p = prefix
    stub = Q(**{f"{p}status": Video.Status.COMPLETED, f"{p}duration_s__lt": MIN_COMPLETED_S})
    return videos.filter(**{f"{p}available": True, f"{p}hidden": False}).exclude(
        Q(**{f"{p}status": Video.Status.UPCOMING}) | stub
    )


def video_order(prefix: str = "") -> list[OrderBy | str]:
    when = Coalesce(f"{prefix}actual_start", f"{prefix}published_at")
    return [when.asc(nulls_last=True), f"{prefix}id"]


def stage_label(m: Match) -> str:
    """Named the way the Watch page names it (stageLabel in groupVideos.mjs)."""
    if m.pool:
        return f"Pool {m.pool.name}"
    if m.cross_pool_id:
        return "Cross Pool"
    if m.bracket:
        return "Bracket " + m.bracket.name.replace("-", "\u2013")
    if m.position_pool:
        return f"Position Pool {m.position_pool.name}"
    if m.swiss_round:
        return f"Swiss {m.swiss_round.name}"
    return m.name or ""


class MatchVideoSchema(Schema):
    id: int
    watch_url: str
    title: str
    status: Literal["upcoming", "live", "completed", "video"]
    # A model property, not a resolver: the Watch page endpoint builds these schemas and
    # ninja validates them again, when a resolver would read a schema and give None.
    thumbnail_url: str | None = None
    actual_start: datetime.datetime | None = None


class LiveVideoSchema(MatchVideoSchema):
    match_id: int | None = None


class MatchVideosSchema(Schema):
    match_id: int
    videos: list[MatchVideoSchema]


class TournamentVideosSchema(Schema):
    live: list[LiveVideoSchema]
    matches: list[MatchVideosSchema]
    more: list[MatchVideoSchema]


class WatchTournamentSchema(Schema):
    slug: str
    title: str
    division: str


class WatchItemSchema(Schema):
    """A card on the site-wide Watch page: a match and its videos, or one loose video."""

    match_id: int | None
    title: str
    stage: str
    score: list[int] | None
    date: datetime.date | None  # In India.
    tournament: WatchTournamentSchema | None
    # An old event, an event not on the Hub, or a national team's: no tournament page.
    event: str | None = None
    videos: list[MatchVideoSchema]


class WatchVideosSchema(Schema):
    live: list[WatchItemSchema]
    items: list[WatchItemSchema]
    total: int


class WatchTournamentOptionSchema(WatchTournamentSchema):
    year: int


class WatchOptionSchema(Schema):
    value: str
    label: str
    count: int


class WatchTeamOptionSchema(Schema):
    slug: str
    name: str
    city: str | None
    count: int


class WatchFiltersSchema(Schema):
    tournaments: list[WatchTournamentOptionSchema]
    years: list[int]
    types: list[WatchOptionSchema]
    divisions: list[WatchOptionSchema]
    teams: list[WatchTeamOptionSchema]
    events: list[WatchOptionSchema]  # Team India's international events, newest first.
    ages: list[WatchOptionSchema]  # Team India's age groups.
    india: int | None  # Team India videos of the type; None when there are none of any type.


class UnmatchedVideoSchema(MatchVideoSchema):
    hidden: bool
    available: bool
    match_ids: list[int]

    @staticmethod
    def resolve_match_ids(video: Video) -> list[int]:
        # Set by the unmatched endpoint for videos linked to the tournament's matches.
        return sorted(link.match_id for link in getattr(video, "tournament_links", []))


class AddVideoSchema(Schema):
    url: str


class MoveVideoSchema(Schema):
    match_id: int
    from_match_id: int | None = None  # Unset: the video leaves every match it shows.


class HiddenSchema(Schema):
    hidden: bool
