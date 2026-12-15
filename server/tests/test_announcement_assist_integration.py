"""The AI helpers in the announcement editor: nothing lands until "Use this"."""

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

    def shot(
        self, name: str, width: int = 1280, height: int = 900, at: str = "#ai-preview"
    ) -> None:
        if SHOTS:
            self.driver.execute_cdp_cmd(
                "Emulation.setDeviceMetricsOverride",
                {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": width < PHONE},
            )
            self.scroll_to(at)
            self.driver.save_screenshot(f"{SHOTS}/{name}.png")

    def start(self) -> None:
        self.sign_in_as(self.staff)
        self.open(f"{APP_URL}/announcements/new")
        self.wait_for_element("#ai-draft-open", timeout=10)

    def test_notes_become_a_draft_only_after_use_this(self) -> None:
        row = self.suggestion(AISuggestion.Kind.ANNOUNCEMENT_DRAFT)
        self.enable_ai()
        self.fake_json(
            "/assist/draft",
            {
                "available": True,
                "reason": None,
                "suggestion_id": row.id,
                "title": "Zonals are on 14 March",
                "html": "<p>Register by Friday.</p>",
            },
        )
        self.start()
        self.click("#ai-draft-open")
        self.assertEqual("Your notes", self.get_text("label[for=ai-notes]"))
        self.type("#ai-notes", "Zonals 14 March, register by Friday")
        self.click("#ai-write")
        self.wait_for_text("AI draft — check before publishing", "#ai-preview", timeout=10)
        self.assert_text("Zonals are on 14 March", "#ai-preview")
        self.assertEqual("", self.get_value("#announcement-title"))
        self.assertEqual("", self.get_text(EDITOR))
        self.assertGreaterEqual(self.get_element("#ai-use").size["height"], 44)
        self.shot("ann-panel")
        self.shot("ann-phone", 390, 844)

        self.click("#ai-use")
        self.assertEqual("Zonals are on 14 March", self.get_value("#announcement-title"))
        self.assert_text("Register by Friday.", EDITOR)
        self.wait_for_element_absent("#ai-preview")
        self.assertTrue(AISuggestion.objects.get(id=row.id).used)
        self.assertFalse(Announcement.objects.exists())

    def test_a_draft_asks_before_replacing_what_was_written(self) -> None:
        row = self.suggestion(AISuggestion.Kind.ANNOUNCEMENT_DRAFT)
        self.enable_ai()
        self.fake_json(
            "/assist/draft",
            {
                "available": True,
                "reason": None,
                "suggestion_id": row.id,
                "title": "New title",
                "html": "<p>New body</p>",
            },
        )
        self.start()
        self.type("#announcement-title", "My title")
        self.click("#ai-draft-open")
        self.type("#ai-notes", "Zonals 14 March, register by Friday")
        self.click("#ai-write")
        self.click("#ai-use")
        self.assert_text("Replace what you've written?")
        self.click('button:contains("Keep mine")')
        self.assertEqual("My title", self.get_value("#announcement-title"))
        self.assertFalse(AISuggestion.objects.get(id=row.id).used)
        self.click("#ai-use")
        self.click('button:contains("Replace")')
        self.assertEqual("New title", self.get_value("#announcement-title"))
        self.assert_text("New body", EDITOR)
        self.assertTrue(AISuggestion.objects.get(id=row.id).used)
        self.click('a:contains("Back")')
        self.wait_for_text("Leave without saving?", "dialog[open]", timeout=5)

    def test_hindi_version_appends_below_english(self) -> None:
        row = self.suggestion(AISuggestion.Kind.ANNOUNCEMENT_HINDI)
        self.enable_ai()
        self.fake_json(
            "/assist/hindi",
            {
                "available": True,
                "reason": None,
                "suggestion_id": row.id,
                "html": "<p>शुक्रवार तक पंजीकरण करें</p>",
            },
        )
        self.start()
        self.click(EDITOR)
        self.type(EDITOR, "Register by Friday")
        self.click("#ai-hindi")
        self.wait_for_text("AI translation — check before publishing", "#ai-preview", timeout=10)
        self.click("#ai-use")
        self.wait_for_text("हिंदी में", EDITOR)
        text = self.get_text(EDITOR)
        self.assertLess(text.index("Register by Friday"), text.index("हिंदी में"))
        self.assertLess(text.index("हिंदी में"), text.index("शुक्रवार"))
        self.assertTrue(AISuggestion.objects.get(id=row.id).used)
        self.shot("ann-hindi", at=EDITOR)

    def test_unavailable_shows_message(self) -> None:
        self.enable_ai()
        self.fake_json("/assist/draft", {"available": False, "reason": "off"})
        self.start()
        self.click("#ai-draft-open")
        self.type("#ai-notes", "Zonals 14 March, register by Friday")
        self.click("#ai-write")
        self.wait_for_text("AI drafting isn't available right now.", timeout=10)
        self.assert_element_absent("#ai-preview")
        self.click("#ai-draft-open")
        self.assert_element_absent('section[aria-label="AI helpers"] [role=status]')

    def test_dark_mode_preview(self) -> None:
        row = self.suggestion(AISuggestion.Kind.ANNOUNCEMENT_DRAFT)
        self.enable_ai()
        self.fake_json(
            "/assist/draft",
            {
                "available": True,
                "reason": None,
                "suggestion_id": row.id,
                "title": "Zonals are on 14 March",
                "html": "<p>Register by Friday.</p>",
            },
        )
        self.start()
        self.execute_script("document.documentElement.classList.add('dark')")
        self.click("#ai-draft-open")
        self.type("#ai-notes", "Zonals 14 March, register by Friday")
        self.click("#ai-write")
        self.wait_for_element("#ai-preview", timeout=10)
        self.assertEqual(
            "rgb(17, 24, 39)",
            self.execute_script(
                "return getComputedStyle(document.getElementById('ai-preview')).backgroundColor"
            ),
        )
        self.shot("ann-dark")

    def test_buttons_are_hidden_when_ai_is_off(self) -> None:
        self.fake_json("/ai/enabled", {"enabled": False})
        self.sign_in_as(self.staff)
        self.open(f"{APP_URL}/announcements/new")
        self.wait_for_element("#announcement-title", timeout=10)
        self.assert_element_absent("#ai-draft-open")
        self.assert_element_absent("#ai-hindi")
