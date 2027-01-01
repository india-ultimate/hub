"""Power Ranking: the explainer page, live standings and the director's pool form."""

import os
from contextlib import ExitStack

import pytest
from django.test import Client
from selenium.webdriver.common.keys import Keys
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.tests import test_ui
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament import utils
from server.tournament.models import Match, Pool, Tournament

SHOTS = os.environ.get("POWER_SHOTS", "")
TOUR_STEPS = 20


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

    def phone(self, width: int = 390) -> None:
        """A phone width for the open page. Headless Chrome won't size its window
        under 500px, so it emulates the width; Firefox won't either, and has no
        emulation, so there the page is checked at its narrowest window."""
        if self.browser == "firefox":
            self.set_window_size(width, 844)
        else:
            self.driver.execute_cdp_cmd(
                "Emulation.setDeviceMetricsOverride",
                {"width": width, "height": 844, "deviceScaleFactor": 1, "mobile": True},
            )

    def spilled(self) -> int:
        """How many of the tour picture's parts reach past its stage."""
        return int(
            self.execute_script(
                "const stage = document.querySelector('[data-testid=tour-stage]');"
                "const box = stage.getBoundingClientRect();"
                "return [...stage.querySelectorAll('figure > *, figure ~ p')]"
                ".filter(el => !el.closest('.sr-only') && el.offsetParent)"
                ".map(el => el.getBoundingClientRect())"
                ".filter(r => r.top < box.top || r.bottom > box.bottom).length"
            )
        )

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

    def assert_bars_in_rows(self) -> None:
        """Every chart's rows sit one below another, none above the chart."""
        charts = self.execute_script(
            "return [...document.querySelectorAll('figure')].map(f =>"
            " [...f.querySelectorAll('[style*=translateY]')]"
            ".map(row => new DOMMatrix(getComputedStyle(row).transform).m42))"
            ".filter(rows => rows.length)"  # bar charts only
        )
        self.assertTrue(charts)
        for rows in charts:
            self.assertEqual(len(set(rows)), len(rows), rows)
            self.assertGreaterEqual(min(rows), 0, rows)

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
        self.assert_text("Power Ranking and Brackets", "h1")
        self.shot("intro-hero-desktop")
        self.open(f"{APP_URL}/power-ranking?step=8")
        self.assert_text("Least-squares regression", "h3")
        self.wait_for_element("[data-testid=tour-stage][data-settled=true]")
        self.shot("tour-step-8-desktop")
        self.open(f"{APP_URL}/power-ranking")
        self.scroll_to("#try-it")
        # The default story: Tides (1-2) outrank Comets (2-1) on schedule strength.
        self.assert_text("Tides rank 3, though their W\u2013L Rank is 5.", '[role="status"]')
        self.shot("intro-playground-desktop")

        # Turn Sharks' 13-11 win over Owls into a 13-0 rout: Sharks pull further clear.
        self.set_value("#score-0-1", "0")
        self.assert_text("Sharks lead with a Power Rating of +8.70", '[role="status"]')
        self.assert_text("These are your scores now")
        # Out-of-range scores are pulled back in the box as well as in the maths.
        self.set_value("#score-0-0", "305")
        self.assertEqual(self.get_value("#score-0-0"), "30")

        self.click('#try-it button:contains("Every point matters")')
        self.assert_text("Owls lead with a Power Rating of +6.47", '[role="status"]')
        self.click('#try-it button:contains("Start empty")')
        self.assert_text("Ratings appear once results link every team", '[role="status"]')
        # One game links two teams, not all six: still no ratings.
        self.type("#score-0-0", "13")
        self.type("#score-0-1", "5")
        self.assert_text("1 of 9 games completed", '[role="status"]')

        self.scroll_to("#how-it-works")
        self.assert_text("Team Y has delivered a stronger performance relative to its opposition.")
        self.assert_text("a 7-point difference in strength between")
        self.shot("intro-how-it-works-desktop")
        self.scroll_to("#open-nationals")
        self.assert_bars_in_rows()
        # Every team, not only the doc's nine.
        rows = "#open-nationals .overflow-x-auto tbody tr"
        self.assert_text("27 teams and 65 games", "#open-nationals")
        self.assertEqual(len(self.find_elements(rows)), 27)
        self.shot("intro-open-nationals-desktop")
        self.click('#open-nationals button:contains("Women\'s")')
        self.assert_text("11 teams and 25 games", "#open-nationals")
        self.assertEqual(len(self.find_elements(rows)), 11)
        self.assert_text("revised standings for Women's Nationals", "#open-nationals")
        self.assert_bars_in_rows()
        self.shot("intro-womens-nationals-desktop")
        self.scroll_to("#questions")
        self.shot("intro-questions-desktop")
        # When the ranking is shown isn't decided yet, so the page doesn't say.
        self.assert_text("the Power Ranking sets the brackets")
        self.assert_text_not_visible("published once")

    def test_the_explainer_page_fits_a_phone(self) -> None:
        self.open(f"{APP_URL}/power-ranking")
        self.phone(360)  # a common Android width, narrower than iPhones
        self.assert_text("Power Ranking and Brackets", "h1")
        self.shot("intro-hero-phone")
        # The tour: one step at a time, with Next and Back, keys and a link per step.
        self.assert_text(f"Step 1 of {TOUR_STEPS}")
        self.assert_text("Two phases", "h3")
        self.assert_attribute('button:contains("Back")', "aria-disabled", "true")
        self.scroll_to('[data-testid="tour-stage"]')
        buttons = set()
        for step in range(1, TOUR_STEPS + 1):
            self.assert_text(f"Step {step} of {TOUR_STEPS}")
            # Wait out the step's own animation, then its last transitions.
            self.wait_for_element("[data-testid=tour-stage][data-settled=true]", timeout=8)
            self.sleep(0.6)
            self.execute_script(
                "document.querySelector('[aria-roledescription=carousel]')"
                ".scrollIntoView({block: 'center'})"
            )
            self.shot(f"tour-step-{step}-phone")
            # Chart labels are the doc's own words: none may be cut short.
            cut = self.execute_script(
                "return [...document.querySelectorAll('[data-testid=tour-stage] "
                "figure p')].filter(p => !p.closest('.sr-only') && "
                "(p.scrollWidth > p.clientWidth || p.scrollHeight > p.clientHeight))"
                ".map(p => p.textContent)"
            )
            self.assertEqual(cut, [], f"step {step}")
            # Nor may a chart spill past the stage, which would clip it.
            self.assertEqual(self.spilled(), 0, f"step {step}")
            wide = self.execute_script(
                "const card = document.querySelector('[aria-roledescription=carousel]')"
                ".getBoundingClientRect();"
                "const stage = document.querySelector('[data-testid=tour-stage]')"
                ".getBoundingClientRect();"
                "return stage.left < card.left || stage.right > card.right"
            )
            self.assertFalse(wide, f"step {step}")
            # Back and Next hold still from step to step, each on one line.
            buttons.add(
                self.execute_script(
                    "const card = document.querySelector('[aria-roledescription=carousel]');"
                    "const pair = [...card.querySelectorAll('button')].slice(-2);"
                    "const [back, next] = pair.map(b => b.getBoundingClientRect());"
                    "const top = card.getBoundingClientRect().top;"
                    "return [Math.round(back.top - top), back.height, next.height,"
                    " pair[1].scrollWidth <= pair[1].clientWidth].join()"
                )
            )
            if step < TOUR_STEPS:
                self.click('button:contains("Next")')
        self.assertEqual(len(buttons), 1, buttons)
        self.assert_text("Final placements earned through direct competition", "h3")
        self.assert_element('button:contains("Try it yourself")')
        self.send_keys('button:contains("Back")', Keys.ARROW_LEFT)
        self.assert_text(f"Step {TOUR_STEPS - 1} of {TOUR_STEPS}")
        self.assert_text("Rankings stay provisional until the phase ends", "h3")
        # The maths chapter: a guess scores 16, least squares gets it to 4,
        # and the four teams settle on their Power Ratings.
        stage = "[data-testid=tour-stage]"
        self.open(f"{APP_URL}/power-ranking?step=7")
        self.assert_text("Sum of squared differences", stage)
        self.assert_text("16.00", f"{stage} .font-display")
        # The same games as a table; tapping the switch doesn't turn the page.
        self.click(f'{stage} [role=tab]:contains("Table")')
        self.assert_text(f"Step 7 of {TOUR_STEPS}")
        self.assert_text("Squared", f"{stage} table")
        self.assert_text("16.00", f"{stage} table")
        self.execute_script(
            "document.querySelector('[aria-roledescription=carousel]')"
            ".scrollIntoView({block: 'center'})"
        )
        self.shot("tour-step-7-table")
        # The choice carries to the next step.
        self.click('button:contains("Next")')
        self.assert_text(f"Step 8 of {TOUR_STEPS}")
        self.wait_for_element("[data-testid=tour-stage][data-settled=true]")
        self.assert_text("1.00", f"{stage} table")
        self.assert_text("4.00", f"{stage} .font-display")
        self.execute_script(
            "document.querySelector('[aria-roledescription=carousel]')"
            ".scrollIntoView({block: 'center'})"
        )
        self.shot("tour-step-8-table")
        self.open(f"{APP_URL}/power-ranking?step=8")
        self.assert_text("Sum of squared differences", stage)
        self.assert_text("4.00", f"{stage} .font-display")
        # On an iPhone the stage is no taller than at 360px, but wider: the
        # sum still fits under the chart.
        self.phone(390)
        for step in (7, 8):
            self.open(f"{APP_URL}/power-ranking?step={step}")
            self.wait_for_element("[data-testid=tour-stage][data-settled=true]", timeout=8)
            self.assertEqual(self.spilled(), 0, f"step {step} at 390px")
        self.open(f"{APP_URL}/power-ranking?step=9")
        self.assert_text("4.00 lowest", stage)
        self.open(f"{APP_URL}/power-ranking?step=13")
        self.assert_text("Comparing teams that haven't played each other", "h3")
        self.assert_text("A by 5", stage)
        self.assert_text("Team A by 7", stage)
        self.open(f"{APP_URL}/power-ranking?step=12")
        self.assert_text("All team ratings calculated simultaneously", "h3")
        self.assert_text("Settled", stage)
        # The visible Settled row, not the screen-reader summary.
        settled = self.execute_script(
            f"const row = [...document.querySelectorAll('{stage} tr')]"
            ".find(r => r.textContent.startsWith('Settled'));"
            "return Array.from(row.querySelectorAll('td'), c => c.textContent)"
        )
        self.assertEqual(settled, ["+3.50", "+0.50", "\u22121.50", "\u22122.50"])
        # Airbenders One: the two averages over all its games add up, as in the doc.
        self.open(f"{APP_URL}/power-ranking?step=17")
        self.assert_text("Average", stage)
        self.assert_text("Avg Score Differential (+1.80)", stage)
        self.assert_text("Power Rating (+6.59)", stage)
        self.open(f"{APP_URL}/power-ranking?step=19")
        self.assert_text("Rankings stay provisional until the phase ends", "h3")
        # A step change drops any #anchor, which the router would scroll back to.
        self.open(f"{APP_URL}/power-ranking?step=3#questions")
        self.click('button:contains("Next")')
        self.assert_text(f"Step 4 of {TOUR_STEPS}")
        self.assertTrue(self.get_current_url().endswith("/power-ranking?step=4"))
        self.open(f"{APP_URL}/power-ranking?step=99")
        self.assert_text(f"Step {TOUR_STEPS} of {TOUR_STEPS}")
        self.click('button:contains("Start again")')
        self.assert_text(f"Step 1 of {TOUR_STEPS}")
        # Skip moves focus past the tour, not just the view.
        self.click('button:contains("Skip")')
        self.assertEqual(self.execute_script("return document.activeElement.id"), "go-deeper")
        self.scroll_to("#try-it")
        self.shot("intro-playground-phone")
        # Headless Chrome keeps the window at least 500px wide, so compare with its own width.
        overflow = self.execute_script(
            "return document.documentElement.scrollWidth - window.innerWidth"
        )
        # On failure, name what sticks out past the screen outside a scroll box.
        wide = self.execute_script(
            "return [...document.querySelectorAll('body *')]"
            ".filter(el => el.getBoundingClientRect().right > window.innerWidth + 1)"
            ".filter(el => !el.parentElement.closest('.overflow-x-auto, .overflow-hidden, .sr-only'))"
            ".slice(0, 5).map(el => el.tagName + '.' + el.className.toString().slice(0, 60))"
        )
        self.assertLessEqual(overflow, 0, wide)

    def test_standings_show_the_power_ranking_once_results_link_every_team(self) -> None:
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

        # After five games teams 3-7 and 4-8 haven't met anyone else.
        play(slice(0, 5))
        standings = f"{APP_URL}/tournament/{tournament.event.slug}/standings"
        self.open(standings)
        self.assert_text("Power Ranking", "h2")
        self.assert_text("The Power Ranking appears once results link every team")
        self.assert_text("5 of 8 games completed")
        self.assert_element_absent('th:contains("Rating")')
        self.assert_element_absent('[data-testid="team-games"]')
        self.shot("standings-power-pending")

        # 2 v 7 and 3 v 8 link everyone: the ranking shows, marked provisional.
        play(slice(5, 7))
        self.open(standings)
        self.assert_element('th:contains("Rating")')
        formula = "Power Rating = Average Opponent Rating + Average Score Differential"
        self.assert_text(
            "Provisional · 7 of 8 games completed", '[data-testid="power-provisional"]'
        )
        self.assertEqual(self.rows(f"Power Ranking: {formula}"), 8)
        # Beach 2 and Beach 5 tie exactly at -0.875 and never met: Beach 2 won 1 of
        # 2, Beach 5 0 of 1. Both show all six digits; the others stay at two.
        self.assert_text(
            "Tied on Power Rating: Beach 2 is above Beach 5 on win percentage.",
            '[data-testid="power-ties"]',
        )
        ratings = self.execute_script(
            "const table = Array.from(document.querySelectorAll('table')).find("
            "t => t.querySelector('thead')?.textContent.includes('Avg Opponent Rating'));"
            "return Array.from(table.querySelectorAll('tbody td:last-child > span:first-child'),"
            " s => s.textContent.trim())"
        )
        decimals = [len(r.split(".")[1]) for r in ratings]
        self.assertEqual(ratings.count("\u22120.875000"), 2, ratings)
        self.assertEqual(sorted(decimals), [2, 2, 2, 2, 2, 2, 6, 6], ratings)
        # Beach 1 is exactly +7.125: halves round up, on the server as in the browser.
        self.assertEqual(ratings[0], "+7.13")
        self.shot("standings-power-provisional")
        if SHOTS and self.browser != "firefox":
            # For the eye only: the six-digit ratings at the narrowest phone.
            self.phone(360)
            self.shot("standings-power-provisional-phone")
            self.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})

        play(slice(7, 8))
        self.open(standings)
        self.assert_element('th:contains("Rating")')
        self.assert_element_absent('[data-testid="power-provisional"]')
        self.assert_text("Ranked by Power Rating")
        self.assert_text_not_visible("provisional")
        self.assert_element('a[href="/power-ranking"]')
        # Why each team sits where it does: both parts of every Power Rating,
        # then how well the ratings fit every game, one team's games picked out.
        self.assert_text(formula, "h3")
        self.assertEqual(self.rows(f"Power Ranking: {formula}"), 8)
        self.assert_bars_in_rows()
        self.assert_element('h3:contains("How close each game came")')
        self.assert_text("Sum of squared differences", '[data-testid="fit-chart"]')
        self.assertEqual(len(self.find_elements('[data-testid="fit-chart"] circle[data-game]')), 8)
        self.assertEqual(len(self.find_elements('[data-testid="team-games"] tbody tr')), 2)
        team = Team.objects.get(name="Beach 8")
        self.select_option_by_value("#power-team-T", str(team.id))
        self.assert_element('caption:contains("Beach 8\'s games")')
        exact = self.get_text('[data-testid="power-exact"]')
        self.assertRegex(exact, r"^Beach 8's Power Rating, unrounded: [+\u2212]?\d+\.\d{6}$")
        self.assertEqual(
            len(self.find_elements('[data-testid="fit-chart"] circle[data-mine="true"]')), 2
        )
        # Beach 1 never played Beach 4; Beach 8 did.
        self.assert_text("v Beach 4 13\u20139", '[data-testid="team-games"]')
        self.assertIn(
            "Difference²",
            self.execute_script(
                "return document.querySelector('[data-testid=team-games] thead').textContent"
            ),
        )
        self.assertEqual(len(self.find_elements('[data-testid="team-games"] tbody tr')), 2)
        self.scroll_to('[data-testid="team-games"]')
        self.shot("standings-power-charts")
        self.scroll_to("h2")
        self.shot("standings-power-desktop")
        self.phone()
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
        self.assert_text("(Power Ranking)")
        pool = Pool.objects.get(tournament=tournament)
        self.assertEqual(pool.ranking, Pool.Ranking.POWER)
        self.assertEqual(Match.objects.filter(pool=pool).count(), 12)

        # Every game in, then a typo fixed: the ranking is worked out again.
        utils.start_tournament(tournament)
        api = Client()
        api.force_login(director)
        for match in Match.objects.filter(pool=pool):
            response = api.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": 13, "team_2_score": 9},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)
        pool.refresh_from_db()
        before = pool.results
        self.open(f"{APP_URL}/tournament-manager")
        self.select_option_by_text("#tournaments", "Beach Nationals")
        form = '[data-testid="correct-score"]'
        self.scroll_to(form)
        self.set_value(f"{form} label:first-child input", "3")
        self.execute_script("window.confirm = () => true")  # the manager says yes
        self.click(f"{form} button")
        fixed = Match.objects.filter(pool=pool, score_team_1=3, score_team_2=9)
        for _ in range(40):
            if fixed.exists():
                break
            self.sleep(0.25)
        self.assertEqual(fixed.count(), 1)
        pool.refresh_from_db()
        self.assertNotEqual(pool.results, before)
        self.shot("manager-correct-score")

    def test_the_simulator_plays_a_test_tournament(self) -> None:
        self.open(f"{APP_URL}/simulations/power-ranking")
        self.assert_text("Power Ranking simulator", "h1")
        self.assertEqual(self.rows("Power Ranking of the test run"), 31)
        self.assertEqual(self.rows("Final placements of the test run"), 31)
        self.assert_text("25-31 Placement Bracket")
        self.assert_text("25-31 Placement Bracket, placement game 1")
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
        self.assertEqual(self.rows("Power Ranking of the test run"), 31)

        self.open(f"{APP_URL}/simulations/power-ranking")
        self.phone()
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
        self.assertEqual(self.rows("Power Ranking of the games above"), 8)
        self.assert_element_absent('[role="alert"]')
        self.shot("simulator-real-games-desktop")

        self.set_text("#real-games", "Sharks 13-9 Comets\nComets beat Owls")
        self.assert_text('Line 2: "Comets beat Owls" is not a game', '[role="alert"]')
