"""The Policies list in the More menu and each policy's own page."""

import os
from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.tests.localserver import APP_URL, running_test_server

SHOTS = os.environ.get("POLICY_SHOTS", "")
POLICIES = {
    "member-safeguarding": ("Member safeguarding policy", "COMPLAINTS PROCEDURE"),
    "young-adult-safeguarding": ("Young adult safeguarding policy", "PROFESSIONAL BOUNDARIES"),
    "travel-safeguarding": ("Travel safeguarding policy", "Important Contacts"),
    "code-of-conduct": ("Safeguarding code of conduct", "Issued by India Ultimate"),
    "competitions-rules": ("Competitions rules 2026", "Appendix D - Penalties & Fines"),
}


@pytest.mark.django_db(transaction=True)
class TestPoliciesIntegration(BaseCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def setUp(self, masterqa_mode: bool = False) -> None:
        super().setUp()
        self.set_window_size(1280, 900)

    def shot(self, name: str) -> None:
        if SHOTS:
            self.driver.save_screenshot(f"{SHOTS}/{name}.png")

    def fits(self) -> None:
        self.assertTrue(
            self.execute_script("return document.documentElement.scrollWidth <= innerWidth")
        )

    def test_the_more_menu_leads_to_every_policy(self) -> None:
        self.open(APP_URL)
        self.click('button:contains("More")')
        self.click('#nav-more-menu a:contains("Policies")')
        self.assert_text("Policies", "h1")
        self.shot("policies")
        for slug, (title, text) in POLICIES.items():
            self.open(f"{APP_URL}/policy")
            self.click(f'a[href="/policy/{slug}"]')
            self.assert_text(title, "h1")
            self.assert_text(text)
            self.shot(f"policy-{slug}")
        self.click('nav[aria-label="Breadcrumb"] a:contains("Policies")')
        self.assert_text("Safeguarding", "h2")

    def test_policies_fit_a_phone(self) -> None:
        self.set_window_size(390, 844)
        self.open(f"{APP_URL}/policy")
        self.assert_element('a[href="/policy/competitions-rules"]')
        self.shot("policies-390")
        self.fits()
        for slug in ("competitions-rules", "member-safeguarding"):
            self.open(f"{APP_URL}/policy/{slug}")
            self.assert_text("Questions?")
            self.shot(f"policy-{slug}-390")
            self.fits()
        self.open(f"{APP_URL}/policy/competitions-rules")
        self.scroll_to('h2:contains("Appendix D")')
        self.shot("policy-competitions-rules-tables-390")
        self.fits()

    def test_a_policy_that_does_not_exist(self) -> None:
        self.open(f"{APP_URL}/policy/no-such-policy")
        self.assert_text("We couldn't find that policy")
        self.click('a:contains("See all policies")')
        self.assert_text("Policies", "h1")
