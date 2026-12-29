import datetime
from typing import Any
from unittest.mock import patch

from django.test import override_settings

from server.tests.base import create_event, create_tournament
from server.tests.test_tournament_api_perf import TournamentApiTestCase
from server.tournament.models import Match
from server.videos.models import Video, VideoLink, VideoRejection
from server.videos.youtube import YouTubeError

YT = "https://www.youtube.com/watch?v=aaaaaaaaaaa"
BAD = {"message": "Paste a YouTube or other video link"}


@override_settings(YOUTUBE_API_KEY="")
class TestDirectorVideos(TournamentApiTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.match = self.make_match()
        self.other = self.make_match()

    def staff(self) -> None:
        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)

    def post(self, path: str, **body: Any) -> Any:
        return self.client.post(path, data=body, content_type="application/json")

    def add(self, url: str, match: Any = None) -> Any:
        return self.post(f"/api/match/{(match or self.match).id}/videos", url=url)

    def test_add_youtube_link(self) -> None:
        self.staff()
        with patch("server.videos.youtube.videos") as fetch:
            response = self.add(YT)
        fetch.assert_not_called()
        self.assertEqual(200, response.status_code, response.content)
        video = Video.objects.get(youtube_id="aaaaaaaaaaa")
        self.assertEqual(video.id, response.json()["id"])
        self.assertEqual("", video.title)
        self.assertEqual(self.tournament, video.tournament)
        link = VideoLink.objects.get(video=video)
        self.assertEqual(
            (self.match, "director", self.user), (link.match, link.source, link.linked_by)
        )

    def test_add_youtube_link_reads_details_when_keyed(self) -> None:
        self.staff()
        with (
            patch("server.videos.youtube.videos", side_effect=YouTubeError("down")),
            self.settings(YOUTUBE_API_KEY="k"),
        ):
            self.assertEqual(200, self.add(YT).status_code)
        self.assertEqual("", Video.objects.get().title)

    def test_add_link_rejects_bad_url(self) -> None:
        self.staff()
        for bad in (
            "not a url",
            "ftp://x.com/a",
            "https://",
            "https://a.com/x y",
            "https://x.com/" + "a" * 300,
        ):
            response = self.add(bad)
            self.assertEqual(400, response.status_code)
            self.assertEqual(BAD["message"], response.json()["message"])
        response = self.add(" https://vimeo.com/1 ")
        self.assertEqual(200, response.status_code)
        self.assertEqual("https://vimeo.com/1", response.json()["watch_url"])
        self.assertEqual("https://vimeo.com/1", Video.objects.get().url)

    def test_add_clears_a_rejection(self) -> None:
        self.staff()
        video = Video.objects.create(youtube_id="aaaaaaaaaaa")
        VideoRejection.objects.create(video=video, match=self.match)
        self.add(YT)
        self.assertFalse(VideoRejection.objects.exists())

    def test_remove_records_rejection(self) -> None:
        self.staff()
        video_id = self.add(YT).json()["id"]
        response = self.client.delete(f"/api/match/{self.match.id}/videos/{video_id}")
        self.assertEqual(200, response.status_code)
        self.assertFalse(VideoLink.objects.exists())
        self.assertTrue(VideoRejection.objects.filter(video_id=video_id, match=self.match).exists())

    def test_move(self) -> None:
        self.staff()
        video_id = self.add(YT).json()["id"]
        third = self.make_match()
        VideoLink.objects.create(video_id=video_id, match=third, source="auto")
        VideoRejection.objects.create(video_id=video_id, match=self.other)
        response = self.post(f"/api/videos/{video_id}/move", match_id=self.other.id)
        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual(
            [self.other.id], list(VideoLink.objects.values_list("match_id", flat=True))
        )
        self.assertEqual("director", VideoLink.objects.get().source)
        self.assertEqual(
            {self.match.id, third.id},
            set(VideoRejection.objects.values_list("match_id", flat=True)),
        )

    def test_hide(self) -> None:
        self.staff()
        video_id = self.add(YT).json()["id"]
        self.assertEqual(200, self.post(f"/api/videos/{video_id}/hidden", hidden=True).status_code)
        self.assertTrue(Video.objects.get().hidden)
        self.post(f"/api/videos/{video_id}/hidden", hidden=False)
        self.assertFalse(Video.objects.get().hidden)

    def test_non_manager_gets_401(self) -> None:
        video = Video.objects.create(youtube_id="aaaaaaaaaaa", tournament=self.tournament)
        VideoLink.objects.create(video=video, match=self.match, source="auto")
        self.client.force_login(self.user)
        for response in (
            self.add(YT),
            self.client.delete(f"/api/match/{self.match.id}/videos/{video.id}"),
            self.post(f"/api/videos/{video.id}/move", match_id=self.other.id),
            self.post(f"/api/videos/{video.id}/hidden", hidden=True),
            self.client.get(f"/api/tournament/{self.tournament.id}/videos/unmatched"),
        ):
            self.assertEqual(401, response.status_code)
        self.assertEqual(1, VideoLink.objects.count())
        self.assertFalse(Video.objects.get().hidden)

    def test_unmatched_in_both_tournaments(self) -> None:
        self.staff()
        other_event = create_event("NWCS")
        other_event.start_date = self.event.start_date
        other_event.end_date = self.event.end_date
        other_event.save()
        other = create_tournament(other_event)
        start = datetime.datetime.combine(
            self.event.start_date, datetime.time(4), tzinfo=datetime.UTC
        )
        stream = Video.objects.create(youtube_id="aaaaaaaaaaa", status="live", actual_start=start)
        hidden = Video.objects.create(youtube_id="bbbbbbbbbbb", hidden=True, published_at=start)
        Video.objects.create(
            youtube_id="ccccccccccc", published_at=start - datetime.timedelta(days=30)
        )
        linked = Video.objects.create(youtube_id="ddddddddddd", published_at=start)
        VideoLink.objects.create(video=linked, match=self.match, source="auto")
        mine = Video.objects.create(youtube_id="eeeeeeeeeee", tournament=self.tournament)
        for t in (self.tournament, other):
            body = self.client.get(f"/api/tournament/{t.id}/videos/unmatched").json()
            expected = {stream.id, hidden.id} | ({mine.id} if t == self.tournament else set())
            self.assertEqual(expected, {v["id"] for v in body})
        flags = {v["id"]: (v["hidden"], v["available"]) for v in body}
        self.assertEqual((True, True), flags[hidden.id])

    def test_unmatched_lists_linked_videos_directors_must_fix(self) -> None:
        self.staff()
        sibling = self.sibling()
        theirs = Match.objects.create(
            tournament=sibling, sequence_number=1, placeholder_seed_1=1, placeholder_seed_2=2
        )
        gone = Video.objects.create(youtube_id="aaaaaaaaaaa", available=False)
        hidden = Video.objects.create(youtube_id="bbbbbbbbbbb", hidden=True)
        fine = Video.objects.create(youtube_id="ccccccccccc")
        upcoming = Video.objects.create(youtube_id="fffffffffff", status="upcoming")
        clip = Video.objects.create(youtube_id="ggggggggggg", status="completed", duration_s=299)
        elsewhere = Video.objects.create(youtube_id="ddddddddddd", available=False)
        loose = Video.objects.create(youtube_id="eeeeeeeeeee", tournament=self.tournament)
        for video, match in (
            (gone, self.other),
            (gone, self.match),
            (hidden, self.match),
            (fine, self.match),
            (upcoming, self.match),
            (clip, self.other),
            (elsewhere, theirs),
        ):
            VideoLink.objects.create(video=video, match=match, source="director")
        with self.assertNumQueries(8):
            body = self.client.get(f"/api/tournament/{self.tournament.id}/videos/unmatched").json()
        found = {v["id"]: v["match_ids"] for v in body}
        self.assertEqual(
            {
                gone.id: sorted([self.match.id, self.other.id]),
                hidden.id: [self.match.id],
                upcoming.id: [self.match.id],
                clip.id: [self.other.id],
                loose.id: [],
            },
            found,
        )

    def test_update_match_video_url_adds_link(self) -> None:
        self.staff()
        response = self.post(f"/api/match/{self.match.id}/update", video_url=YT)
        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual("director", VideoLink.objects.get(match=self.match).source)
        self.match.refresh_from_db()
        self.assertIsNone(self.match.video_url)
        response = self.post(f"/api/match/{self.match.id}/update", video_url="nope")
        self.assertEqual(400, response.status_code)
        self.assertEqual(BAD["message"], response.json()["message"])

    def sibling(self) -> Any:
        """Another tournament on the same dates, with `self.user` its only director."""
        event = create_event("NWCS")
        event.start_date, event.end_date = self.event.start_date, self.event.end_date
        event.save()
        other = create_tournament(event)
        other.directors.add(self.user)
        self.client.force_login(self.user)
        return other

    def stream_start(self) -> datetime.datetime:
        return datetime.datetime.combine(
            self.event.start_date, datetime.time(4), tzinfo=datetime.UTC
        )

    def shared_stream(self) -> Video:
        return Video.objects.create(
            youtube_id="aaaaaaaaaaa", status="live", actual_start=self.stream_start()
        )

    def test_director_hides_a_stream_shared_by_two_tournaments(self) -> None:
        other = self.sibling()
        video = self.shared_stream()
        response = self.post(f"/api/videos/{video.id}/hidden", hidden=True)
        self.assertEqual(200, response.status_code)
        body = self.client.get(f"/api/tournament/{other.id}/videos/unmatched").json()
        self.assertEqual([video.id], [v["id"] for v in body])

    def test_move_keeps_a_schemeless_url_video(self) -> None:
        self.staff()
        video = Video.objects.create(url="vimeo.com/1")
        VideoLink.objects.create(video=video, match=self.match, source="auto")
        response = self.post(f"/api/videos/{video.id}/move", match_id=self.other.id)
        self.assertEqual(200, response.status_code)
        self.assertEqual([self.other.id], list(video.links.values_list("match_id", flat=True)))

    def test_director_of_another_tournament_gets_401(self) -> None:
        other = self.sibling()
        video = Video.objects.create(
            youtube_id="aaaaaaaaaaa", tournament=self.tournament, actual_start=self.stream_start()
        )
        VideoLink.objects.create(video=video, match=self.match, source="auto")
        theirs = Match.objects.create(
            tournament=other, sequence_number=1, placeholder_seed_1=1, placeholder_seed_2=2
        )
        mine = Video.objects.create(youtube_id="bbbbbbbbbbb")
        VideoLink.objects.create(video=mine, match=theirs, source="auto")
        for response in (
            self.post(f"/api/videos/{video.id}/move", match_id=theirs.id),
            self.post(f"/api/videos/{mine.id}/move", match_id=self.match.id),
            self.client.delete(f"/api/match/{self.match.id}/videos/{video.id}"),
            self.post(f"/api/videos/{video.id}/hidden", hidden=True),
            self.client.get(f"/api/tournament/{self.tournament.id}/videos/unmatched"),
        ):
            self.assertEqual(401, response.status_code)
        video.refresh_from_db()
        self.assertFalse(video.hidden)
        self.assertEqual(
            {video.id: self.match.id, mine.id: theirs.id},
            dict(VideoLink.objects.values_list("video_id", "match_id")),
        )

    def test_director_of_another_tournament_leaves_its_links_and_hides(self) -> None:
        other = self.sibling()
        theirs = Match.objects.create(
            tournament=other, sequence_number=1, placeholder_seed_1=1, placeholder_seed_2=2
        )
        shared = Video.objects.create(youtube_id="aaaaaaaaaaa", tournament=self.tournament)
        VideoLink.objects.create(video=shared, match=self.match, source="auto")
        hidden = Video.objects.create(
            youtube_id="bbbbbbbbbbb", tournament=self.tournament, hidden=True
        )
        for video in (shared, hidden):
            response = self.add(f"https://youtu.be/{video.youtube_id}", match=theirs)
            self.assertEqual(200, response.status_code, response.content)
        self.assertEqual(
            {(shared.id, self.match.id, "auto"), (shared.id, theirs.id, "director")},
            set(VideoLink.objects.filter(video=shared).values_list("video", "match", "source")),
        )
        hidden.refresh_from_db()
        self.assertTrue(hidden.hidden)

    def test_remove_last_link_drops_the_video_from_the_tournament(self) -> None:
        self.staff()
        video_id = self.add(YT).json()["id"]
        kept = Video.objects.create(youtube_id="bbbbbbbbbbb", tournament=self.tournament)
        VideoLink.objects.create(video=kept, match=self.match, source="auto")
        VideoLink.objects.create(video=kept, match=self.other, source="auto")
        self.client.delete(f"/api/match/{self.match.id}/videos/{video_id}")
        self.client.delete(f"/api/match/{self.match.id}/videos/{kept.id}")
        self.assertIsNone(Video.objects.get(id=video_id).tournament)
        self.assertEqual(self.tournament, Video.objects.get(id=kept.id).tournament)

    def test_add_youtube_link_without_scheme(self) -> None:
        self.staff()
        response = self.add(" youtu.be/aaaaaaaaaaa ")
        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual("aaaaaaaaaaa", Video.objects.get().youtube_id)
        self.assertEqual(400, self.add("vimeo.com/1").status_code)

    def test_director_add_unhides(self) -> None:
        self.staff()
        Video.objects.create(youtube_id="aaaaaaaaaaa", hidden=True)
        self.add(YT)
        self.assertFalse(Video.objects.get().hidden)

    def field_stream(self) -> Video:
        """A finished 6 h Field 1 stream from 07:38 IST, auto-linked to two games."""
        start = datetime.datetime(2026, 12, 26, 2, 8, tzinfo=datetime.UTC)
        video = Video.objects.create(
            youtube_id="aaaaaaaaaaa",
            title="Field 1 | Nationals",
            status="completed",
            actual_start=start,
            actual_end=start + datetime.timedelta(hours=6),
            duration_s=21600,
            tournament=self.tournament,
        )
        for match, hhmm, start_s in ((self.match, (7, 40), 120), (self.other, (9, 10), 5520)):
            match.time = datetime.datetime(2026, 12, 26, *hhmm, tzinfo=datetime.UTC)
            match.save()
            VideoLink.objects.create(video=video, match=match, source="auto", start_s=start_s)
        return video

    def test_director_add_keeps_a_field_streams_other_games(self) -> None:
        self.staff()
        video = self.field_stream()
        third = self.make_match()
        third.time = datetime.datetime(2026, 12, 26, 12, 0, tzinfo=datetime.UTC)
        third.save()
        self.assertEqual(200, self.add(YT, match=third).status_code)
        self.assertEqual(
            {
                (self.match.id, "auto", 120),
                (self.other.id, "auto", 5520),
                (third.id, "director", 15720),
            },
            set(video.links.values_list("match_id", "source", "start_s")),
        )

    def test_director_link_opens_where_its_match_starts(self) -> None:
        self.staff()
        start = datetime.datetime(2026, 12, 26, 2, 8, tzinfo=datetime.UTC)  # 07:38 IST
        Video.objects.create(
            youtube_id="aaaaaaaaaaa", status="completed", actual_start=start, duration_s=3600
        )
        for hhmm, expected in (((7, 30), 0), ((7, 48), 600), ((8, 40), None)):
            with self.subTest(hhmm):
                self.match.time = datetime.datetime(2026, 12, 26, *hhmm, tzinfo=datetime.UTC)
                self.match.save()
                self.add(YT)
                self.assertEqual(expected, VideoLink.objects.get(match=self.match).start_s)

    def test_move_one_game_of_a_field_stream(self) -> None:
        self.staff()
        video = self.field_stream()
        third = self.make_match()
        third.time = datetime.datetime(2026, 12, 26, 12, 0, tzinfo=datetime.UTC)
        third.save()
        path = f"/api/videos/{video.id}/move"
        response = self.post(path, match_id=third.id, from_match_id=self.match.id)
        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual(
            {(self.other.id, "auto", 5520), (third.id, "director", 15720)},
            set(video.links.values_list("match_id", "source", "start_s")),
        )
        self.assertEqual(
            [self.match.id], list(VideoRejection.objects.values_list("match_id", flat=True))
        )
