"""The AI suggestion on a player's new-ticket form."""

import os
from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.ai.models import AISuggestion
from server.core.models import User
from server.tests import test_ui
from server.tests.localserver import APP_URL, running_test_server
from server.ticket.models import Ticket, TicketCategory, TicketTriage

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
        self.earlier = Ticket.objects.create(
            title="Receipt", description="Where is my receipt", created_by=self.player
        )

    def write(self) -> None:
        self.fake_json("/ai/enabled", {"enabled": True})
        self.fake_json(
            "/assist/compose",
            {
                "available": True,
                "suggestion_id": self.suggestion.id,
                "category": "Payment",
                "answer": "Your receipt is under My payments.",
                "source_ticket_id": self.earlier.id,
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
            self.scroll_to("#ai-suggestion")
            self.driver.save_screenshot(f"{SHOTS}/{name}.png")

    def test_compose_suggestion_prefills_category_and_shows_answer(self) -> None:
        self.write()
        self.wait_for_text("AI suggestion", "#ai-suggestion", timeout=10)
        self.assert_text("Your receipt is under My payments.", "#ai-suggestion")
        self.assertEqual("Payment", self.get_value("#category"))
        self.assert_text("Suggested", "#category-suggested")
        self.assertEqual("Category", self.get_text("label[for=category]"))
        self.assertGreaterEqual(self.get_element("#ai-solved").size["height"], 44)
        self.assertEqual(
            f"/tickets/{self.earlier.id}",
            self.get_attribute("#ai-suggestion a", "href").removeprefix(APP_URL),
        )
        self.assert_text(f"From ticket #{self.earlier.id}", "#ai-suggestion")
        self.shot("task5-desktop", 1280, 900)
        self.shot("task5-phone", 390, 844)

        self.click("#create-ticket")
        self.wait_for_element_absent("#create-ticket", timeout=10)
        self.assertTrue(AISuggestion.objects.get(id=self.suggestion.id).used)

    def test_edited_text_or_another_category_is_not_a_taken_suggestion(self) -> None:
        self.write()
        self.wait_for_text("AI suggestion", "#ai-suggestion", timeout=10)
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
                available: true, suggestion_id: arguments[0], category: "Payment",
                answer: "Your receipt is under My payments.", source_ticket_id: arguments[1]
              }), {status: 200, headers: {"Content-Type": "application/json"}}));
            };""",
            second.id,
            self.earlier.id,
        )
        self.type("#description", "I paid for the membership but cannot find a receipt, help")
        self.click("#create-ticket")
        self.wait_for_element_absent("#create-ticket", timeout=10)
        self.assertFalse(AISuggestion.objects.get(id=self.suggestion.id).used)

    def test_another_category_is_not_a_taken_suggestion(self) -> None:
        self.write()
        self.wait_for_text("AI suggestion", "#ai-suggestion", timeout=10)
        self.choose_category("Account")
        self.click("#create-ticket")
        self.wait_for_element_absent("#create-ticket", timeout=10)
        self.assertFalse(AISuggestion.objects.get(id=self.suggestion.id).used)

    def test_this_solved_it_marks_used_and_opens_the_source_ticket(self) -> None:
        self.write()
        self.wait_for_text("AI suggestion", "#ai-suggestion", timeout=10)
        self.click("#ai-solved")
        self.wait_for_text("Receipt", "h1", timeout=10)
        self.assertEqual(f"{APP_URL}/tickets/{self.earlier.id}", self.get_current_url())
        self.assertTrue(AISuggestion.objects.get(id=self.suggestion.id).used)

    def test_not_quite_hides_the_card_and_choosing_a_category_clears_the_chip(self) -> None:
        self.write()
        self.wait_for_text("AI suggestion", "#ai-suggestion", timeout=10)
        self.choose_category("Account")
        self.assert_element_absent("#category-suggested")
        self.choose_category("")
        self.sleep(1)
        self.assertEqual("", self.get_value("#category"))
        self.click('#ai-suggestion button:contains("Not quite")')
        self.assert_element_absent("#ai-suggestion")


@pytest.mark.django_db(transaction=True)
class TestHandlerAssistIntegration(BaseCase):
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
        self.staff = User.objects.create_user(
            "staff@example.com", "staff@example.com", "pw", is_staff=True
        )
        for order, key in enumerate(["Account", "Payment"]):
            TicketCategory.objects.get_or_create(key=key, defaults={"name": key, "order": order})
        self.ticket = Ticket.objects.create(
            title="Receipt", description="Mujhe receipt nahi mili", created_by=self.player
        )
        self.reply = AISuggestion.objects.create(
            user=self.staff,
            ticket=self.ticket,
            kind=AISuggestion.Kind.TICKET_REPLY,
            status=AISuggestion.Status.OK,
        )
        triage_suggestion = AISuggestion.objects.create(
            user=None,
            ticket=self.ticket,
            kind=AISuggestion.Kind.TICKET_TRIAGE,
            status=AISuggestion.Status.OK,
            category="Payment",
        )
        TicketTriage.objects.create(
            ticket=self.ticket,
            summary="Cannot find the receipt for a paid membership",
            language="hi",
            translation="I did not get my receipt.",
            category="Payment",
            suggestion=triage_suggestion,
        )

    def shot(self, name: str, width: int, height: int, target: str = "#ai-summary") -> None:
        if SHOTS:
            self.driver.execute_cdp_cmd(
                "Emulation.setDeviceMetricsOverride",
                {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": width < PHONE},
            )
            self.sleep(0.5)
            self.execute_script(
                'document.querySelector(arguments[0]).scrollIntoView({block: "center"})', target
            )
            self.driver.save_screenshot(f"{SHOTS}/{name}.png")

    def fake_draft(self, body: dict[str, object] | None = None) -> None:
        self.fake_json("/ai/enabled", {"enabled": True})
        self.fake_json(
            "/assist/reply",
            body
            or {
                "available": True,
                "reason": None,
                "suggestion_id": self.reply.id,
                "draft": "Hi, your receipt is under My payments.",
            },
        )

    def test_handler_sees_summary_and_applies_category(self) -> None:
        self.fake_json("/ai/enabled", {"enabled": True})
        self.sign_in_as(self.staff)
        self.open(f"{APP_URL}/tickets")
        self.wait_for_text("Cannot find the receipt for a paid membership", timeout=10)
        row = self.execute_script("return document.querySelector('ul.stagger li').textContent")
        self.assertIn("AI: AI summary: Cannot find", row)
        self.shot("task6-list", 1280, 900, "h1")

        self.open(f"{APP_URL}/tickets/{self.ticket.id}")
        self.wait_for_text("AI summary", "#ai-summary", timeout=10)
        self.assert_text("Cannot find the receipt", "#ai-summary")
        self.assert_text_not_visible("I did not get my receipt.", "#ai-summary")
        self.click('#ai-summary button:contains("Show English")')
        self.assert_text("I did not get my receipt.", "#ai-summary")
        self.assert_text("Hide English", "#ai-summary")

        self.assertGreaterEqual(self.get_element("#apply-category").size["height"], 44)
        self.shot("task6-phone-summary", 390, 844, "#apply-category")
        self.click("#apply-category")
        self.wait_for_element_absent("#apply-category", timeout=10)
        self.assertEqual("Payment", Ticket.objects.get(id=self.ticket.id).category_id)
        self.assertTrue(AISuggestion.objects.get(kind=AISuggestion.Kind.TICKET_TRIAGE).used)

    def test_draft_reply_fills_box_and_marks_used(self) -> None:
        self.fake_draft()
        self.sign_in_as(self.staff)
        self.open(f"{APP_URL}/tickets/{self.ticket.id}")
        self.click("#draft-reply")
        self.wait_for_element("#ai-draft-note", timeout=10)
        self.assert_text("AI draft — check before sending", "#ai-draft-note")
        self.assert_attribute("#ai-draft-note", "role", "status")
        self.assertEqual("Hi, your receipt is under My payments.", self.get_value("#reply"))
        self.shot("task6-detail", 1280, 1000, "#ai-draft-note")
        self.shot("task6-phone", 390, 844, "#ai-draft-note")

        self.type("#reply", "Hi, your receipt is under My payments. Thanks!")
        self.assert_element_absent("#ai-draft-note")

        self.click("#send-reply")
        self.wait_for_text("Thanks!", timeout=10)
        self.assertTrue(AISuggestion.objects.get(id=self.reply.id).used)

    def test_clearing_the_box_throws_the_draft_away(self) -> None:
        self.fake_draft()
        self.sign_in_as(self.staff)
        self.open(f"{APP_URL}/tickets/{self.ticket.id}")
        self.click("#draft-reply")
        self.wait_for_element("#ai-draft-note", timeout=10)
        self.execute_script("""const box = document.getElementById("reply");
            box.value = "";
            box.dispatchEvent(new Event("input", {bubbles: true}));""")
        self.assert_element_absent("#ai-draft-note")
        self.type("#reply", "My own words")
        self.click("#send-reply")
        self.wait_for_text("My own words", timeout=10)
        self.assertFalse(AISuggestion.objects.get(id=self.reply.id).used)

    def test_no_ai_when_it_is_off(self) -> None:
        self.fake_json("/ai/enabled", {"enabled": False})
        self.sign_in_as(self.staff)
        self.open(f"{APP_URL}/tickets/{self.ticket.id}")
        self.wait_for_text("Write a reply", timeout=10)
        self.assert_element_absent("#ai-summary")
        self.assert_element_absent("#draft-reply")

    def test_draft_reply_asks_before_replacing_typed_text(self) -> None:
        self.fake_draft()
        self.sign_in_as(self.staff)
        self.open(f"{APP_URL}/tickets/{self.ticket.id}")
        self.type("#reply", "Mine")
        self.click("#draft-reply")
        self.assert_text("Replace what you've written?")
        self.click('button:contains("Keep mine")')
        self.assertEqual("Mine", self.get_value("#reply"))
        self.click("#draft-reply")
        self.click("#replace-draft")
        self.wait_for_element("#ai-draft-note", timeout=10)
        self.assertEqual("Hi, your receipt is under My payments.", self.get_value("#reply"))

    def test_draft_reply_shows_why_it_is_unavailable(self) -> None:
        self.fake_draft({"available": False, "reason": "limit"})
        self.sign_in_as(self.staff)
        self.open(f"{APP_URL}/tickets/{self.ticket.id}")
        self.click("#draft-reply")
        self.wait_for_text("You've used today's AI drafts. They reset tomorrow.", timeout=10)
        self.assertEqual("", self.get_value("#reply"))

    def test_creator_sees_no_ai(self) -> None:
        self.sign_in_as(self.player)
        self.open(f"{APP_URL}/tickets/{self.ticket.id}")
        self.wait_for_text("Write a reply", timeout=10)
        self.assert_element_absent("#ai-summary")
        self.assert_element_absent("#draft-reply")
