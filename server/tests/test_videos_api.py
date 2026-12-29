import datetime
from typing import Any

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from server.tests.base import create_event, create_tournament
from server.tests.test_cache_store import CacheTestCase
from server.tournament.models import Match
from server.videos.models import Video, VideoLink


class TestVideosApi(CacheTestCase):
    def video(self, youtube_id: str, **kwargs: object) -> Video:
        return Video.objects.create(
            youtube_id=youtube_id, tournament=self.tournament, title=youtube_id, **kwargs
        )

    def link(self, video: Video, match: Match | None = None) -> None:
        VideoLink.objects.create(video=video, match=match or self.match, source="auto")

    def matches(self) -> list[dict[str, Any]]:
        response = self.client.get(f"/api/tournament/{self.tournament.id}/matches")
        self.assertEqual(200, response.status_code)
        return response.json()

    def test_match_lists_videos(self) -> None:
        t = timezone.now()
        first = self.video("aaaaaaaaaaa", status="completed", actual_start=t, duration_s=3600)
        second = self.video("bbbbbbbbbbb", status="live", actual_start=t + datetime.timedelta(1))
        for hidden in (
            self.video("ccccccccccc", hidden=True),
            self.video("ddddddddddd", status="upcoming"),
            self.video("eeeeeeeeeee", available=False),
            self.video("fffffffffff", status="completed", duration_s=10),
        ):
            self.link(hidden)
        self.link(second)
        self.link(first)
        [match] = self.matches()
        self.assertEqual([first.id, second.id], [v["id"] for v in match["videos"]])
        self.assertEqual(first.watch_url, match["video_url"])
        self.assertEqual(
            "https://i.ytimg.com/vi/aaaaaaaaaaa/mqdefault.jpg", match["videos"][0]["thumbnail_url"]
        )

    def test_field_stream_opens_at_each_match(self) -> None:
        later = self.make_match()
        stream = self.video("aaaaaaaaaaa", status="completed", duration_s=21600)
        VideoLink.objects.create(video=stream, match=self.match, source="auto", start_s=0)
        VideoLink.objects.create(video=stream, match=later, source="auto", start_s=5400)
        added = self.video("bbbbbbbbbbb", status="completed", duration_s=3600)
        VideoLink.objects.create(video=added, match=later, source="director")
        url = "https://www.youtube.com/watch?v="
        by_id = {m["id"]: m for m in self.matches()}
        self.assertEqual(f"{url}aaaaaaaaaaa", by_id[self.match.id]["video_url"])
        self.assertEqual(
            [f"{url}aaaaaaaaaaa&t=5400s", f"{url}bbbbbbbbbbb"],
            [v["watch_url"] for v in by_id[later.id]["videos"]],
        )
        body = self.client.get(f"/api/tournament/slug/{self.tournament.event.slug}/videos")
        self.assertEqual(
            [[f"{url}aaaaaaaaaaa"], [f"{url}aaaaaaaaaaa&t=5400s", f"{url}bbbbbbbbbbb"]],
            [[v["watch_url"] for v in m["videos"]] for m in body.json()["matches"]],
        )

    def test_live_stream_opens_live(self) -> None:
        stream = self.video("aaaaaaaaaaa", status="live")
        VideoLink.objects.create(video=stream, match=self.match, source="auto", start_s=120)
        self.assertEqual(
            "https://www.youtube.com/watch?v=aaaaaaaaaaa", self.matches()[0]["video_url"]
        )

    def test_tournament_videos(self) -> None:
        live = self.video("aaaaaaaaaaa", status="live")
        linked = self.video("bbbbbbbbbbb", status="completed", duration_s=3600)
        ceremony = self.video("ccccccccccc", status="video")
        self.link(live)
        self.link(linked)
        self.video("ddddddddddd", hidden=True)
        slug = self.tournament.event.slug
        response = self.client.get(f"/api/tournament/slug/{slug}/videos")
        self.assertEqual(200, response.status_code)
        body = response.json()
        self.assertEqual(
            [(live.id, self.match.id)], [(v["id"], v["match_id"]) for v in body["live"]]
        )
        self.assertEqual(
            [{"match_id": self.match.id, "videos": [body["matches"][0]["videos"][0]]}],
            body["matches"],
        )
        self.assertEqual(linked.id, body["matches"][0]["videos"][0]["id"])
        self.assertEqual([ceremony.id], [v["id"] for v in body["more"]])
        self.assertEqual(
            [
                "https://i.ytimg.com/vi/aaaaaaaaaaa/mqdefault.jpg",
                "https://i.ytimg.com/vi/bbbbbbbbbbb/mqdefault.jpg",
                "https://i.ytimg.com/vi/ccccccccccc/mqdefault.jpg",
            ],
            [
                body["live"][0]["thumbnail_url"],
                body["matches"][0]["videos"][0]["thumbnail_url"],
                body["more"][0]["thumbnail_url"],
            ],
        )

    def test_live_stream_moved_away_leaves_live_now(self) -> None:
        other = create_tournament(create_event("Other Open"))
        theirs = Match.objects.create(
            tournament=other, sequence_number=1, placeholder_seed_1=1, placeholder_seed_2=2
        )
        moved = self.video("aaaaaaaaaaa", status="live")
        VideoLink.objects.create(video=moved, match=theirs, source="director")
        loose = self.video("bbbbbbbbbbb", status="live")
        for tournament, expected in ((self.tournament, [loose.id]), (other, [moved.id])):
            slug = tournament.event.slug
            body = self.client.get(f"/api/tournament/slug/{slug}/videos").json()
            self.assertEqual(expected, [v["id"] for v in body["live"]], slug)

    def test_matches_query_count(self) -> None:
        def count() -> int:
            with CaptureQueriesContext(connection) as queries:
                self.matches()
            return len(queries)

        self.link(self.video("aaaaaaaaaaa"))
        one = count()
        for i in "bc":
            self.link(self.video(i * 11))
        self.assertEqual(one, count())

    def test_unknown_slug(self) -> None:
        response = self.client.get("/api/tournament/slug/nope/videos")
        self.assertEqual(400, response.status_code)
        self.assertEqual("Tournament does not exist", response.json()["message"])
