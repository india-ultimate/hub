"""Videos of matches: YouTube streams and recordings, linked to the matches they show."""

import copy
import re
from typing import Any

from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django_prometheus.models import ExportModelOperationsMixin

from server.core.models import Team, User
from server.national_teams.models import Squad
from server.tournament.models import Event, Match, Tournament

_YOUTUBE_ID = re.compile(
    r"^(?:https?://)?(?:www\.|m\.)?(?:youtube\.com/(?:watch\?(?:[^#]*&)?v=|live/|embed/|shorts/)"
    r"|youtu\.be/)([\w-]{11})(?![\w-])"
)


def youtube_id_from_url(url: str) -> str | None:
    match = _YOUTUBE_ID.match(url.strip())
    return match.group(1) if match else None


class YouTubeChannel(ExportModelOperationsMixin("youtube_channel"), models.Model):  # type: ignore[misc]
    """A channel whose streams and uploads are listed as match videos."""

    channel_id = models.CharField(
        max_length=24,
        unique=True,
        validators=[
            RegexValidator(
                r"^UC[\w-]{22}$",
                "A channel ID starts with UC and has 24 characters; find it under the "
                "channel's About, Share channel, Copy channel ID.",
            )
        ],
    )
    name = models.CharField(max_length=100)
    active = models.BooleanField(default=True)

    def __str__(self) -> str:
        return self.name


class Video(ExportModelOperationsMixin("video"), models.Model):  # type: ignore[misc]
    """A YouTube video, or a link to some other host (url)."""

    class Status(models.TextChoices):
        UPCOMING = "upcoming"
        LIVE = "live"
        COMPLETED = "completed"
        VIDEO = "video"

    class Kind(models.TextChoices):
        MATCH = "match"
        STREAM = "stream", "Stream of several matches"
        CEREMONY = "ceremony"
        FEATURE = "feature", "Feature, highlights or promo"
        TALK = "talk", "Talks & more"

    youtube_id = models.CharField(max_length=11, unique=True, null=True, blank=True)
    url = models.URLField(max_length=255, null=True, blank=True)
    tournament = models.ForeignKey(Tournament, null=True, blank=True, on_delete=models.SET_NULL)
    title = models.CharField(max_length=200, blank=True)
    channel_id = models.CharField(max_length=24, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.VIDEO)
    scheduled_start = models.DateTimeField(null=True, blank=True)
    actual_start = models.DateTimeField(null=True, blank=True)
    actual_end = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    duration_s = models.PositiveIntegerField(null=True, blank=True)
    available = models.BooleanField(default=True)
    hidden = models.BooleanField(default=False)
    refreshed_at = models.DateTimeField(null=True, blank=True)
    # Tags for videos the matcher can't place: old events, national teams, talks.
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.MATCH)
    event = models.ForeignKey(Event, null=True, blank=True, on_delete=models.SET_NULL)
    teams = models.ManyToManyField(Team, blank=True, related_name="videos")
    squad = models.ForeignKey(Squad, null=True, blank=True, on_delete=models.SET_NULL)
    event_name = models.CharField(
        max_length=100, blank=True, help_text="An event not on the Hub, e.g. KUPA Wild Five 2023"
    )
    opponent = models.CharField(
        max_length=100, blank=True, help_text="A national team's opponent, e.g. Australia"
    )
    team_india = models.BooleanField(
        default=False,
        help_text="A Team India game, feature or talk. Always on with a squad or an opponent.",
    )
    start_s: int | None = None  # Not a column: set by VideoLink.shown_video.

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(youtube_id__isnull=False, url__isnull=True)
                | Q(youtube_id__isnull=True, url__isnull=False),
                name="video_youtube_id_xor_url",
            )
        ]

    def __str__(self) -> str:
        return self.title or self.youtube_id or str(self.url)

    def save(self, *args: Any, **kwargs: Any) -> None:
        # The admin posts empty text for a blank field; the XOR check and unique want NULL.
        self.youtube_id = self.youtube_id or None
        self.url = self.url or None
        self.team_india = self.team_india or bool(self.squad_id or self.opponent)
        super().save(*args, **kwargs)

    @property
    def watch_url(self) -> str:
        if not self.youtube_id:
            return str(self.url)
        # A stream still live opens at the live edge, where viewers expect it.
        at = f"&t={self.start_s}s" if self.start_s and self.status != self.Status.LIVE else ""
        return f"https://www.youtube.com/watch?v={self.youtube_id}{at}"

    @property
    def thumbnail_url(self) -> str | None:
        return (
            f"https://i.ytimg.com/vi/{self.youtube_id}/mqdefault.jpg" if self.youtube_id else None
        )


class VideoLink(ExportModelOperationsMixin("video_link"), models.Model):  # type: ignore[misc]
    """A video shows a match: found automatically, or set by a director."""

    class Source(models.TextChoices):
        AUTO = "auto"
        DIRECTOR = "director"

    video = models.ForeignKey(Video, on_delete=models.CASCADE, related_name="links")
    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name="video_links")
    source = models.CharField(max_length=10, choices=Source.choices)
    linked_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    start_s = models.PositiveIntegerField(null=True, blank=True)  # where the match starts
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("video", "match")

    @property
    def shown_video(self) -> Video:
        """The video, opening where this link's match starts."""
        video = copy.copy(self.video)  # One video can hold several matches.
        video.start_s = self.start_s
        return video


class VideoRejection(ExportModelOperationsMixin("video_rejection"), models.Model):  # type: ignore[misc]
    """A director said this video is not this match: the matcher leaves it alone."""

    video = models.ForeignKey(Video, on_delete=models.CASCADE)
    match = models.ForeignKey(Match, on_delete=models.CASCADE)

    class Meta:
        unique_together = ("video", "match")
