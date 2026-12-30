"""Power Ranking: the explainer page."""

import os
from contextlib import ExitStack

import pytest
from selenium.webdriver.common.keys import Keys
from seleniumbase import BaseCase

from server.tests.localserver import APP_URL, running_test_server

SHOTS = os.environ.get("POWER_SHOTS", "")
TOUR_STEPS = 20


@pytest.mark.django_db(transaction=True)
class TestPowerRankingIntegration(BaseCase):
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
        self.assert_text("No games played yet", '[role="status"]')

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
