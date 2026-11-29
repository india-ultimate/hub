"""The public player profile in the cache."""

from typing import Any
from unittest.mock import patch

from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import resolve

from server.cache import routes, store
from server.tests.base import create_event
from server.tests.test_cache_store import CacheTestCase
from server.tests.test_tournament_api_perf import TournamentApiTestCase
from server.tournament.models import MatchEvent, Registration, Tournament


class TestCacheProfile(CacheTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.tournament.status = Tournament.Status.COMPLETED
        self.tournament.save()
        self.player = self.make_player()
        Registration.objects.create(
            event=self.event, team=self.team_1, player=self.player, points=5
        )
        self.url = f"/api/player-profile/{self.player.slug}"

    def profile(self) -> dict[str, Any]:
        response = self.client.get(self.url)
        self.assertEqual(200, response.status_code)
        return response.json()

    def score(self) -> None:
        MatchEvent.objects.create(
            stats=self.match.stats,
            team=self.team_1,
            started_on=MatchEvent.Mode.OFFENSE,
            type=MatchEvent.EventType.SCORE,
            scored_by=self.player,
        )

    def test_a_second_profile_get_is_free(self) -> None:
        first = self.client.get(self.url)
        self.assertEqual(200, first.status_code)
        self.assertEqual(0, self.count_queries(self.url))
        self.assertEqual(first.content, self.client.get(self.url).content)

    def test_a_score_in_their_tournament_refreshes_the_profile(self) -> None:
        before = self.profile()["tournaments"][0]["stats"]["goals"]
        with self.captureOnCommitCallbacks(execute=True):
            self.score()
        self.assertEqual(before + 1, self.profile()["tournaments"][0]["stats"]["goals"])

    def test_publishing_a_draft_refreshes_the_profile(self) -> None:
        self.tournament.status = Tournament.Status.DRAFT
        self.tournament.save()
        self.assertEqual([], self.profile()["tournaments"])
        self.tournament.status = Tournament.Status.SCHEDULING
        with self.captureOnCommitCallbacks(execute=True):
            self.tournament.save()
        self.assertEqual(1, len(self.profile()["tournaments"]))

    def test_a_new_registration_refreshes_the_profile(self) -> None:
        self.assertEqual(1, len(self.profile()["tournaments"]))
        event = create_event("Other")
        Tournament.objects.create(event=event, status=Tournament.Status.COMPLETED)
        with self.captureOnCommitCallbacks(execute=True):
            Registration.objects.create(event=event, team=self.team_2, player=self.player)
        self.assertEqual(2, len(self.profile()["tournaments"]))

    def test_a_tournament_made_for_a_registered_event_refreshes_the_profile(self) -> None:
        event = create_event("Later")
        Registration.objects.create(event=event, team=self.team_2, player=self.player)
        self.assertEqual(1, len(self.profile()["tournaments"]))
        with self.captureOnCommitCallbacks(execute=True):
            made = Tournament.objects.create(event=event, status=Tournament.Status.COMPLETED)
        self.assertEqual(2, len(self.profile()["tournaments"]))
        with self.captureOnCommitCallbacks(execute=True):
            made.delete()
        self.assertEqual(1, len(self.profile()["tournaments"]))

    def test_a_tournament_moved_to_another_event_refreshes_both_profiles(self) -> None:
        event = create_event("Moved to")
        Registration.objects.create(event=event, team=self.team_2, player=self.player)
        with self.captureOnCommitCallbacks(execute=True):
            other = Tournament.objects.create(event=create_event("Spare"))
        self.assertEqual(1, len(self.profile()["tournaments"]))
        other = Tournament.objects.get(pk=other.pk)
        other.status = Tournament.Status.COMPLETED
        other.event = event
        with self.captureOnCommitCallbacks(execute=True):
            other.save()
        self.assertEqual(2, len(self.profile()["tournaments"]))

    def test_a_tournament_save_survives_a_cache_that_raises(self) -> None:
        event = create_event("Moved to")
        Registration.objects.create(event=event, team=self.team_2, player=self.player)
        other = Tournament.objects.create(event=create_event("Spare"))
        other = Tournament.objects.get(pk=other.pk)
        other.event = event
        with (
            patch("server.cache.store.bump", side_effect=RuntimeError),
            patch("server.cache.store.bump_epoch", side_effect=RuntimeError),
            self.assertLogs("server.cache", "WARNING"),
        ):
            other.save()

    def test_a_save_that_keeps_the_event_makes_no_extra_query(self) -> None:
        tournament = Tournament.objects.get(pk=self.tournament.pk)
        with CaptureQueriesContext(connection) as plain:
            tournament.save()
        self.assertFalse([q for q in plain.captured_queries if "server_registration" in q["sql"]])

    def test_a_changed_tournament_version_alone_refreshes_the_profile(self) -> None:
        first = self.client.get(self.url)
        with self.captureOnCommitCallbacks(execute=True):
            store.bump(str(self.tournament.id))
        self.assertGreater(self.count_queries(self.url), 0)
        self.assertEqual(first.content, self.client.get(self.url).content)
        self.assertEqual(0, self.count_queries(self.url))

    def test_an_unknown_slug_is_not_cached(self) -> None:
        for _ in range(2):
            status, queries = self.get_counting("/api/player-profile/nobody")
            self.assertEqual(404, status)
            self.assertGreater(queries, 0)
        self.assertEqual([], self.page_keys())

    def test_the_route_string_matches(self) -> None:
        self.assertIn(resolve("/api/player-profile/x").route, routes.ROUTES)

    def test_the_entry_records_the_tournament_versions(self) -> None:
        self.client.get(self.url)
        scope = f"p{self.player.pk}"
        stored = store.get_page(scope, store.stamp(scope) or "", self.url)
        self.assertEqual({str(self.tournament.id): 0}, (stored or ("", "", {}))[2])


@override_settings(
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": "redis://127.0.0.1:1/0",
            "OPTIONS": {"socket_connect_timeout": 0.1, "socket_timeout": 0.2},
        }
    }
)
class TestProfileRedisDown(TournamentApiTestCase):
    def test_profile_survives_redis_down(self) -> None:
        store.reset()
        self.addCleanup(store.reset)
        player = self.make_player()
        with self.assertLogs("server.cache", "WARNING"):
            response = self.client.get(f"/api/player-profile/{player.slug}")
        self.assertEqual(200, response.status_code)
