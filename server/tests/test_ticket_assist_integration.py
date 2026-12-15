"""The suggested category on a player's new-ticket form."""

import os
from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.ai.models import AISuggestion
from server.core.models import User
from server.tests import test_ui
from server.tests.localserver import APP_URL, running_test_server
from server.ticket.models import TicketCategory

PHONE = 500
SHOTS = os.environ.get("TICKET_ASSIST_SHOTS", "")


@pytest.mark.django_db(transaction=True)
class TestTicketAssistIntegration(BaseCase):
    sign_in_as = test_ui.TestIntegration.sign_in_as
    fake_json = test_ui.TestIntegration.fake_json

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
        self.player = User.objects.create_user("player@example.com", "player@example.com", "pw")
        for order, key in enumerate(["Account", "Payment"]):
            TicketCategory.objects.get_or_create(key=key, defaults={"name": key, "order": order})
        self.suggestion = AISuggestion.objects.create(
            user=self.player,
            kind=AISuggestion.Kind.TICKET_COMPOSE,
            status=AISuggestion.Status.OK,
            category="Payment",
        )

    def write(self) -> None:
        self.fake_json("/ai/enabled", {"enabled": True})
        self.fake_json(
            "/assist/compose",
            {
                "available": True,
                "suggestion_id": self.suggestion.id,
                "category": "Payment",
            },
        )
        self.sign_in_as(self.player)
        self.open(f"{APP_URL}/tickets/new")
        self.type("#title", "Where is my receipt")
        self.type("#description", "I paid for the membership but cannot find a receipt")

    def choose_category(self, key: str) -> None:
        self.execute_script(
            """const select = document.getElementById("category");
            select.value = arguments[0];
            for (const type of ["input", "change"])
              select.dispatchEvent(new Event(type, {bubbles: true}));""",
            key,
        )

    def shot(self, name: str, width: int, height: int) -> None:
        if SHOTS:
            self.driver.execute_cdp_cmd(
                "Emulation.setDeviceMetricsOverride",
                {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": width < PHONE},
            )
            self.scroll_to("#category")
            self.driver.save_screenshot(f"{SHOTS}/{name}.png")

    def test_compose_suggestion_prefills_category(self) -> None:
        self.write()
        self.wait_for_text("Suggested", "#category-suggested", timeout=10)
        self.assertEqual("Payment", self.get_value("#category"))
        self.assertEqual("Category", self.get_text("label[for=category]"))
        self.shot("compose-desktop", 1280, 900)
        self.shot("compose-phone", 390, 844)

        self.click("#create-ticket")
        self.wait_for_element_absent("#create-ticket", timeout=10)
        self.assertTrue(AISuggestion.objects.get(id=self.suggestion.id).used)

    def test_edited_text_or_another_category_is_not_a_taken_suggestion(self) -> None:
        self.write()
        self.wait_for_text("Suggested", "#category-suggested", timeout=10)
        # Whether the debounced re-ask lands before the click or not, the edited text
        # is only ever sent with the new suggestion, never the first one.
        second = AISuggestion.objects.create(
            user=self.player, kind=AISuggestion.Kind.TICKET_COMPOSE, status="ok", category="Payment"
        )
        self.execute_script(
            """const original = window.fetch.bind(window);
            window.fetch = (...args) => {
              const input = args[0];
              const url = new URL(input instanceof Request ? input.url : String(input), location.href);
              if (!url.pathname.endsWith("/assist/compose")) return original(...args);
              return Promise.resolve(new Response(JSON.stringify({
                available: true, suggestion_id: arguments[0], category: "Payment"
              }), {status: 200, headers: {"Content-Type": "application/json"}}));
            };""",
            second.id,
        )
        self.type("#description", "I paid for the membership but cannot find a receipt, help")
        self.click("#create-ticket")
        self.wait_for_element_absent("#create-ticket", timeout=10)
        self.assertFalse(AISuggestion.objects.get(id=self.suggestion.id).used)

    def test_another_category_is_not_a_taken_suggestion(self) -> None:
        self.write()
        self.wait_for_text("Suggested", "#category-suggested", timeout=10)
        self.choose_category("Account")
        self.click("#create-ticket")
        self.wait_for_element_absent("#create-ticket", timeout=10)
        self.assertFalse(AISuggestion.objects.get(id=self.suggestion.id).used)

    def test_choosing_a_category_clears_the_chip(self) -> None:
        self.write()
        self.wait_for_text("Suggested", "#category-suggested", timeout=10)
        self.choose_category("Account")
        self.assert_element_absent("#category-suggested")
        self.choose_category("")
        self.sleep(1)
        self.assertEqual("", self.get_value("#category"))
