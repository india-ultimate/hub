import importlib
from typing import Any
from unittest.mock import patch

from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import connection

from server.tests.base import create_event, create_tournament
from server.tests.test_cache_store import CacheTestCase
from server.tournament.models import Match
from server.videos.models import Video, VideoLink, YouTubeChannel, youtube_id_from_url


class TestYoutubeIdFromUrl(CacheTestCase):
    def test_youtube_id_from_url(self) -> None:
        for url, expected in {
            "https://www.youtube.com/live/BMbrPfAcYdY?si=bVT_CZP3-tXg0cCu": "BMbrPfAcYdY",
            "https://youtu.be/jGTF90MXBFc": "jGTF90MXBFc",
            "https://www.youtube.com/watch?v=jGTF90MXBFc&t=10": "jGTF90MXBFc",
            "https://www.youtube.com/watch?t=10&v=jGTF90MXBFc": "jGTF90MXBFc",
            "https://www.youtube.com/embed/jGTF90MXBFc": "jGTF90MXBFc",
            "https://www.youtube.com/shorts/jGTF90MXBFc": "jGTF90MXBFc",
            "youtube.com/live/BMbrPfAcYdY": "BMbrPfAcYdY",
            "youtu.be/jGTF90MXBFc": "jGTF90MXBFc",
            "www.youtube.com/watch?v=jGTF90MXBFc": "jGTF90MXBFc",
            "https://vimeo.com/123": None,
            "vimeo.com/123": None,
            "notyoutube.com/live/BMbrPfAcYdY": None,
        }.items():
            self.assertEqual(expected, youtube_id_from_url(url), url)


class TestYouTubeChannel(CacheTestCase):
    def test_channel_id_must_be_a_channel_id(self) -> None:
        with self.assertRaisesRegex(ValidationError, "starts with UC"):
            YouTubeChannel(channel_id="@offseasonultimate", name="Off Season").full_clean()
        india, _ = YouTubeChannel.objects.get_or_create(
            channel_id="UCuzS5hNH7SOHI_a91DqNYFQ", defaults={"name": "India Ultimate"}
        )
        india.full_clean()


class TestCopyVideoUrls(CacheTestCase):
    def test_copy_video_urls(self) -> None:
        other = self.make_match()
        third = self.make_match()
        Match.objects.filter(pk=self.match.pk).update(
            video_url="https://www.youtube.com/live/I1xYWqZycIo"
        )
        Match.objects.filter(pk=other.pk).update(video_url="https://youtu.be/I1xYWqZycIo")
        Match.objects.filter(pk=third.pk).update(video_url=" https://vimeo.com/1 ")
        Match.objects.filter(pk=self.make_match().pk).update(video_url="  ")
        migration: Any = importlib.import_module("server.migrations.0221_copy_video_urls")
        migration.copy_video_urls(apps, None)
        migration.copy_video_urls(apps, None)  # A rerun adds nothing.
        video = Video.objects.get(youtube_id="I1xYWqZycIo")
        self.assertEqual(2, video.links.filter(source="director").count())
        self.assertEqual(self.tournament.id, video.tournament_id)
        self.assertEqual("https://vimeo.com/1", Video.objects.get(youtube_id=None).url)
        self.assertEqual(2, Video.objects.count())
        self.assertTrue(
            YouTubeChannel.objects.filter(channel_id="UCuzS5hNH7SOHI_a91DqNYFQ").exists()
        )


class TestVideoCache(CacheTestCase):
    def test_link_bumps_tournament_cache(self) -> None:
        video = Video.objects.create(youtube_id="aaaaaaaaaaa")
        connection.run_on_commit.clear()
        with (
            patch("server.cache.store.bump") as bump,
            self.captureOnCommitCallbacks(execute=True),
        ):
            VideoLink.objects.create(video=video, match=self.match, source="auto")
        bump.assert_any_call(str(self.tournament.id))

        with (
            patch("server.cache.store.bump") as bump,
            self.captureOnCommitCallbacks(execute=True),
        ):
            video.title = "Final"
            video.save()
        bump.assert_any_call(str(self.tournament.id))  # Through its link.

        loose = Video.objects.create(youtube_id="bbbbbbbbbbb", tournament=self.tournament)
        connection.run_on_commit.clear()
        with (
            patch("server.cache.store.bump") as bump,
            self.captureOnCommitCallbacks(execute=True),
        ):
            loose.save()
        bump.assert_any_call(str(self.tournament.id))

    def test_moving_a_video_bumps_both_tournaments(self) -> None:
        video = Video.objects.create(youtube_id="ccccccccccc", tournament=self.tournament)
        old, other = self.tournament.id, create_tournament(create_event("Other"))
        new = other.id
        connection.run_on_commit.clear()
        with (
            patch("server.cache.store.bump") as bump,
            self.captureOnCommitCallbacks(execute=True),
        ):
            video.tournament = other
            video.save()
        bump.assert_any_call(str(old))
        bump.assert_any_call(str(new))

    def test_empty_text_is_stored_as_null(self) -> None:
        video = Video.objects.create(youtube_id="", url="https://vimeo.com/2")
        video.refresh_from_db()
        self.assertIsNone(video.youtube_id)
