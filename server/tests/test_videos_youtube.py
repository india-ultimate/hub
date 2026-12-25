from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
from django.test import TestCase, override_settings

from server.videos import youtube

KEY = "SECRETKEY123"


def client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


@override_settings(YOUTUBE_API_KEY=KEY)
class YouTubeTests(TestCase):
    def test_upload_ids_pages(self) -> None:
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            first = "pageToken" not in request.url.params
            body: dict[str, Any] = {
                "items": [{"contentDetails": {"videoId": "a" if first else "b"}}]
            }
            if first:
                body["nextPageToken"] = "T"
            return httpx.Response(200, json=body)

        self.assertEqual(
            youtube.upload_ids("UCabc", pages=None, client=client(handler)), ["a", "b"]
        )
        self.assertEqual(requests[0].url.params["playlistId"], "UUabc")
        self.assertEqual(requests[0].url.params["maxResults"], "50")
        requests.clear()
        self.assertEqual(youtube.upload_ids("UCabc", pages=1, client=client(handler)), ["a"])
        self.assertEqual(len(requests), 1)

    def test_videos_parses_live_details(self) -> None:
        item = {
            "id": "jGTF90MXBFc",
            "snippet": {
                "title": "Final",
                "channelId": "UCx",
                "liveBroadcastContent": "none",
                "publishedAt": "2026-12-06T08:00:00Z",
            },
            "contentDetails": {"duration": "PT1H23M26S"},
            "liveStreamingDetails": {
                "actualStartTime": "2026-12-06T09:52:10Z",
                "actualEndTime": "2026-12-06T11:15:36Z",
            },
            "status": {"privacyStatus": "public"},
        }

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"items": [item]})

        (v,) = youtube.videos(["jGTF90MXBFc"], client=client(handler))
        self.assertEqual(v.status, "completed")
        self.assertEqual(v.duration_s, 5006)
        self.assertEqual(v.actual_start, datetime(2026, 12, 6, 9, 52, 10, tzinfo=UTC))
        self.assertFalse(v.private)
        self.assertEqual((v.title, v.channel_id), ("Final", "UCx"))

    def test_videos_status_variants(self) -> None:
        def item(
            i: str, live: str, details: dict[str, str], privacy: str = "public"
        ) -> dict[str, Any]:
            return {
                "id": i,
                "snippet": {"title": i, "channelId": "c", "liveBroadcastContent": live},
                "contentDetails": {"duration": "P0D"},
                "liveStreamingDetails": details,
                "status": {"privacyStatus": privacy},
            }

        items = [
            item("up", "upcoming", {"scheduledStartTime": "2026-12-06T09:00:00Z"}),
            item("lv", "live", {"actualStartTime": "2026-12-06T09:00:00Z"}),
            item("vd", "none", {}, "unlisted"),
        ]

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"items": items})

        got = {v.youtube_id: v for v in youtube.videos(["up", "lv", "vd"], client=client(handler))}
        self.assertEqual(got["up"].status, "upcoming")
        self.assertEqual(got["up"].scheduled_start, datetime(2026, 12, 6, 9, tzinfo=UTC))
        self.assertEqual(got["lv"].status, "live")
        self.assertEqual(got["vd"].status, "video")
        self.assertFalse(got["vd"].private)  # unlisted stays
        self.assertIsNone(got["vd"].duration_s)

    def test_videos_batches_by_50(self) -> None:
        calls: list[list[str]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(request.url.params["id"].split(","))
            return httpx.Response(200, json={"items": []})

        self.assertEqual(youtube.videos([str(i) for i in range(120)], client=client(handler)), [])
        self.assertEqual([len(c) for c in calls], [50, 50, 20])

    def test_error_hides_key(self) -> None:
        body = {"error": {"message": "quotaExceeded: over quota"}}

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(403, json=body)

        with self.assertRaises(youtube.YouTubeError) as cm:
            youtube.videos(["a"], client=client(handler))
        self.assertIn("quotaExceeded", str(cm.exception))
        self.assertIn("403", str(cm.exception))
        self.assertNotIn(KEY, str(cm.exception))

    def test_network_and_json_errors(self) -> None:
        def boom(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError(f"failed {request.url}")

        with self.assertRaises(youtube.YouTubeError) as cm:
            youtube.videos(["a"], client=client(boom))
        self.assertNotIn(KEY, str(cm.exception))

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, content=b"not json")

        with self.assertRaises(youtube.YouTubeError):
            youtube.videos(["a"], client=client(handler))

    def test_key_is_a_header_not_in_the_url(self) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, json={"items": []})

        youtube.upload_ids("UCabc", client=client(handler))
        youtube.videos(["a"], client=client(handler))
        self.assertEqual(len(seen), 2)
        for request in seen:
            self.assertEqual(request.headers["X-Goog-Api-Key"], KEY)
            self.assertNotIn(KEY, str(request.url))

    def test_duration_with_days(self) -> None:
        self.assertEqual(youtube._duration("P1DT2H3M"), 93780)
        self.assertEqual(youtube._duration("PT1H23M26S"), 5006)
        self.assertIsNone(youtube._duration("P0D"))

    def test_malformed_responses_raise_youtube_error(self) -> None:
        bad_video = {"items": [{"id": "a", "snippet": {"publishedAt": "garbage"}}]}

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=bad_video)

        with self.assertRaises(youtube.YouTubeError) as cm:
            youtube.videos(["a"], client=client(handler))
        self.assertIn("unexpected response", str(cm.exception))

        def items(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"items": [{}, {"contentDetails": {"videoId": "x"}}]})

        self.assertEqual(youtube.upload_ids("UCabc", client=client(items)), ["x"])

        def odd_error(request: httpx.Request) -> httpx.Response:
            return httpx.Response(500, json={"error": "boom"})

        with self.assertRaises(youtube.YouTubeError):
            youtube.videos(["a"], client=client(odd_error))
