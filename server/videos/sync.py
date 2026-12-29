"""Keep channel videos stored and linked to the matches they show."""

import datetime
from dataclasses import asdict
from typing import cast

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from server.tournament.models import Match, Tournament
from server.videos.matching import Slot, field_games, field_number, pick
from server.videos.models import Video, VideoLink, VideoRejection, YouTubeChannel
from server.videos.youtube import YouTubeVideo, upload_ids, videos

IST = datetime.timedelta(hours=5, minutes=30)
RECENT = datetime.timedelta(days=3)
MIN_DURATION_S = 300
LIVE_SPAN = datetime.timedelta(days=1)  # streams: tournament dates + 1 day
UPLOAD_SPAN = datetime.timedelta(days=21)  # uploads: tournament dates + 21 days
BEFORE_PLAY = datetime.timedelta(hours=1)
AFTER_PLAY = datetime.timedelta(hours=2)


def naive_ist(at: datetime.datetime) -> datetime.datetime:
    return (at.astimezone(datetime.UTC) + IST).replace(tzinfo=None)


def span(is_live: bool) -> datetime.timedelta:
    """How long after a tournament's last day a video still belongs to it."""
    return LIVE_SPAN if is_live else UPLOAD_SPAN


def window_tournaments(when: datetime.datetime, is_live: bool) -> list[int]:
    """Tournaments whose dates (plus the grace after them) hold a video starting at `when`."""
    day = naive_ist(when).date()
    return list(
        Tournament.objects.filter(
            event__start_date__lte=day, event__end_date__gte=day - span(is_live)
        ).values_list("id", flat=True)
    )


def _match_ist(match: Match) -> datetime.datetime:
    return cast(datetime.datetime, match.time).replace(tzinfo=None)


def in_play(now: datetime.datetime) -> bool:
    """Is a tournament live, or a match day running (now is naive IST)?"""
    if Tournament.objects.filter(status=Tournament.Status.LIVE).exists():
        return True
    day = datetime.datetime.combine(now.date(), datetime.time(), tzinfo=datetime.UTC)
    today = list(
        Match.objects.filter(time__gte=day, time__lt=day + datetime.timedelta(days=1)).only(
            "time", "duration_mins"
        )
    )
    if not today:
        return False
    first = min(_match_ist(m) for m in today) - BEFORE_PLAY
    last = max(_match_ist(m) + datetime.timedelta(minutes=m.duration_mins) for m in today)
    return first <= now <= last + AFTER_PLAY


def _video_end(video: Video) -> datetime.datetime | None:
    """Naive IST end of what a stream's video holds: its VOD can be shorter than the stream."""
    if not video.actual_start:
        return None
    ends = [video.actual_end] if video.actual_end else []
    if video.duration_s:
        ends.append(video.actual_start + datetime.timedelta(seconds=video.duration_s))
    return naive_ist(min(ends)) if ends else None


def start_in(video: Video, at: datetime.datetime | None) -> int | None:
    """Seconds into a stream where `at` (naive IST) falls: 0 before it, None past its end."""
    if not (video.actual_start and at):
        return None
    end = _video_end(video)
    if end and at >= end:
        return None
    return max(0, int((at - naive_ist(video.actual_start)).total_seconds()))


def is_field_stream(video: Video) -> bool:
    """A finished stream of one whole field: it can show many matches."""
    return (
        video.status == Video.Status.COMPLETED
        and bool(video.actual_start and video.actual_end)
        and field_number(video.title) is not None
    )


def save_video(v: YouTubeVideo) -> Video:
    fields = asdict(v)
    del fields["youtube_id"], fields["private"]
    video, _ = Video.objects.update_or_create(
        youtube_id=v.youtube_id,
        defaults={**fields, "available": True, "refreshed_at": timezone.now()},
    )
    return video


def _gone(video: Video) -> None:
    """Gone or private: keep a row a director decided on, without YouTube's data."""
    if (
        video.hidden
        or video.links.filter(source=VideoLink.Source.DIRECTOR).exists()
        or VideoRejection.objects.filter(video=video).exists()
    ):
        video.available = False
        video.title = ""
        video.save()
    else:
        video.delete()


def _tagged(video: Video) -> bool:
    """Tagged by tag_videos or in the admin: the matcher leaves it alone."""
    return bool(
        video.event_id
        or video.squad_id
        or video.event_name
        or video.opponent
        or video.team_india
        or video.teams.exists()
    )


def link(video: Video, now: datetime.datetime) -> None:
    """Recompute the video's automatic links; director links, tags and rejections win."""
    short = video.duration_s is not None and video.duration_s < MIN_DURATION_S  # tests, clips
    when = video.actual_start or video.published_at
    auto = video.links.filter(source=VideoLink.Source.AUTO)
    directed = set(
        video.links.filter(source=VideoLink.Source.DIRECTOR).values_list("match_id", flat=True)
    )
    if directed and video.actual_start:  # A link made before the stream began has no start.
        unset = video.links.filter(source=VideoLink.Source.DIRECTOR, start_s=None)
        for row in unset.select_related("match"):
            at = _match_ist(row.match) if row.match.time else None
            row.start_s = start_in(video, at)
            if row.start_s is not None:
                row.save()
    # A director's link wins for its own match; a field stream's other games stay.
    if (
        video.hidden
        or video.kind not in (Video.Kind.MATCH, Video.Kind.STREAM)
        or (video.kind == Video.Kind.STREAM and not is_field_stream(video))
        or video.status == Video.Status.UPCOMING
        or short
        or not when
        or (directed and not is_field_stream(video))
    ):
        auto.delete()
        return
    if _tagged(video):
        return
    is_live = video.actual_start is not None
    events = {
        t: (title, kind)
        for t, title, kind in Tournament.objects.filter(
            id__in=window_tournaments(when, is_live)
        ).values_list("id", "event__title", "event__type")
    }
    rejected = set(VideoRejection.objects.filter(video=video).values_list("match_id", flat=True))
    auto.filter(match_id__in=rejected).delete()  # A director said no.
    slots = [
        Slot(
            match_id=m.id,
            tournament_id=m.tournament_id,
            start=_match_ist(m) if m.time else None,
            duration_mins=m.duration_mins,
            field_name=m.field.name if m.field else "",
            team_1=m.team_1.name.strip() if m.team_1 else "",
            team_2=m.team_2.name.strip() if m.team_2 else "",
            event=m.tournament.event.title,
        )
        for m in Match.objects.filter(tournament_id__in=events).select_related(
            "field", "team_1", "team_2", "tournament__event"
        )
    ]
    start = naive_ist(video.actual_start) if video.actual_start else None
    end = _video_end(video)
    # A finished stream of a whole field shows every game played there while it ran.
    games = (
        field_games(video.title, start, end, slots)
        if is_field_stream(video) and start and end
        else []
    )
    found: dict[int, int | None] = {m: s for m, s in games if m not in rejected | directed}
    tournament_id: int | None = None  # With only director links, theirs already set it.
    if found:
        linked = {s.tournament_id for s in slots if s.match_id in found}
        tournament_id = linked.pop() if len(linked) == 1 else None
    elif not directed and video.kind == Video.Kind.MATCH:  # A stream is never one game.
        match_id, tournament_id, several = pick(
            video.title, start, is_live, events, slots, rejected
        )
        if match_id:
            found = {
                match_id: start_in(video, next(s.start for s in slots if s.match_id == match_id))
            }
        elif several and auto.exists():
            return  # Two fit: the link it has stays, and so does its tournament.
    # Nothing fits any more: the match moved, or the title changed.
    auto.exclude(match_id__in=list(found)).delete()
    for match_id, start_s in found.items():
        row, made = VideoLink.objects.get_or_create(
            video=video,
            match_id=match_id,
            defaults={"source": VideoLink.Source.AUTO, "start_s": start_s},
        )
        if not made and row.start_s != start_s:  # saving only changes keeps caches warm
            row.start_s = start_s
            row.save()
    # Without a match, a tournament only fills a gap: it never moves the video.
    moves = found or not video.tournament_id
    if tournament_id and moves and video.tournament_id != tournament_id:
        video.tournament_id = tournament_id
        video.save()


def sync(now: datetime.datetime, pages: int | None = 1) -> list[tuple[str, int | None]]:
    """Store new and changing channel videos, then relink recent ones. Now is naive IST."""
    # Every API call comes first, so an error leaves the database as it was.
    ids: list[str] = []
    for channel in YouTubeChannel.objects.filter(active=True):
        ids += upload_ids(channel.channel_id, pages)
    settled = set(
        Video.objects.filter(youtube_id__in=ids)
        .exclude(status__in=[Video.Status.UPCOMING, Video.Status.LIVE])
        .exclude(status=Video.Status.COMPLETED, duration_s=None)  # YouTube adds it late
        .values_list("youtube_id", flat=True)
    )
    fetched = videos([i for i in ids if i not in settled])
    proposals: list[tuple[str, int | None]] = []
    with transaction.atomic():
        for v in fetched:
            if not v.private:
                save_video(v)
            elif gone := Video.objects.filter(youtube_id=v.youtube_id).first():
                _gone(gone)
        if pages is None:
            recent = Video.objects.filter(youtube_id__in=ids)
        else:
            since = (now - IST - RECENT).replace(tzinfo=datetime.UTC)
            recent = Video.objects.filter(
                Q(actual_start__gte=since) | Q(actual_start=None, published_at__gte=since)
            )
        for video in recent.order_by("pk"):
            link(video, now)
            found = video.links.filter(source=VideoLink.Source.AUTO).order_by("start_s", "pk")
            matched: list[int | None] = [*found.values_list("match_id", flat=True)] or [None]
            proposals += [(cast(str, video.youtube_id), m) for m in matched]
    return proposals


def refresh(now: datetime.datetime) -> int:
    """Re-read every stored YouTube video, as YouTube's terms ask; returns how many are still up."""
    stored = list(Video.objects.exclude(youtube_id=None))
    found = {v.youtube_id: v for v in videos([cast(str, v.youtube_id) for v in stored])}
    count = 0
    with transaction.atomic():
        for video in stored:
            v = found.get(cast(str, video.youtube_id))
            if v and not v.private:
                save_video(v)
                count += 1
            else:
                _gone(video)
    return count
