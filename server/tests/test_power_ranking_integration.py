"""Power Ranking: the explainer page, live standings and the director's pool form."""

import os
from contextlib import ExitStack

import pytest
from django.test import Client
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.tests import test_ui
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament import utils
from server.tournament.models import Match, Pool, Tournament

SHOTS = os.environ.get("POWER_SHOTS", "")


@pytest.mark.django_db(transaction=True)
class TestPowerRankingIntegration(BaseCase):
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

    def shot(self, name: str) -> None:
        if SHOTS:
            self.driver.save_screenshot(f"{SHOTS}/{name}.png")

    def set_value(self, selector: str, value: str) -> None:
        self.execute_script(
            "const el = document.querySelector(arguments[0]);"
            "const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;"
            "set.call(el, arguments[1]);"
            "el.dispatchEvent(new Event('input', {bubbles: true}));",
            selector,
            value,
        )

    def set_text(self, selector: str, value: str) -> None:
        self.execute_script(
            "const el = document.querySelector(arguments[0]);"
            "const set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;"
            "set.call(el, arguments[1]);"
            "el.dispatchEvent(new Event('input', {bubbles: true}));",
            selector,
            value,
        )

    def rows(self, caption: str) -> int:
        return int(
            self.execute_script(
                "return [...document.querySelectorAll('table')]"
                ".find(t => t.caption?.textContent === arguments[0])?.tBodies[0].rows.length ?? 0",
                caption,
            )
        )

    def beach(self, director: User | None = None) -> Tournament:
        tournament = Tournament.objects.create(
            event=open_event(title="Beach Nationals"), status=Tournament.Status.SCHEDULING
        )
        if director:
            tournament.directors.add(director)
        tournament.teams.set(Team.objects.create(name=f"Beach {i}") for i in range(1, 9))
        tournament.refresh_from_db()
        return tournament

    def test_the_explainer_page_reranks_as_scores_change(self) -> None:
        self.open(f"{APP_URL}/power-ranking")
        self.assert_text("Every point counts.", "h1")
        self.shot("intro-hero-desktop")
        self.scroll_to("#try-it")
        # The default story: Tides (1-2) outrank Comets (2-1) on schedule strength.
        self.assert_text("Tides rank 3, though wins alone would put them 5.", '[role="status"]')
        self.shot("intro-playground-desktop")

        # Turn Sharks' 13-11 win over Owls into a 13-0 rout: Sharks pull further clear.
        self.set_value("#score-0-1", "0")
        self.assert_text("Sharks lead with a rating of +8.70", '[role="status"]')
        self.assert_text("Your own scores now")
        # Out-of-range scores are pulled back in the box as well as in the maths.
        self.set_value("#score-0-0", "305")
        self.assertEqual(self.get_value("#score-0-0"), "30")

        self.click('button:contains("Every point counts")')
        self.assert_text("Owls lead with a rating of +6.47", '[role="status"]')
        self.click('button:contains("Start empty")')
        self.assert_text("No games played yet", '[role="status"]')

        self.scroll_to("#how-it-works")
        self.assert_text("Team B played better, by 2 points of rating.")
        self.assert_text("A is rated 7 points above C")
        self.shot("intro-how-it-works-desktop")
        self.scroll_to("#open-nationals")
        self.shot("intro-open-nationals-desktop")
        self.scroll_to("#questions")
        self.shot("intro-questions-desktop")

    def test_the_explainer_page_fits_a_phone(self) -> None:
        self.set_window_size(390, 844)
        self.open(f"{APP_URL}/power-ranking")
        self.assert_text("Every point counts.", "h1")
        self.shot("intro-hero-phone")
        self.scroll_to("#format")
        self.shot("intro-format-phone")
        self.scroll_to("#try-it")
        self.shot("intro-playground-phone")
        # Headless Chrome keeps the window at least 500px wide, so compare with its own width.
        overflow = self.execute_script(
            "return document.documentElement.scrollWidth - window.innerWidth"
        )
        self.assertLessEqual(overflow, 0)

    def test_standings_hold_the_power_ranking_until_the_last_game(self) -> None:
        tournament = self.beach()
        utils.build_pool(
            tournament,
            name="T",
            sequence_number=1,
            seeding=list(range(1, 9)),
            ranking=Pool.Ranking.POWER,
            fixtures=[(1, 5), (2, 6), (3, 7), (4, 8), (1, 6), (2, 7), (3, 8), (4, 5)],
        )
        utils.start_tournament(tournament)
        api = Client()
        api.force_login(
            User.objects.create_user("s@example.com", "s@example.com", "pw", is_staff=True)
        )
        scores: list[tuple[int, int]] = [
            (13, 5),
            (11, 13),
            (13, 12),
            (9, 13),
            (13, 7),
            (13, 10),
            (8, 13),
            (13, 11),
        ]
        matches = list(Match.objects.filter(tournament=tournament).order_by("id"))

        def play(games: slice) -> None:
            for match, (score_1, score_2) in zip(matches[games], scores[games], strict=True):
                response = api.post(
                    f"/api/match/{match.id}/score",
                    {"team_1_score": score_1, "team_2_score": score_2},
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 200)

        play(slice(0, 5))
        standings = f"{APP_URL}/tournament/{tournament.event.slug}/standings"
        self.open(standings)
        self.assert_text("Power Ranking", "h2")
        self.assert_text("published once all 8 games are in")
        self.assert_text("5 of 8 played")
        self.assert_element_absent('th:contains("Rating")')
        self.shot("standings-power-pending")

        play(slice(5, 8))
        self.open(standings)
        self.assert_element('th:contains("Rating")')
        self.assert_text("Ranked by power rating")
        self.assert_text_not_visible("provisional")
        self.assert_element('a[href="/power-ranking"]')
        self.shot("standings-power-desktop")
        self.set_window_size(390, 844)
        self.shot("standings-power-phone")

    def test_director_creates_a_power_pool_with_suggested_fixtures(self) -> None:
        director = User.objects.create_user("d@example.com", "d@example.com", "pw", is_staff=True)
        tournament = self.beach(director)
        self.sign_in_as(director)
        self.open(f"{APP_URL}/tournament-manager")
        self.select_option_by_text("#tournaments", "Beach Nationals")
        self.type("#pool-name", "T")
        self.type("#seedings-pool", "[1,2,3,4,5,6,7,8]")
        self.select_option_by_value("#pool-ranking", "PWR")
        self.set_value("#pool-games-per-team", "3")
        self.click('button:contains("Suggest fixtures")')
        self.assert_text("12 games by seed. Only these are played.")
        self.scroll_to("#pool-fixtures")
        self.shot("manager-power-pool-form")
        self.click('button:contains("Create Pool")')
        self.assert_text("(power ranking)")
        pool = Pool.objects.get(tournament=tournament)
        self.assertEqual(pool.ranking, Pool.Ranking.POWER)
        self.assertEqual(Match.objects.filter(pool=pool).count(), 12)

    def test_the_simulator_plays_a_test_tournament(self) -> None:
        self.open(f"{APP_URL}/simulations/power-ranking")
        self.assert_text("Power Ranking simulator", "h1")
        self.assertEqual(self.rows("Power ranking of the test run"), 31)
        self.assertEqual(self.rows("Final places of the test run"), 31)
        self.assert_text("Places 25\u201331")
        self.assert_text("25\u201331 cross pool")
        self.shot("simulator-test-run-desktop")

        self.click('summary:contains("Edit any of the 78")')
        self.set_value("#sim-score-0-0", "0")
        self.assert_text("Run 1, 1 score edited", '[role="status"]')
        self.click('button:contains("New draw and scores")')
        self.assert_text("Run 2", '[role="status"]')
        self.assert_text_not_visible("score edited")

        self.set_text("#sim-fixtures", "1 v 40")
        self.assert_text("Number 40 has no team: there are 31.", '[role="alert"]')
        self.click('button:contains("Suggest fixtures")')
        self.assert_element_absent('[role="alert"]')
        self.assertEqual(self.rows("Power ranking of the test run"), 31)

        self.set_window_size(390, 844)
        self.open(f"{APP_URL}/simulations/power-ranking")
        self.shot("simulator-test-run-phone")
        overflow = self.execute_script(
            "return document.documentElement.scrollWidth - window.innerWidth"
        )
        self.assertLessEqual(overflow, 0)

    def test_the_simulator_ranks_real_games_from_the_hub(self) -> None:
        tournament = self.beach()
        utils.build_pool(
            tournament,
            name="T",
            sequence_number=1,
            seeding=list(range(1, 9)),
            ranking=Pool.Ranking.POWER,
            fixtures=[(1, 5), (2, 6), (3, 7), (4, 8), (1, 6), (2, 7), (3, 8), (4, 5)],
        )
        utils.start_tournament(tournament)
        api = Client()
        api.force_login(
            User.objects.create_user("s@example.com", "s@example.com", "pw", is_staff=True)
        )
        matches = list(Match.objects.filter(tournament=tournament).order_by("id"))

        def play(games: list[Match]) -> None:
            for match in games:
                response = api.post(
                    f"/api/match/{match.id}/score",
                    {"team_1_score": 13, "team_2_score": 9},
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 200)

        # Part way through, the power pool's games stay out, as on the standings.
        play(matches[:5])
        self.open(f"{APP_URL}/simulations/power-ranking")
        self.click('button:contains("Check real games")')
        self.select_option_by_text("#real-tournament", "Beach Nationals")
        self.click('button:contains("Load games")')
        self.assert_text("No completed games to load. Left out 5 games", '[role="status"]')

        play(matches[5:])
        self.click('button:contains("Load games")')
        self.assert_text("Loaded 8 completed games.", '[role="status"]')
        self.assert_text("8 games, 8 teams")
        self.assertEqual(self.rows("Power ranking of the games above"), 8)
        self.assert_element_absent('[role="alert"]')
        self.shot("simulator-real-games-desktop")

        self.set_text("#real-games", "Sharks 13-9 Comets\nComets beat Owls")
        self.assert_text('Line 2: "Comets beat Owls" is not a game', '[role="alert"]')
