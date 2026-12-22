"""The AI check in the announcement editor: it only suggests, the text never changes."""

import os
from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.ai.models import AISuggestion
from server.announcements.models import Announcement
from server.core.models import User
from server.tests import test_ui
from server.tests.localserver import APP_URL, running_test_server

EDITOR = ".ProseMirror"
PHONE = 500
SHOTS = os.environ.get("ANNOUNCEMENT_ASSIST_SHOTS", "")
BODY = "Zonals on 14 March. CLICK HERE to register. Fee 500 per player, pay by Friday."
SUGGESTIONS = [
    {
        "quote": "CLICK HERE",
        "problem": "The link text doesn't say where it goes.",
        "fix": "Name where the link goes.",
    },
    {
        "quote": "",
        "problem": "The venue is missing.",
        "fix": "Add the ground's name and area.",
    },
    {
        "quote": "Fee 500 per player, pay by Friday.",
        "problem": "The fee and deadline are buried at the end.",
        "fix": "Put them in a short list near the top.",
    },
]


@pytest.mark.django_db(transaction=True)
class TestAnnouncementAssistIntegration(BaseCase):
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
        self.staff = User.objects.create_user(
            "staff@example.com", "staff@example.com", "pw", is_staff=True
        )

    def suggestion(self, kind: str) -> AISuggestion:
        return AISuggestion.objects.create(
            user=self.staff, kind=kind, status=AISuggestion.Status.OK
        )

    def enable_ai(self) -> None:
        self.fake_json("/ai/enabled", {"enabled": True})

    def shot(self, name: str, width: int = 1280, height: int = 900, at: str = "#ai-check") -> None:
        if SHOTS:
            self.driver.execute_cdp_cmd(
                "Emulation.setDeviceMetricsOverride",
                {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": width < PHONE},
            )
            self.scroll_to(at)
            self.driver.save_screenshot(f"{SHOTS}/{name}.png")

    def start(self, title: str = "Zonals", body: str = "Zonals are on 14 March.") -> None:
        self.sign_in_as(self.staff)
        self.open(f"{APP_URL}/announcements/new")
        self.wait_for_element("#ai-check-run", timeout=10)
        self.type("#announcement-title", title)
        self.click(EDITOR)
        self.type(EDITOR, body)

    def fake_check(self, suggestions: list[dict[str, str]]) -> AISuggestion:
        row = self.suggestion(AISuggestion.Kind.ANNOUNCEMENT_CHECK)
        self.enable_ai()
        self.fake_json(
            "/assist/check",
            {
                "available": True,
                "reason": None,
                "suggestion_id": row.id,
                "suggestions": suggestions,
            },
        )
        return row

    def test_check_lists_suggestions_and_changes_nothing(self) -> None:
        self.fake_check(SUGGESTIONS)
        self.start(body=BODY)
        self.assertGreater(
            self.get_element('section[aria-label="AI check"]').location["y"],
            self.get_element(EDITOR).location["y"],
        )
        self.click("#ai-check-run")
        self.wait_for_text("AI check: 3 suggestions", "#ai-check", timeout=10)
        self.assert_text("“CLICK HERE”", "#ai-check blockquote")
        self.assert_text("Fix: Name where the link goes.", "#ai-check li")
        self.assertEqual(2, len(self.find_elements("#ai-check blockquote")))
        self.assertEqual("Zonals", self.get_value("#announcement-title"))
        self.assertEqual(BODY, self.get_text(EDITOR))
        self.assertGreaterEqual(self.get_element("#ai-check-again").size["height"], 44)
        self.assertFalse(Announcement.objects.exists())
        self.shot("ann-check")
        self.shot("ann-check-phone", 390, 844)
        self.click('#ai-check button:contains("Close")')
        self.wait_for_element_absent("#ai-check")

    def test_editing_clears_the_result(self) -> None:
        self.fake_check(SUGGESTIONS)
        self.start(body=BODY)
        self.click("#ai-check-run")
        self.wait_for_element("#ai-check", timeout=10)
        self.type(EDITOR, " More.")
        self.wait_for_element_absent("#ai-check")

    def test_a_result_for_old_text_is_dropped(self) -> None:
        self.fake_check(SUGGESTIONS)
        self.start(body=BODY)
        self.execute_script("""const original = window.fetch.bind(window);
            window.fetch = (...args) => {
              const input = args[0];
              const url = input instanceof Request ? input.url : String(input);
              if (!url.endsWith("/assist/check")) return original(...args);
              return new Promise(resolve => {
                window.releaseCheck = () => resolve(new Response(
                  JSON.stringify({available: true, reason: null, suggestion_id: 1,
                    suggestions: []}),
                  {status: 200, headers: {"Content-Type": "application/json"}}));
              });
            };""")
        self.click("#ai-check-run")
        self.wait_for_element('#ai-check-run[aria-busy="true"]')
        self.type(EDITOR, " More.")
        self.execute_script("window.releaseCheck()")
        self.wait_for_element('#ai-check-run[aria-busy="false"]', timeout=10)
        self.assert_element_absent("#ai-check")

    def test_check_says_looks_good(self) -> None:
        self.fake_check([])
        self.start()
        self.click("#ai-check-run")
        self.wait_for_text("Looks good. Nothing to fix.", "#ai-check", timeout=10)
        self.assert_element_absent("#ai-check li")
        self.shot("ann-check-good")

    def test_check_needs_text_first(self) -> None:
        self.enable_ai()
        self.sign_in_as(self.staff)
        self.open(f"{APP_URL}/announcements/new")
        self.click("#ai-check-run")
        self.wait_for_text("Write the announcement first.", timeout=5)
        self.assert_element_absent("#ai-check")

    def test_unavailable_shows_message(self) -> None:
        self.enable_ai()
        self.fake_json("/assist/check", {"available": False, "reason": "off"})
        self.start()
        self.click("#ai-check-run")
        self.wait_for_text("AI help isn't available right now.", timeout=10)
        self.assert_element_absent("#ai-check")

    def test_busy_and_blocked_say_why(self) -> None:
        self.enable_ai()
        self.fake_json("/assist/check", {"available": False, "reason": "busy"})
        self.start()
        self.click("#ai-check-run")
        self.wait_for_text("AI help is busy right now. Try again in a while.", timeout=10)

    def test_dark_mode_check(self) -> None:
        self.fake_check(SUGGESTIONS)
        self.start(body=BODY)
        self.execute_script("document.documentElement.classList.add('dark')")
        self.click("#ai-check-run")
        self.wait_for_element("#ai-check", timeout=10)
        self.assertEqual(
            "rgb(17, 24, 39)",
            self.execute_script(
                "return getComputedStyle(document.getElementById('ai-check')).backgroundColor"
            ),
        )
        self.shot("ann-dark")

    def test_check_is_hidden_when_ai_is_off(self) -> None:
        self.fake_json("/ai/enabled", {"enabled": False})
        self.sign_in_as(self.staff)
        self.open(f"{APP_URL}/announcements/new")
        self.wait_for_element("#announcement-title", timeout=10)
        self.assert_element_absent("#ai-check-run")
