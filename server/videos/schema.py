"""What the public pages get to know about videos."""

import datetime
from typing import Literal

from django.db.models import OrderBy, Q, QuerySet
from django.db.models.functions import Coalesce
from ninja import Schema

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


class MatchVideoSchema(Schema):
    id: int
    watch_url: str
    title: str
    status: Literal["upcoming", "live", "completed", "video"]
    thumbnail_url: str | None = None
    actual_start: datetime.datetime | None = None

    @staticmethod
    def resolve_thumbnail_url(video: Video) -> str | None:
        return (
            f"https://i.ytimg.com/vi/{video.youtube_id}/mqdefault.jpg" if video.youtube_id else None
        )


class LiveVideoSchema(MatchVideoSchema):
    match_id: int | None = None


class MatchVideosSchema(Schema):
    match_id: int
    videos: list[MatchVideoSchema]


class TournamentVideosSchema(Schema):
    live: list[LiveVideoSchema]
    matches: list[MatchVideosSchema]
    more: list[MatchVideoSchema]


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


class HiddenSchema(Schema):
    hidden: bool
