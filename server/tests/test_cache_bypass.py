"""Writes that skip the save signals refresh the pages they change precisely, not by epoch."""

import datetime
from collections.abc import Callable
from typing import Any
from unittest.mock import patch

from django.contrib.auth.models import Group
from django.core.management import call_command

from server.cache import store
from server.core.models import Team
from server.tests.base import make_account, not_none
from server.tests.test_cache_store import CacheTestCase
from server.tests.test_eligibility import make_series
from server.tournament.models import (
    Event,
    MatchEvent,
    Pool,
    Registration,
    Tournament,
    TournamentField,
)
from server.tournament.rules import FORMAT_BLOCK_END, FORMAT_BLOCK_START
from server.utils import today


def epoch_bumps() -> float:
    return sum(
        s.value for m in store.EPOCH_BUMPS.collect() for s in m.samples if s.name.endswith("_total")
    )


class BypassTestCase(CacheTestCase):
    def epoch_delta(self, fn: Callable[[], Any]) -> float:
        before = epoch_bumps()
        with self.captureOnCommitCallbacks(execute=True):
            fn()
        return epoch_bumps() - before

    def settle(self, fn: Callable[[], Any]) -> None:
        """A setup write, committed so its pending epoch marker can't hide the write under test."""
        with self.captureOnCommitCallbacks(execute=True):
            fn()

    def warm(self, url: str) -> str:
        self.client.get(url)
        self.assertEqual(0, self.get_counting(url)[1])
        return url

    def assert_precise(self, fn: Callable[[], Any], *urls: str) -> None:
        warmed = [self.warm(u) for u in urls]
        self.assertEqual(0, self.epoch_delta(fn))
        for url in warmed:
            self.assertGreater(self.get_counting(url)[1], 0, url)


class TestBypassWrites(BypassTestCase):
    def test_listing_a_draft_tournament_refreshes_the_lists(self) -> None:
        def draft() -> None:
            Tournament.objects.filter(pk=self.tournament.pk).update(status=Tournament.Status.DRAFT)
            Event.objects.filter(pk=self.event.pk).update(
                team_registration_start_date=today() - datetime.timedelta(days=1)
            )

        self.settle(draft)
        self.assert_precise(
            lambda: call_command("open_or_close_tournament_registrations"),
            self.pages["all"],
            self.pages["query id"],
        )
        self.tournament.refresh_from_db()
        self.assertEqual(Tournament.Status.SCHEDULING, self.tournament.status)

    def test_deleting_a_field_refreshes_precisely(self) -> None:
        field = TournamentField.objects.get(match=self.match)
        self.assert_precise(field.delete, self.pages["id"], self.pages["match"])

    def test_deleting_a_tournament_refreshes_precisely(self) -> None:
        self.settle(lambda: self.tournament.teams.add(self.team_1))
        self.assert_precise(self.tournament.delete, self.pages["all"])

    def test_deleting_a_registration_refreshes_precisely(self) -> None:
        registration = Registration.objects.create(
            event=self.event, team=self.team_1, player=self.make_player()
        )
        self.settle(lambda: None)
        self.assert_precise(registration.delete, self.pages["roster"])


class TestPlayersOfAnEvent(BypassTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.event_row = MatchEvent.objects.create(
            stats=self.match.stats, team=self.team_1, started_on="OF", type="SC"
        )
        self.player = self.make_player()
        self.stats_page = f"/api/match/{self.match.id}/stats"

    def test_adding_players_refreshes_precisely(self) -> None:
        self.assert_precise(lambda: self.event_row.players.add(self.player), self.stats_page)

    def test_removing_players_refreshes_precisely(self) -> None:
        self.settle(lambda: self.event_row.players.add(self.player))
        self.assert_precise(lambda: self.event_row.players.remove(self.player), self.stats_page)

    def test_clearing_players_refreshes_precisely(self) -> None:
        self.settle(lambda: self.event_row.players.add(self.player))
        self.assert_precise(self.event_row.players.clear, self.stats_page)

    def test_adding_from_the_player_side_refreshes_precisely(self) -> None:
        self.assert_precise(
            lambda: self.player.match_events_played.add(self.event_row), self.stats_page
        )

    def test_clearing_from_the_player_side_refreshes_precisely(self) -> None:
        self.settle(lambda: self.event_row.players.add(self.player))
        self.assert_precise(self.player.match_events_played.clear, self.stats_page)


class TestDeletingEvents(BypassTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.event_row = MatchEvent.objects.create(
            stats=self.match.stats, team=self.team_1, started_on="OF", type="SC"
        )
        self.bare = MatchEvent.objects.create(
            stats=self.match.stats, team=self.team_1, started_on="OF", type="SC"
        )
        self.settle(lambda: self.event_row.players.add(self.make_player()))

    def test_deleting_an_event_with_players_refreshes_precisely(self) -> None:
        self.assert_precise(self.event_row.delete, self.pages["match"])

    def test_deleting_an_event_without_players_refreshes_precisely(self) -> None:
        self.assert_precise(self.bare.delete, self.pages["match"])

    def test_deleting_a_match_with_events_refreshes_precisely(self) -> None:
        self.assert_precise(self.match.delete, self.pages["id"])

    def test_deleting_a_tournament_with_events_refreshes_precisely(self) -> None:
        self.assert_precise(self.tournament.delete, self.pages["id"], self.pages["all"])


class TestUnreadManyToMany(BypassTestCase):
    def test_links_no_cached_page_shows_stay_off_the_epoch(self) -> None:
        user = self.make_player().user
        account = make_account()
        series = make_series(self.season)
        self.settle(lambda: None)
        writes = [
            lambda: self.tournament.directors.add(user),
            lambda: self.tournament.volunteers.add(user),
            lambda: self.team_1.admins.add(user),
            lambda: account.viewers.add(user),
            lambda: series.teams.add(self.team_1),
            lambda: user.groups.add(Group.objects.create(name="g")),
        ]
        for write in writes:
            self.assertEqual(0, self.epoch_delta(write))


class TestReceiverWrites(BypassTestCase):
    def test_a_rename_refreshes_precisely(self) -> None:
        player = self.make_player()
        self.assert_precise(
            lambda: type(player.user).objects.get(pk=player.user_id).save(),
        )
        user = player.user
        user.first_name = "Renamed"
        self.assertEqual(0, self.epoch_delta(user.save))

    def test_a_stage_change_rewrites_the_rules_precisely(self) -> None:
        self.settle(
            lambda: Tournament.objects.filter(pk=self.tournament.pk).update(
                rules=f"{FORMAT_BLOCK_START}\nold\n{FORMAT_BLOCK_END}"
            )
        )
        self.assert_precise(
            lambda: Pool.objects.create(
                tournament=self.tournament,
                sequence_number=2,
                name="C",
                initial_seeding={},
                results={},
            ),
            self.pages["query id"],
        )

    def test_rostering_a_team_reseeds_precisely(self) -> None:
        self.assert_precise(lambda: self.tournament.teams.add(self.team_2), self.pages["id"])

    def test_a_deleted_player_falls_back_to_the_epoch(self) -> None:
        mvp = not_none(not_none(self.match.spirit_score_team_1).mvp_v2)
        self.assertGreater(self.epoch_delta(mvp.delete), 0)


class TestImportsFallBackToTheEpoch(BypassTestCase):
    def test_the_uc_registrations_import_falls_back_to_the_epoch(self) -> None:
        self.settle(lambda: Event.objects.filter(pk=self.event.pk).update(ultimate_central_id=777))
        person = {
            "id": 9001,
            "email_address": "Fan@Example.com",
            "dominant_hand": "",
            "images": {"200": None},
            "first_name": "Fan",
            "last_name": "Person",
            "slug": "fan-person",
        }
        team = {
            "id": 9002,
            "creator_id": 1,
            "slug": "imported-team",
            "facebook_url": "",
            "images": {"200": None},
            "name": "Imported",
        }
        registration = {
            "id": 9003,
            "Person": person,
            "Team": team,
            "roles": [],
            "person_id": 9001,
            "team_id": 9002,
        }
        with (
            patch.dict("os.environ", {"TOPSCORE_USERNAME": "u", "TOPSCORE_PASSWORD": "p"}),
            patch("server.management.commands.import_uc_registrations.TopScoreClient") as client,
        ):
            client.return_value.get_registrations.return_value = [registration]
            self.assertGreater(
                self.epoch_delta(lambda: call_command("import_uc_registrations", "--all")), 0
            )
        self.assertTrue(Team.objects.filter(slug="imported-team").exists())
