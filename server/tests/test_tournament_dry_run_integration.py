"""Staff test the whole schedule from the manager before the tournament starts."""

import datetime
from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.tests import test_ui
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament.models import Match, Tournament, TournamentField
from server.tournament.utils import build_bracket, build_pool, parse_match_time


@pytest.mark.django_db(transaction=True)
class TestTournamentDryRunIntegration(BaseCase):
    sign_in_as = test_ui.TestIntegration.sign_in_as

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def build(self) -> Tournament:
        event = open_event(title="Regionals", type="OPN")
        event.start_date, event.end_date = datetime.date(2027, 2, 6), datetime.date(2027, 2, 7)
        event.save()
        tournament = Tournament.objects.create(event=event, status=Tournament.Status.SCHEDULING)
        teams = [Team.objects.create(name=name) for name in ("Alpha", "Bravo", "Charlie", "Delta")]
        tournament.teams.set(teams)
        tournament.initial_seeding = {str(i + 1): team.id for i, team in enumerate(teams)}
        tournament.save()
        field = TournamentField.objects.create(name="Field 1", tournament=tournament)
        build_pool(tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4])
        build_bracket(tournament, name="1-4", sequence_number=1)
        start = {
            "pool": parse_match_time("2027-02-06T07:00"),
            "bracket": parse_match_time("2027-02-07T09:00"),
        }
        for stage in ("pool", "bracket"):
            games = Match.objects.filter(tournament=tournament, **{f"{stage}__isnull": False})
            for i, game in enumerate(games.order_by("sequence_number", "id")):
                game.time = start[stage] + datetime.timedelta(hours=i)
                game.field = field
                game.duration_mins = 45
                game.save()
        return tournament

    def open_manager(self) -> None:
        staff = User.objects.create_user(
            "staff@example.com", "staff@example.com", "pw", is_staff=True
        )
        self.sign_in_as(staff)
        self.open(f"{APP_URL}/tournament-manager")
        self.select_option_by_text("select#tournaments", "Regionals")
        self.wait_for_text("Test the whole schedule")

    def test_a_schedule_that_works_says_so_and_nothing_is_saved(self) -> None:
        tournament = self.build()
        self.open_manager()
        width = "return document.getElementById('dry-run').getBoundingClientRect().width"
        idle = self.execute_script(width)
        self.click("#dry-run")
        self.wait_for_attribute("#dry-run", "aria-disabled", "true")
        # The busy label fits in the button's own space, so nothing shifts while it runs.
        self.assertLessEqual(self.execute_script(width), idle + 0.5)
        self.wait_for_text("All 8 runs finished", "#dry-run-result", timeout=60)
        # Only a short sentence is announced; the busy flag sits on the results.
        self.assertTrue(
            self.get_attribute("#dry-run-status", "textContent").startswith("All 8 runs finished")
        )
        self.assertEqual(self.get_attribute("#dry-run-status", "role"), "status")
        self.assertIsNone(self.get_attribute("#dry-run", "aria-busy", hard_fail=False))
        self.assertEqual(self.get_attribute("#dry-run-result", "aria-busy"), "false")
        self.assertIsNone(self.get_attribute("#dry-run-result", "role", hard_fail=False))
        self.assert_exact_text("Run the test again", "#dry-run")
        # The button is held, not disabled, while it runs, so keyboard focus stays on it.
        self.assertEqual(self.execute_script("return document.activeElement.id"), "dry-run")
        tournament.refresh_from_db()
        self.assertEqual(tournament.status, Tournament.Status.SCHEDULING)
        self.assertFalse(Match.objects.filter(status=Match.Status.COMPLETED).exists())

    def test_a_final_before_its_semis_is_listed(self) -> None:
        tournament = self.build()
        final = Match.objects.filter(tournament=tournament, bracket__isnull=False).order_by(
            "-sequence_number", "id"
        )[0]
        final.time = parse_match_time("2027-02-07T08:00")
        final.save()
        self.open_manager()
        self.click("#dry-run")
        self.wait_for_text("decide its teams are not over yet", "#dry-run-result", timeout=60)
        self.assert_text("not over yet. (8 of 8 runs)", "#dry-run-result")
        # It is safe mid-event, so the heading doesn't assume the tournament is ahead.
        self.assert_exact_text("1 problem to fix", "#dry-run-result .font-semibold")
        self.assert_text("08:00", "#dry-run-result")
        self.assertTrue(
            self.get_attribute("#dry-run-status", "textContent").startswith("1 problem to fix")
        )
        # The warnings open from a full-size tap target.
        height = self.execute_script(
            "return document.querySelector('#dry-run-result summary').getBoundingClientRect().height"
        )
        self.assertGreaterEqual(height, 44)

    def test_a_request_that_fails_is_read_out_as_an_alert(self) -> None:
        tournament = self.build()
        self.open_manager()
        Match.objects.filter(tournament=tournament).delete()
        self.click("#dry-run")
        self.wait_for_text("Nothing to play yet", "#dry-run-error", timeout=60)
        self.assertEqual(self.get_attribute("#dry-run-error", "role"), "alert")

    def test_a_lost_connection_is_said_in_plain_words(self) -> None:
        self.build()
        self.open_manager()
        self.execute_script("window.fetch = () => Promise.reject(new TypeError('Failed to fetch'))")
        self.click("#dry-run")
        self.wait_for_text("Hub could not be reached", "#dry-run-error", timeout=30)
        self.assert_text_not_visible("Failed to fetch", "#dry-run-error")

    def test_a_live_tournament_can_be_tested_without_a_warning(self) -> None:
        tournament = self.build()
        tournament.status = Tournament.Status.LIVE
        tournament.save()
        self.open_manager()
        # It plays a copy, so there is nothing to wait for on a live event.
        self.wait_for_text("safe to run while games are on", "#dry-run-heading + p")
        self.assert_element_absent("#dry-run-live")
