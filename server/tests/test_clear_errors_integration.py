"""People see the server's own reason when Hub refuses or fails."""

import datetime
from contextlib import ExitStack
from http import HTTPStatus

import pytest
from django.test import Client
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.tests import test_ui
from server.tests.base import create_pool
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament.models import Match, Tournament
from server.utils import today

NAMES = ["Alpha", "Bravo", "Charlie", "Delta"]
DAY = datetime.timedelta(days=1)
REFUSED = "Only tournament volunteers can start stats. Ask a tournament director to add you as a volunteer."


@pytest.mark.django_db(transaction=True)
class TestClearErrorsIntegration(BaseCase):
    sign_in_as = test_ui.TestIntegration.sign_in_as
    slow_requests = test_ui.TestIntegration.slow_requests

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def live_tournament(self) -> Tournament:
        """Day 1 of a tournament whose pool A matches are scheduled, teams set."""
        tournament = Tournament.objects.create(
            event=open_event(
                title="Nationals", type="OPN", start_date=today(), end_date=today() + 2 * DAY
            ),
            status=Tournament.Status.SCHEDULING,
        )
        teams = [Team.objects.create(name=name) for name in NAMES]
        tournament.teams.set(teams)
        tournament.initial_seeding = {str(i + 1): t.id for i, t in enumerate(teams)}
        tournament.current_seeding = tournament.initial_seeding
        tournament.save()
        self.staff = User.objects.create_user(
            "staff@example.com", "staff@example.com", "pw", is_staff=True
        )
        api = Client()
        api.force_login(self.staff)
        create_pool("A", tournament, [1, 2, 3, 4])
        response = api.post(f"/api/tournament/start/{tournament.id}")
        self.assertEqual(response.status_code, HTTPStatus.OK, response.content)
        Match.objects.filter(tournament=tournament).update(status=Match.Status.SCHEDULED)
        return tournament

    def test_staff_who_is_not_a_volunteer_sees_why_stats_wont_start(self) -> None:
        tournament = self.live_tournament()
        self.sign_in_as(self.staff)
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/schedule")
        self.click('button:contains("Start Stats")')
        offense = 'dialog[open] select[name="initial_possession_team_id"]'
        self.select_option_by_text(offense, "Alpha")
        self.execute_script(
            f"document.querySelector('{offense}').dispatchEvent(new Event('input', {{bubbles: true}}))"
        )
        self.click('dialog[open] button:contains("Submit")')

        self.wait_for_text(REFUSED, '[role="alert"]')
        self.assert_element_absent('[role="alert"] a:contains("Sign in")')
        self.assert_text_not_visible("Oops")
        self.assert_text_not_visible("Error:")

    def test_a_refused_stats_button_says_why(self) -> None:
        tournament = self.live_tournament()
        match = Match.objects.filter(tournament=tournament).earliest("id")
        tournament.volunteers.add(self.staff)
        api = Client()
        api.force_login(self.staff)
        response = api.post(
            f"/api/match/{match.id}/stats",
            data={"initial_possession_team_id": match.team_1_id},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, HTTPStatus.OK, response.content)
        tournament.volunteers.remove(self.staff)

        self.sign_in_as(self.staff)
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/match/{match.id}/edit-stats-min")
        self.click('button:contains("Half Time")')

        self.wait_for_text(
            "Only tournament volunteers can record stats. Ask a tournament director to add you as a volunteer.",
            '[role="alert"]',
        )

    def test_a_page_that_fails_to_load_offers_retry(self) -> None:
        tournament = self.live_tournament()
        self.slow_requests("/api/tournament", 0, status=500)
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}")

        self.wait_for_text("Couldn't load this tournament")
        self.assert_text("Something went wrong on Hub's side (error 500).")
        self.assert_element('button:contains("Try again")')
        self.assert_text_not_visible("could not be fetched")

    def test_a_failed_refresh_keeps_the_page(self) -> None:
        tournament = self.live_tournament()
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}")
        self.wait_for_text("Nationals", "h1")
        self.execute_script("""
            const original = window.fetch.bind(window);
            window.fetch = (input, init) =>
              String(input).startsWith("/api/tournament?")
                ? Promise.resolve(new Response(
                    JSON.stringify({message: "Something went wrong on Hub's side."}),
                    {status: 500, headers: {"Content-Type": "application/json"}}))
                : original(input, init);
            window.__queryClient.invalidateQueries({queryKey: ["tournaments"]});
            """)
        self.sleep(1.5)
        self.assert_text("Nationals", "h1")
        self.assert_text_not_visible("Couldn't load this tournament")
        self.assert_text_not_visible("could not be fetched")

    def test_stats_that_fail_to_load_offer_retry(self) -> None:
        tournament = self.live_tournament()
        match = Match.objects.filter(tournament=tournament).earliest("id")
        tournament.volunteers.add(self.staff)
        self.sign_in_as(self.staff)
        self.slow_requests(f"/api/match/{match.id}/stats", 0, status=500)
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/match/{match.id}/edit-stats-min")

        self.wait_for_text("Something went wrong on Hub's side (error 500).", '[role="alert"]')
        self.assert_element('[role="alert"] button:contains("Try again")')

    def test_public_stats_that_fail_to_load_offer_retry(self) -> None:
        tournament = self.live_tournament()
        match = Match.objects.filter(tournament=tournament).earliest("id")
        self.slow_requests(f"/api/match/{match.id}/stats", 0, status=500)
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/match/{match.id}/live")

        self.wait_for_text("Something went wrong on Hub's side (error 500).", '[role="alert"]')
        self.assert_element('[role="alert"] button:contains("Try again")')

    def test_try_again_shows_it_is_trying(self) -> None:
        tournament = self.live_tournament()
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/standings")
        self.wait_for_text("Pool A", "h2")
        self.execute_script("""
            const original = window.fetch.bind(window);
            window.fetch = (input, init) =>
              String(input).startsWith("/api/tournament/pools?")
                ? new Promise(resolve => setTimeout(() => resolve(new Response(null, {status: 500})), 1500))
                : original(input, init);
            window.__queryClient.invalidateQueries({queryKey: ["pools"]});
            """)
        self.wait_for_text(
            "Couldn't refresh the standings. Showing the last ones Hub had.", '[role="alert"]'
        )

        self.click('[role="alert"] button:contains("Try again")')
        busy = '[role="alert"] button[aria-disabled="true"]'
        self.assert_text("Trying…", busy)
        self.wait_for_element_absent(busy)
        self.assert_text("Try again", '[role="alert"] button')
        focused = self.execute_script("return document.activeElement.textContent")
        self.assertEqual("Try again", focused)
