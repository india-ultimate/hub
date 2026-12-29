import datetime
from dataclasses import replace
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from server.core.models import Team
from server.tournament.models import Event, Match, Tournament, TournamentField
from server.videos.models import Video, VideoLink, VideoRejection, YouTubeChannel
from server.videos.sync import in_play, refresh, sync
from server.videos.youtube import YouTubeError, YouTubeVideo

DAY = datetime.date(2026, 12, 26)
UTC = datetime.UTC


def _at(hour: int, minute: int = 0, day: datetime.date = DAY) -> datetime.datetime:
    """Naive IST, like ist_now()."""
    return datetime.datetime.combine(day, datetime.time(hour, minute))


NOW = _at(8)
# The command reads the clock itself. Run it after the fixture's matches are over, or
# on DAY itself a real clock would find them in play.
COMMAND_NOW = _at(20)


def _ist(hour: int, minute: int = 0, day: datetime.date = DAY) -> datetime.datetime:
    """A match time: IST digits stored with a UTC label."""
    return datetime.datetime.combine(day, datetime.time(hour, minute), tzinfo=UTC)


def _stream(
    youtube_id: str,
    title: str,
    start: datetime.datetime,
    status: str = "live",
    duration_s: int | None = None,
    private: bool = False,
    end: datetime.datetime | None = None,
) -> YouTubeVideo:
    return YouTubeVideo(
        youtube_id=youtube_id,
        title=title,
        channel_id="UCuzS5hNH7SOHI_a91DqNYFQ",
        status=status,
        scheduled_start=start,
        actual_start=start,
        actual_end=end,
        published_at=start,
        duration_s=duration_s,
        private=private,
    )


class FakeYouTube:
    def __init__(self, *found: YouTubeVideo) -> None:
        self.found = {v.youtube_id: v for v in found}
        self.calls = 0

    def upload_ids(self, channel_id: str, pages: int | None = 1) -> list[str]:
        self.calls += 1
        return list(self.found)

    def videos(self, ids: list[str]) -> list[YouTubeVideo]:
        self.calls += 1
        return [self.found[i] for i in ids if i in self.found]


@override_settings(YOUTUBE_API_KEY="test-key")
class TestSync(TestCase):
    def setUp(self) -> None:
        YouTubeChannel.objects.get_or_create(
            channel_id="UCuzS5hNH7SOHI_a91DqNYFQ", defaults={"name": "India Ultimate"}
        )
        self.event = Event.objects.create(
            title="Nationals",
            start_date=DAY,
            end_date=DAY + datetime.timedelta(days=2),
            team_registration_start_date=DAY - datetime.timedelta(days=30),
            team_registration_end_date=DAY - datetime.timedelta(days=20),
            player_registration_start_date=DAY - datetime.timedelta(days=19),
            player_registration_end_date=DAY - datetime.timedelta(days=5),
        )
        self.tournament = Tournament.objects.create(event=self.event)
        self.field_1 = TournamentField.objects.create(tournament=self.tournament, name="Field 1")
        self.phoenix = Team.objects.create(name="Phoenix")
        self.goosebumps = Team.objects.create(name="Goosebumps ")
        self.hawks = Team.objects.create(name="Hawks")
        self.owls = Team.objects.create(name="Owls")
        self.m1 = self._match(_ist(7, 40), self.phoenix, self.goosebumps, name="R1 1")
        self.m2 = self._match(_ist(9, 20), self.hawks, self.owls, name="R1 2")

    def _match(
        self,
        time: datetime.datetime,
        team_1: Team | None,
        team_2: Team | None,
        name: str,
        field: TournamentField | None = None,
    ) -> Match:
        return Match.objects.create(
            tournament=self.tournament,
            sequence_number=1,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
            name=name,
            time=time,
            field=field or self.field_1,
            team_1=team_1,
            team_2=team_2,
        )

    def _sync(self, fake: FakeYouTube, **kwargs: object) -> list[tuple[str, int | None]]:
        with (
            patch("server.videos.sync.upload_ids", fake.upload_ids),
            patch("server.videos.sync.videos", fake.videos),
        ):
            return sync(NOW, **kwargs)  # type: ignore[arg-type]

    def _refresh(self, fake: FakeYouTube) -> int:
        with patch("server.videos.sync.videos", fake.videos):
            return refresh(NOW)

    def _command(self, fake: FakeYouTube, *args: str) -> str:
        out = StringIO()
        with (
            patch("server.videos.sync.upload_ids", fake.upload_ids),
            patch("server.videos.sync.videos", fake.videos),
            patch("server.management.commands.sync_videos.ist_now", lambda: COMMAND_NOW),
        ):
            call_command("sync_videos", *args, stdout=out)
        return out.getvalue()

    def _starts(self) -> list[tuple[int, int | None]]:
        return list(
            VideoLink.objects.filter(source=VideoLink.Source.AUTO)
            .order_by("match__time")
            .values_list("match_id", "start_s")
        )

    def _auto(self) -> list[tuple[str | None, int]]:
        return list(
            VideoLink.objects.filter(source=VideoLink.Source.AUTO).values_list(
                "video__youtube_id", "match_id"
            )
        )

    def test_links_live_stream(self) -> None:
        start = datetime.datetime(2026, 12, 26, 2, 8, tzinfo=UTC)  # 07:38 IST
        fake = FakeYouTube(
            _stream("stream00001", "Field 1 | Nationals | Phoenix vs Goosebumps", start),
            _stream("clip0000001", "Field 1 | clip", start, status="completed", duration_s=120),
        )
        self.assertEqual(
            [("stream00001", self.m1.id), ("clip0000001", None)],
            self._sync(fake),
        )
        self.assertEqual([("stream00001", self.m1.id)], self._auto())
        self.assertEqual([(self.m1.id, 120)], self._starts())  # 07:40 is 2 min in
        video = Video.objects.get(youtube_id="stream00001")
        self.assertEqual(self.tournament, video.tournament)
        self.assertIsNotNone(video.refreshed_at)

    def _field_day(self, minute: int = 38, duration_s: int = 21600) -> tuple[YouTubeVideo, Match]:
        """A finished 6 h Field 1 stream from 07:38; Field 2 has a game at the same time as M2."""
        field_2 = TournamentField.objects.create(tournament=self.tournament, name="Field 2")
        other = self._match(_ist(9, 20), self.phoenix, self.owls, name="R1 3", field=field_2)
        start = datetime.datetime(2026, 12, 26, 2, minute - 30, tzinfo=UTC)  # 07:mm IST
        end = start + datetime.timedelta(hours=6)
        title = "LIVE: Day 1 | Nationals | Field 1"
        return _stream("stream00001", title, start, "completed", duration_s, end=end), other

    def test_links_every_game_of_a_finished_field_stream(self) -> None:
        stream, _ = self._field_day()
        self.assertEqual(
            [("stream00001", self.m1.id), ("stream00001", self.m2.id)],
            self._sync(FakeYouTube(stream)),
        )
        self.assertEqual([(self.m1.id, 120), (self.m2.id, 6120)], self._starts())
        self.assertEqual(self.tournament, Video.objects.get().tournament)

    def test_field_stream_tagged_as_a_stream_links_every_game(self) -> None:
        stream, _ = self._field_day()
        self._sync(FakeYouTube(stream))
        Video.objects.update(kind=Video.Kind.STREAM)
        self._sync(FakeYouTube(stream))
        self.assertEqual([(self.m1.id, 120), (self.m2.id, 6120)], self._starts())

    def test_stream_of_a_field_without_games_is_never_one_game(self) -> None:
        stream, _ = self._field_day()
        # Field 3 has no games, but the title names M1's teams: a match video links to M1.
        stream = replace(stream, title="LIVE: Day 1 | Nationals | Field 3 | Phoenix vs Goosebumps")
        self._sync(FakeYouTube(stream))
        self.assertEqual([("stream00001", self.m1.id)], self._auto())
        Video.objects.update(kind=Video.Kind.STREAM)
        self._sync(FakeYouTube(stream))
        self.assertEqual([], self._auto())

    def test_stream_that_is_not_a_field_stream_keeps_no_links(self) -> None:
        start = datetime.datetime(2026, 12, 26, 2, 8, tzinfo=UTC)
        stream = _stream("stream00001", "Nationals | Phoenix vs Goosebumps", start)
        self._sync(FakeYouTube(stream))
        self.assertEqual([("stream00001", self.m1.id)], self._auto())
        Video.objects.update(kind=Video.Kind.STREAM)
        self._sync(FakeYouTube(stream))
        self.assertEqual([], self._auto())

    def test_field_stream_keeps_rejections_and_director_links(self) -> None:
        stream, other = self._field_day()
        fake = FakeYouTube(stream)
        self._sync(fake)
        VideoRejection.objects.create(video=Video.objects.get(), match=self.m1)
        self._sync(fake)
        self.assertEqual([(self.m2.id, 6120)], self._starts())
        # A director's link wins for its own match only.
        VideoLink.objects.create(
            video=Video.objects.get(), match=other, source=VideoLink.Source.DIRECTOR
        )
        self._sync(fake)
        self.assertEqual([(self.m2.id, 6120)], self._starts())
        VideoLink.objects.filter(match=self.m2).update(source=VideoLink.Source.DIRECTOR)
        self._sync(fake)
        self.assertEqual([], self._starts())
        self.assertEqual(2, VideoLink.objects.filter(source=VideoLink.Source.DIRECTOR).count())

    def test_director_link_made_before_the_stream_gets_its_start(self) -> None:
        video = Video.objects.create(youtube_id="stream00001", status=Video.Status.UPCOMING)
        VideoLink.objects.create(video=video, match=self.m1, source=VideoLink.Source.DIRECTOR)
        VideoLink.objects.create(
            video=video, match=self.m2, source=VideoLink.Source.DIRECTOR, start_s=999
        )
        start = datetime.datetime(2026, 12, 26, 2, 8, tzinfo=UTC)  # 07:38 IST
        self._sync(FakeYouTube(_stream("stream00001", "Nationals Day 1", start)))
        self.assertEqual(
            [(self.m1.id, 120), (self.m2.id, 999)],
            list(VideoLink.objects.order_by("match__time").values_list("match_id", "start_s")),
        )

    def test_resync_keeps_the_same_link_rows(self) -> None:
        stream, _ = self._field_day()
        fake = FakeYouTube(stream)
        self._sync(fake)
        before = list(VideoLink.objects.order_by("pk").values_list("pk", "match_id", "start_s"))
        self._sync(fake)
        after = list(VideoLink.objects.order_by("pk").values_list("pk", "match_id", "start_s"))
        self.assertEqual(before, after)
        self.assertEqual(2, len(after))

    def test_field_stream_that_started_late_opens_its_first_game_at_0(self) -> None:
        stream, _ = self._field_day(minute=50)  # 10 min after M1's 07:40 start
        self._sync(FakeYouTube(stream))
        self.assertEqual([(self.m1.id, 0), (self.m2.id, 5400)], self._starts())

    def test_field_stream_ends_with_its_video(self) -> None:
        stream, _ = self._field_day(duration_s=3600)  # the VOD kept the first hour only
        self._sync(FakeYouTube(stream))
        self.assertEqual([(self.m1.id, 120)], self._starts())

    def test_field_stream_of_two_tournaments_follows_the_event_it_names(self) -> None:
        event = Event.objects.create(
            title="South Nationals",
            start_date=DAY,
            end_date=DAY,
            team_registration_start_date=DAY - datetime.timedelta(days=30),
            team_registration_end_date=DAY - datetime.timedelta(days=20),
            player_registration_start_date=DAY - datetime.timedelta(days=19),
            player_registration_end_date=DAY - datetime.timedelta(days=5),
        )
        south = Tournament.objects.create(event=event)
        Match.objects.create(
            tournament=south,
            sequence_number=1,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
            time=_ist(11),
            field=TournamentField.objects.create(tournament=south, name="Field 1"),
            team_1=Team.objects.create(name="Kites"),
            team_2=Team.objects.create(name="Gulls"),
        )
        stream, _ = self._field_day()  # "LIVE: Day 1 | Nationals | Field 1"
        fake = FakeYouTube(stream)
        self._sync(fake)
        self.assertEqual([(self.m1.id, 120), (self.m2.id, 6120)], self._starts())
        # Naming neither event, the stream falls back to the game it began with.
        Event.objects.filter(pk=self.event.pk).update(title="Open Championship")
        Event.objects.filter(pk=event.pk).update(title="South Regionals")
        self._sync(fake)
        self.assertEqual([(self.m1.id, 120)], self._starts())

    def test_relinks_after_swiss_reorder(self) -> None:
        start = datetime.datetime(2026, 12, 26, 2, 8, tzinfo=UTC)
        old = Video.objects.create(
            youtube_id="old00000001",
            title="Field 1 | old",
            status=Video.Status.COMPLETED,
            actual_start=start - datetime.timedelta(days=5),
            duration_s=4000,
        )
        VideoLink.objects.create(video=old, match=self.m1, source=VideoLink.Source.AUTO)
        fake = FakeYouTube(_stream("stream00001", "Field 1 | Nationals", start))
        self._sync(fake)
        self.assertIn(("stream00001", self.m1.id), self._auto())
        # Like reorder_swiss_round_matches: slots swap times within the round.
        Match.objects.filter(pk=self.m1.pk).update(time=None)
        Match.objects.filter(pk=self.m2.pk).update(time=self.m1.time)
        Match.objects.filter(pk=self.m1.pk).update(time=self.m2.time)
        self._sync(fake)
        self.assertEqual(
            {("stream00001", self.m2.id), ("old00000001", self.m1.id)}, set(self._auto())
        )

    def test_links_match_created_later(self) -> None:
        self.m1.team_1 = self.m1.team_2 = None
        self.m1.save()
        start = datetime.datetime(2026, 12, 26, 2, 8, tzinfo=UTC)
        fake = FakeYouTube(_stream("stream00001", "Field 1 | Nationals", start))
        self._sync(fake)
        self.assertEqual([], self._auto())
        self.m1.team_1, self.m1.team_2 = self.phoenix, self.goosebumps
        self.m1.save()
        self._sync(fake)
        self.assertEqual([("stream00001", self.m1.id)], self._auto())

    def test_director_choices_survive(self) -> None:
        start = datetime.datetime(2026, 12, 26, 2, 8, tzinfo=UTC)
        fake = FakeYouTube(
            _stream("director001", "Field 1 | a", start),
            _stream("rejected001", "Field 1 | b", start),
            _stream("hidden00001", "Field 1 | c", start),
        )
        self._sync(fake)
        Video.objects.filter(youtube_id="hidden00001").update(hidden=True)
        VideoLink.objects.all().delete()
        director = Video.objects.get(youtube_id="director001")
        VideoLink.objects.create(video=director, match=self.m2, source=VideoLink.Source.DIRECTOR)
        rejected = Video.objects.get(youtube_id="rejected001")
        VideoRejection.objects.create(video=rejected, match=self.m1)
        self._sync(fake)
        self.assertEqual(3, self._refresh(fake))
        self.assertEqual([], self._auto())
        self.assertEqual(
            [("director001", self.m2.id)],
            list(VideoLink.objects.values_list("video__youtube_id", "match_id")),
        )
        self.assertTrue(VideoRejection.objects.filter(video=rejected, match=self.m1).exists())
        self.assertTrue(Video.objects.get(youtube_id="hidden00001").hidden)

    def test_refresh_gone_videos(self) -> None:
        auto = Video.objects.create(youtube_id="auto0000001", title="a")
        VideoLink.objects.create(video=auto, match=self.m1, source=VideoLink.Source.AUTO)
        kept = Video.objects.create(youtube_id="kept0000001", title="k")
        VideoLink.objects.create(video=kept, match=self.m2, source=VideoLink.Source.DIRECTOR)
        Video.objects.create(url="https://vimeo.com/1", title="v")
        self.assertEqual(0, self._refresh(FakeYouTube()))
        self.assertFalse(Video.objects.filter(youtube_id="auto0000001").exists())
        kept.refresh_from_db()
        self.assertFalse(kept.available)
        self.assertEqual("", kept.title)
        self.assertTrue(Video.objects.filter(url="https://vimeo.com/1").exists())

    def test_auto_link_drops_when_stream_ends_short(self) -> None:
        start = datetime.datetime(2026, 12, 26, 2, 8, tzinfo=UTC)
        self._sync(FakeYouTube(_stream("stream00001", "Field 1 test", start)))
        self.assertEqual([("stream00001", self.m1.id)], self._auto())
        ended = _stream("stream00001", "Field 1 test", start, status="completed", duration_s=120)
        self._sync(FakeYouTube(ended))
        self.assertEqual([], self._auto())

    def test_auto_link_drops_when_video_hidden(self) -> None:
        start = datetime.datetime(2026, 12, 26, 2, 8, tzinfo=UTC)
        fake = FakeYouTube(_stream("stream00001", "Field 1 | Nationals", start))
        self._sync(fake)
        self.assertEqual([("stream00001", self.m1.id)], self._auto())
        Video.objects.filter(youtube_id="stream00001").update(hidden=True)
        self._sync(fake)
        self.assertEqual([], self._auto())

    # A match that no longer fits loses the link; two that fit keep it.
    def test_auto_link_drops_when_match_moves_away(self) -> None:
        start = datetime.datetime(2026, 12, 26, 2, 8, tzinfo=UTC)
        fake = FakeYouTube(_stream("stream00001", "Field 1 | Nationals", start))
        self._sync(fake)
        self.assertEqual([("stream00001", self.m1.id)], self._auto())
        Match.objects.filter(pk=self.m1.pk).update(time=_ist(12))
        self._sync(fake)
        self.assertEqual([], self._auto())

    def test_auto_link_stays_when_two_slots_fit(self) -> None:
        start = datetime.datetime(2026, 12, 26, 2, 8, tzinfo=UTC)
        fake = FakeYouTube(_stream("stream00001", "Field 1 | Nationals", start))
        self._sync(fake)
        self.assertEqual([("stream00001", self.m1.id)], self._auto())
        self._match(_ist(7, 50), self.hawks, self.owls, name="R1 3")
        self._sync(fake)
        self.assertEqual([("stream00001", self.m1.id)], self._auto())

    def test_auto_link_stays_when_a_new_tournament_has_the_same_match(self) -> None:
        upload = self._upload("upload00001", "Phoenix vs Goosebumps")
        self._sync(FakeYouTube(upload))
        self.assertEqual([("upload00001", self.m1.id)], self._auto())
        twin = self._match(_ist(11), self.phoenix, self.goosebumps, name="Twin")
        twin.tournament = self._phoenix_cup()
        twin.save()
        self._sync(FakeYouTube(upload), pages=None)
        self.assertEqual([("upload00001", self.m1.id)], self._auto())
        self.assertEqual(self.tournament, Video.objects.get().tournament)

    def test_rejected_field_hit_does_not_fall_back_to_names(self) -> None:
        # The same teams also fit by name on Field 2; the field hit is M1 alone.
        field_2 = TournamentField.objects.create(tournament=self.tournament, name="Field 2")
        Match.objects.create(
            tournament=self.tournament,
            sequence_number=2,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
            name="R2 1",
            time=_ist(8),
            field=field_2,
            team_1=self.phoenix,
            team_2=self.goosebumps,
        )
        start = datetime.datetime(2026, 12, 26, 2, 8, tzinfo=UTC)
        title = "Field 1 | Phoenix vs Goosebumps"
        self._sync(FakeYouTube(_stream("stream00001", "Field 1 | Nationals", start)))
        VideoRejection.objects.create(video=Video.objects.get(), match=self.m1)
        self._sync(FakeYouTube(_stream("stream00001", title, start)))
        self.assertEqual([], self._auto())

    def test_gone_video_keeps_directors_hide_and_rejection(self) -> None:
        hidden = Video.objects.create(youtube_id="hidden00001", title="h", hidden=True)
        rejected = Video.objects.create(youtube_id="rejected001", title="r")
        VideoRejection.objects.create(video=rejected, match=self.m1)
        self._refresh(FakeYouTube())
        for video in (hidden, rejected):
            video.refresh_from_db()
            self.assertFalse(video.available)
            self.assertEqual("", video.title)
        self.assertTrue(hidden.hidden)
        self.assertTrue(VideoRejection.objects.filter(video=rejected, match=self.m1).exists())

    def test_private_video_is_gone(self) -> None:
        start = datetime.datetime(2026, 12, 26, 2, 8, tzinfo=UTC)
        self._sync(FakeYouTube(_stream("stream00001", "Field 1 | Nationals", start)))
        self._sync(FakeYouTube(_stream("stream00001", "Field 1", start, private=True)))
        self.assertFalse(Video.objects.exists())

    def test_api_error_changes_nothing(self) -> None:
        YouTubeChannel.objects.create(channel_id="UCother000000000000000", name="Other")
        start = datetime.datetime(2026, 12, 26, 2, 8, tzinfo=UTC)
        fake = FakeYouTube(_stream("stream00001", "Field 1 | Nationals", start))
        first_channel = fake.upload_ids

        def upload_ids(channel_id: str, pages: int | None = 1) -> list[str]:
            if channel_id == "UCother000000000000000":
                raise YouTubeError("YouTube returned 403: quotaExceeded")
            return first_channel(channel_id, pages)

        fake.upload_ids = upload_ids  # type: ignore[method-assign]
        with self.assertRaisesRegex(CommandError, "quotaExceeded"):
            self._command(fake)
        self.assertEqual(0, Video.objects.count())

    def test_backfill_dry_run_writes_nothing(self) -> None:
        start = datetime.datetime(2026, 12, 26, 2, 8, tzinfo=UTC)
        title = "Field 1 | Nationals | Phoenix vs Goosebumps"
        # No slot fits a ceremony; it is the event's only window, so it goes under More videos.
        evening = start + datetime.timedelta(hours=10)
        ceremony = _stream("ceremony001", "Opening ceremony", evening, "completed", 4000)
        fake = FakeYouTube(_stream("stream00001", title, start), ceremony)
        out = self._command(fake, "--backfill")
        self.assertIn(f"Nationals | R1 1 | {title}", out)
        self.assertIn("Nationals | More videos | Opening ceremony", out)
        self.assertIn("Nationals: 2", out)
        self.assertIn("Videos: 2. Match links: 1. Videos under More videos: 1.", out)
        self.assertEqual(0, Video.objects.count())
        self._command(fake, "--backfill", "--write")
        self.assertEqual([("stream00001", self.m1.id)], self._auto())

    def test_rereads_a_finished_stream_without_a_duration(self) -> None:
        start = datetime.datetime(2026, 12, 26, 2, 8, tzinfo=UTC)
        ended = _stream("stream00001", "Field 1 | Nationals", start, "completed")
        self._sync(FakeYouTube(ended))
        self.assertIsNone(Video.objects.get().duration_s)
        self._sync(FakeYouTube(_stream("stream00001", "Field 1", start, "completed", 4000)))
        self.assertEqual(4000, Video.objects.get().duration_s)

    def _womens_too(self) -> Match:
        """A Women's tournament on the same days, with the same teams as Nationals (Open)."""
        Event.objects.filter(pk=self.event.pk).update(title="Bharat Trophy (Open)", type="OPN")
        womens = Event.objects.create(
            title="Bharat Trophy (Women\u2019s)",
            type="WMN",
            start_date=DAY,
            end_date=DAY + datetime.timedelta(days=2),
            team_registration_start_date=DAY,
            team_registration_end_date=DAY,
            player_registration_start_date=DAY,
            player_registration_end_date=DAY,
        )
        self.womens = Tournament.objects.create(event=womens)
        match = self._match(_ist(11), self.phoenix, self.goosebumps, name="W1")
        match.tournament = self.womens
        match.save()
        return match

    def test_title_words_choose_the_tournament(self) -> None:
        womens_match = self._womens_too()
        at = datetime.datetime(2026, 12, 27, 2, 8, tzinfo=UTC)
        fake = FakeYouTube(
            *(
                replace(_stream(youtube_id, title, at, "video", 3000), actual_start=None)
                for youtube_id, title in [
                    ("upload00001", "BHARAT TROPHY || (WOMENS) || PHOENIX-W vs GOOSEBUMPS-W"),
                    ("upload00002", "BHARAT TROPHY || (OPEN) || PHOENIX-O vs GOOSEBUMPS-O"),
                    ("upload00003", "BHARAT TROPHY || PHOENIX vs GOOSEBUMPS"),
                    ("upload00004", "Women's presentation ceremony"),
                ]
            )
        )
        self.assertEqual(
            [
                ("upload00001", womens_match.id),
                ("upload00002", self.m1.id),
                ("upload00003", None),
                ("upload00004", None),
            ],
            self._sync(fake),
        )
        tournaments = dict(Video.objects.values_list("youtube_id", "tournament"))
        self.assertEqual(tournaments["upload00003"], None)
        self.assertEqual(tournaments["upload00004"], self.womens.id)

    def _phoenix_cup(self) -> Tournament:
        cup = Event.objects.create(
            title="Phoenix Cup",
            start_date=DAY,
            end_date=DAY,
            team_registration_start_date=DAY,
            team_registration_end_date=DAY,
            player_registration_start_date=DAY,
            player_registration_end_date=DAY,
        )
        return Tournament.objects.create(event=cup)

    def _upload(self, youtube_id: str, title: str) -> YouTubeVideo:
        at = datetime.datetime(2026, 12, 27, 2, 8, tzinfo=UTC)
        return replace(_stream(youtube_id, title, at, "video", 3000), actual_start=None)

    def test_team_names_do_not_pick_the_tournament(self) -> None:
        self._phoenix_cup()
        self.assertEqual(
            [("upload00001", self.m1.id)],
            self._sync(FakeYouTube(self._upload("upload00001", "Phoenix vs Goosebumps"))),
        )
        self.assertEqual(self.tournament, Video.objects.get().tournament)

    def test_no_match_keeps_the_tournament_it_has(self) -> None:
        cup = self._phoenix_cup()
        upload = self._upload("upload00001", "Phoenix Cup presentation")
        self._sync(FakeYouTube(upload))
        self.assertEqual(cup, Video.objects.get().tournament)
        Video.objects.update(tournament=self.tournament)
        self._sync(FakeYouTube(upload), pages=None)
        self.assertEqual(self.tournament, Video.objects.get().tournament)

    def test_tagged_videos_are_left_alone(self) -> None:
        upload = self._upload("upload00001", "Phoenix vs Goosebumps")
        self._sync(FakeYouTube(upload))
        old = Event.objects.create(
            title="Old",
            start_date=DAY,
            end_date=DAY,
            team_registration_start_date=DAY,
            team_registration_end_date=DAY,
            player_registration_start_date=DAY,
            player_registration_end_date=DAY,
        )
        video = Video.objects.get()
        VideoLink.objects.all().delete()
        video.tournament = None
        video.event = old
        video.save()
        self._sync(FakeYouTube(upload), pages=None)
        self.assertEqual([], self._auto())
        video.refresh_from_db()
        self.assertIsNone(video.tournament)
        Video.objects.update(event=None)
        video.teams.add(self.phoenix)
        self._sync(FakeYouTube(upload), pages=None)
        self.assertEqual([], self._auto())
        video.teams.clear()
        Video.objects.update(team_india=True)  # Ticked in the admin.
        self._sync(FakeYouTube(upload), pages=None)
        self.assertEqual([], self._auto())

    def test_only_match_videos_link(self) -> None:
        start = datetime.datetime(2026, 12, 26, 2, 8, tzinfo=UTC)
        stream = _stream("stream00001", "Field 1 | Nationals | Phoenix vs Goosebumps", start)
        self._sync(FakeYouTube(stream))
        Video.objects.update(kind=Video.Kind.CEREMONY)
        self._sync(FakeYouTube(stream))
        self.assertEqual([], self._auto())

    @override_settings(YOUTUBE_API_KEY="")
    def test_no_key(self) -> None:
        fake = FakeYouTube()
        self.assertIn("YOUTUBE_API_KEY is not set; nothing to sync", self._command(fake))
        self.assertEqual(0, fake.calls)
        self.assertEqual(
            "", self._command(fake, "--if-in-play")
        )  # idle: the worker's log stays quiet
        self.tournament.status = Tournament.Status.LIVE
        self.tournament.save()
        self.assertIn("is not set", self._command(fake, "--if-in-play"))

    def test_in_play(self) -> None:
        Match.objects.all().delete()
        self.assertFalse(in_play(NOW))
        fake = FakeYouTube()
        self._command(fake, "--if-in-play")
        self.assertEqual(0, fake.calls)
        self._match(_ist(9), self.phoenix, self.goosebumps, name="a")
        self._match(_ist(15), self.hawks, self.owls, name="b")
        self.assertTrue(in_play(_at(8, 15)))
        self.assertFalse(in_play(_at(20)))
        self.assertFalse(in_play(_at(9, day=DAY + datetime.timedelta(days=1))))
        self.tournament.status = Tournament.Status.LIVE
        self.tournament.save()
        self.assertTrue(in_play(_at(9, day=DAY + datetime.timedelta(days=1))))
