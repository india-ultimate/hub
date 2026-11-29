"""The public player profile in the cache."""

import datetime
from typing import Any
from unittest.mock import patch

from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import resolve

from server.cache import routes, store
from server.national_teams.models import InternationalEvent, Squad, SquadMember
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
        connection.run_on_commit.clear()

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

    def test_an_unknown_player_slug_page_is_not_cached(self) -> None:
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


class TestCacheProfileWithoutTournaments(CacheTestCase):
    def test_a_displayed_change_refreshes_the_profile_of_a_player_in_no_tournament(self) -> None:
        player = self.make_player()
        url = f"/api/player-profile/{player.slug}"
        self.assertEqual("", self.client.get(url).json()["match_up"])
        with self.captureOnCommitCallbacks(execute=True):
            player.match_up = "F"
            player.save()
        self.assertEqual("F", self.client.get(url).json()["match_up"])


class TestCacheProfileSquads(CacheTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.player = self.make_player()
        self.other = self.make_player()
        self.bystander = self.make_player()
        self.international = InternationalEvent.objects.create(
            name="WUCC 2026",
            slug="wucc-2026",
            start_date=datetime.date(2026, 8, 1),
            surface="Grass",
        )
        self.squad = Squad.objects.create(
            event=self.international, division=Squad.Division.OPEN, age=Squad.Age.OPEN
        )
        connection.run_on_commit.clear()

    def url(self, player: Any) -> str:
        return f"/api/player-profile/{player.slug}"

    def india(self, player: Any) -> Any:
        response = self.client.get(self.url(player))
        self.assertEqual(200, response.status_code)
        return response.json()["represented_india"]

    def version(self, player: Any) -> Any:
        return (store.versions([f"p{player.pk}"]) or {})[f"p{player.pk}"]

    def link(self, player: Any) -> SquadMember:
        with self.captureOnCommitCallbacks(execute=True):
            return SquadMember.objects.create(
                squad=self.squad, name="Member", player=player, status=SquadMember.Status.LINKED
            )

    def test_linking_a_member_shows_it_on_the_profile(self) -> None:
        self.assertIsNone(self.india(self.player))
        self.link(self.player)
        self.assertEqual("WUCC 2026", self.india(self.player)["label"].split(" \u00b7 ")[1])

    def test_unlinking_a_member_refreshes_the_profile(self) -> None:
        member = self.link(self.player)
        self.assertIsNotNone(self.india(self.player))
        member.player = None
        with self.captureOnCommitCallbacks(execute=True):
            member.save()
        self.assertIsNone(self.india(self.player))

    def test_moving_a_member_refreshes_both_profiles(self) -> None:
        member = self.link(self.player)
        self.assertIsNotNone(self.india(self.player))
        self.assertIsNone(self.india(self.other))
        member = SquadMember.objects.get(pk=member.pk)
        member.player = self.other
        with self.captureOnCommitCallbacks(execute=True):
            member.save()
        self.assertIsNone(self.india(self.player))
        self.assertIsNotNone(self.india(self.other))

    def test_deleting_a_member_refreshes_the_profile(self) -> None:
        member = self.link(self.player)
        self.assertIsNotNone(self.india(self.player))
        with self.captureOnCommitCallbacks(execute=True):
            member.delete()
        self.assertIsNone(self.india(self.player))

    def test_a_squad_change_refreshes_a_linked_profile(self) -> None:
        self.link(self.player)
        self.india(self.player)
        self.squad.slug = "renamed"
        self.squad.division = Squad.Division.WOMENS
        with self.captureOnCommitCallbacks(execute=True):
            self.squad.save()
        self.assertEqual("renamed", self.india(self.player)["squad_slug"])
        self.assertIn("Women's", self.india(self.player)["label"])

    def test_an_international_event_rename_refreshes_a_linked_profile(self) -> None:
        self.link(self.player)
        self.india(self.player)
        self.international.name = "WUCC 2026 Final"
        with self.captureOnCommitCallbacks(execute=True):
            self.international.save()
        self.assertIn("WUCC 2026 Final", self.india(self.player)["label"])

    def test_deleting_the_international_event_refreshes_a_linked_profile(self) -> None:
        self.link(self.player)
        self.assertIsNotNone(self.india(self.player))
        with (
            patch("server.cache.store.bump_epoch") as epoch,
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.international.delete()
        epoch.assert_not_called()
        self.assertIsNone(self.india(self.player))

    def test_deleting_a_squad_refreshes_a_linked_profile(self) -> None:
        self.link(self.player)
        self.assertIsNotNone(self.india(self.player))
        with (
            patch("server.cache.store.bump_epoch") as epoch,
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.squad.delete()
        epoch.assert_not_called()
        self.assertIsNone(self.india(self.player))

    def test_the_bumps_are_precise(self) -> None:
        member = self.link(self.player)
        before = self.version(self.bystander), self.version(self.other)
        self.squad.placing = 3
        self.international.name = "Renamed"
        with (
            patch("server.cache.store.bump_epoch") as epoch,
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.squad.save()
            self.international.save()
            member.save()
            self.international.delete()
        epoch.assert_not_called()
        self.assertEqual(before, (self.version(self.bystander), self.version(self.other)))
        self.assertNotEqual(0, self.version(self.player))

    def test_a_member_that_stops_counting_refreshes_the_profile(self) -> None:
        for field, value in (
            ("status", SquadMember.Status.CONFIRM),
            ("role", SquadMember.Role.COACH),
        ):
            with self.subTest(field):
                member = self.link(self.player)
                self.assertIsNotNone(self.india(self.player))
                setattr(member, field, value)
                with self.captureOnCommitCallbacks(execute=True):
                    member.save()
                self.assertIsNone(self.india(self.player))
                member.delete()

    def test_a_member_with_no_player_bumps_nothing_and_stays_covered(self) -> None:
        with (
            patch("server.cache.store.bump_epoch") as epoch,
            self.captureOnCommitCallbacks(execute=True),
        ):
            member = SquadMember.objects.create(squad=self.squad, name="Nobody")
            member.name = "Someone"
            member.save()
            member.delete()
        epoch.assert_not_called()
        self.assertEqual(0, self.version(self.player))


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
