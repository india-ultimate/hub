"""Closing times on forms, in a real browser."""

import datetime
from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.core.models import User
from server.forms.models import Form
from server.tests import test_ui
from server.tests.base import not_none
from server.tests.localserver import APP_URL, running_test_server
from server.utils import today

FIELDS = [{"key": "name", "label": "Name", "type": "text", "required": True, "options": []}]


def make_form(slug: str, closes_in_days: float | None, **fields: object) -> Form:
    now = datetime.datetime.now(datetime.UTC)
    closes_at = None if closes_in_days is None else now + datetime.timedelta(days=closes_in_days)
    return Form.objects.create(
        title=slug.title(), slug=slug, closes_at=closes_at, **{"fields": FIELDS, **fields}
    )


@pytest.mark.django_db(transaction=True)
class FormsClosingIntegration(BaseCase):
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

    def sign_in(self, staff: bool = False) -> None:
        user = User.objects.create_user(
            username="staff" if staff else "member",
            email="x@example.com",
            phone="1",
            is_staff=staff,
        )
        self.sign_in_as(user)

    def test_a_form_closing_tomorrow_shows_when_it_closes(self) -> None:
        make_form("soon", 1)
        self.sign_in()
        self.open(f"{APP_URL}/forms/soon")
        self.assert_element('button:contains("Submit")', timeout=30)
        self.assert_text("Send it before", "body", timeout=10)
        self.open(f"{APP_URL}/forms")
        self.assert_element('span:contains("Closes")', timeout=30)

    def test_a_form_closing_today_still_says_send_it_before(self) -> None:
        make_form("tonight", 10 / 1440)
        self.sign_in()
        self.open(f"{APP_URL}/forms/tonight")
        self.assert_element('button:contains("Submit")', timeout=30)
        self.assert_text("Send it before", "body", timeout=10)

    def test_a_form_past_its_closing_time_shows_closed_not_inactive(self) -> None:
        make_form("gone", -1)
        self.sign_in(staff=True)
        self.open(f"{APP_URL}/forms")
        self.assert_element('span:contains("Closed")', timeout=30)
        self.assert_element_absent('span:contains("Inactive")')

    def test_an_inactive_form_shows_inactive_and_no_closing_chip(self) -> None:
        make_form("off", 1, is_active=False)
        self.sign_in(staff=True)
        self.open(f"{APP_URL}/forms")
        self.assert_element('span:contains("Inactive")', timeout=30)
        self.assert_element_absent('span:contains("Closes")')

    def test_a_closed_form_has_no_submit_and_staff_can_reopen_it(self) -> None:
        make_form("gone", -1)
        self.sign_in(staff=True)
        self.open(f"{APP_URL}/forms/gone")
        self.assert_text("This form has closed", timeout=30)
        self.assert_element_absent('button:contains("Submit")')
        self.assert_text("Need more time?")
        self.assert_element('a:contains("Edit form")')

    def test_a_late_submit_shows_one_closed_message(self) -> None:
        form = make_form("late", 1)
        self.sign_in()
        self.open(f"{APP_URL}/forms/late")
        self.assert_element('button:contains("Submit")', timeout=30)
        self.type("input", "Asha")
        Form.objects.filter(pk=form.pk).update(
            closes_at=datetime.datetime.now(datetime.UTC) - datetime.timedelta(minutes=5)
        )
        self.click('button:contains("Submit")')
        self.assert_text("This form has closed", timeout=30)
        self.assert_text("before your answers arrived")
        self.assert_text("They weren't saved.")
        self.assert_element('a[href="/help"]:contains("ask for help")')
        self.assert_equal(
            self.execute_script("return document.activeElement.textContent"),
            "This form has closed",
        )
        self.assert_element("[role=alert].border-red-300:contains('before your answers arrived')")
        self.assert_equal(len(self.find_elements("h2:contains('This form has closed')")), 1)

    def test_a_form_left_open_swaps_to_closed_when_its_time_passes(self) -> None:
        self.sign_in()
        make_form("lingering", 30 / 86400)
        self.open(f"{APP_URL}/forms/lingering")
        self.assert_element('button:contains("Submit")', timeout=30)
        self.assert_text("This form has closed", timeout=60)
        self.assert_element('p[role="status"]:contains("stopped taking responses")')
        self.assert_text_not_visible("Closes", "body")
        self.assert_element_absent('button:contains("Submit")')
        self.assert_equal(self.execute_script("return document.activeElement.tagName"), "BODY")

    def test_the_success_message_stays_after_the_closing_time_passes(self) -> None:
        self.sign_in()
        form = make_form("justintime", 90 / 86400)
        self.open(f"{APP_URL}/forms/justintime")
        self.type("input", "Asha", timeout=30)
        self.click('button:contains("Submit")')
        self.assert_text("Submitted successfully", timeout=30)
        while datetime.datetime.now(datetime.UTC) <= not_none(
            Form.objects.get(pk=form.pk).closes_at
        ):
            self.sleep(1)
        self.sleep(2)
        self.assert_text("Submitted successfully")
        self.assert_text_not_visible("This form has closed")

    def test_a_member_is_not_offered_edit_on_a_closed_form(self) -> None:
        make_form("gone", -1)
        self.sign_in()
        self.open(f"{APP_URL}/forms/gone")
        self.assert_text("This form has closed", timeout=30)
        self.assert_element_absent('a:contains("Edit form")')

    def test_clear_closing_time_has_a_44px_touch_target(self) -> None:
        make_form("timed", 1)
        self.sign_in(staff=True)
        self.open(f"{APP_URL}/forms/timed/edit")
        self.wait_for_element('button:contains("Clear")', timeout=30)
        size = self.execute_script(
            "const r = [...document.querySelectorAll('button')]"
            ".find(b => b.textContent.trim() === 'Clear').getBoundingClientRect();"
            "return [r.width, r.height];"
        )
        self.assertGreaterEqual(min(size), 44)
        for field in ("date", "time"):
            self.assert_element(
                f'input[aria-label="Closing {field}"][aria-describedby="closing-help"]'
            )
        self.assert_element("p#closing-help")
        edit = (
            "const t = document.querySelector('input[aria-label=\"Closing time\"]');"
            "t.value = arguments[0]; t.dispatchEvent(new Event(arguments[1], {bubbles: true}));"
        )
        self.execute_script(edit, "", "input")
        self.assert_equal(self.get_value('input[aria-label="Closing time"]'), "")
        self.execute_script(edit, "10:30", "input")
        self.execute_script(edit, "10:30", "change")
        self.assert_equal(self.get_value('input[aria-label="Closing time"]'), "10:30")
        self.execute_script(edit, "", "input")
        self.execute_script(edit, "", "change")
        self.assert_equal(self.get_value('input[aria-label="Closing time"]'), "23:59")
        self.click('button:contains("Clear")')
        self.assert_equal(
            self.execute_script("return document.activeElement.getAttribute('aria-label')"),
            "Closing date",
        )

    def test_clearing_the_closing_time_and_saving_removes_it(self) -> None:
        form = make_form("clearme", 1)
        self.sign_in(staff=True)
        self.open(f"{APP_URL}/forms/clearme/edit")
        self.click('button:contains("Clear")', timeout=30)
        self.click('button:contains("Save changes")')
        self.wait_for_element('button:contains("Submit")', timeout=30)
        self.assert_text_not_visible("Send it before")
        form.refresh_from_db()
        self.assertIsNone(form.closes_at)

    def test_toggling_acceptance_twice_keeps_the_closing_time_and_sections(self) -> None:
        sections = [{"key": "s1", "title": "One", "description": "", "next": "submit"}]
        fields = [{"key": "q", "label": "Q", "type": "text", "required": True, "section": "s1"}]
        form = make_form("toggled", 1, sections=sections, fields=fields)
        closes_at = form.closes_at
        self.sign_in(staff=True)
        self.open(f"{APP_URL}/forms/toggled/responses")
        self.click('button:contains("Stop accepting responses")', timeout=30)
        self.click('button:contains("Resume accepting responses")', timeout=30)
        self.wait_for_element('button:contains("Stop accepting responses")', timeout=30)
        form.refresh_from_db()
        self.assertTrue(form.is_active)
        self.assertLess(abs(not_none(form.closes_at) - not_none(closes_at)).total_seconds(), 1)
        self.assertEqual(form.sections, sections)

    def test_extending_a_closed_form_reopens_it_on_the_cached_page(self) -> None:
        make_form("reopen", -1)
        self.sign_in(staff=True)
        self.open(f"{APP_URL}/forms/reopen")
        self.assert_text("This form has closed", timeout=30)
        self.click('a:contains("Edit form")')
        self.wait_for_element('input[aria-label="Closing date"]', timeout=30)
        later = f"{today() + datetime.timedelta(days=5):%Y-%m-%d}"
        self.execute_script(
            "const i = document.querySelector('input[aria-label=\"Closing date\"]');"
            "i.value = arguments[0]; i.dispatchEvent(new Event('input', {bubbles: true}));",
            later,
        )
        self.click('button:contains("Save changes")')
        self.wait_for_element('button:contains("Submit")', timeout=30)
        self.assert_text_not_visible("This form has closed")

    def test_a_title_only_save_keeps_the_closing_time_to_the_second(self) -> None:
        form = make_form("exact", 1)
        closes = (form.closes_at or datetime.datetime.now(datetime.UTC)).replace(
            second=30, microsecond=0
        )
        Form.objects.filter(pk=form.pk).update(closes_at=closes)
        self.sign_in(staff=True)
        self.open(f"{APP_URL}/forms/exact/edit")
        self.type("#form-title", "Exact (renamed)", timeout=30)
        self.click('button:contains("Save changes")')
        self.wait_for_element('button:contains("Submit")', timeout=30)
        form.refresh_from_db()
        self.assertEqual(form.title, "Exact (renamed)")
        self.assertEqual(form.closes_at, closes)

    def test_the_builder_warns_about_a_past_time_and_saves_it(self) -> None:
        form = make_form("later", None)
        self.sign_in(staff=True)
        self.open(f"{APP_URL}/forms/later/edit")
        self.wait_for_element('input[aria-label="Closing date"]', timeout=30)
        self.assert_element_absent("[role=status]")
        self.execute_script(
            "const i = document.querySelector('input[aria-label=\"Closing date\"]');"
            "i.value = '2020-01-02';"
            "i.dispatchEvent(new Event('input', {bubbles: true}));"
        )
        self.assert_text("This time has passed", "[role=status]", timeout=10)
        self.assertEqual(self.get_value('input[aria-label="Closing time"]'), "23:59")
        self.click('button:contains("Save changes")')
        self.assert_text("This form has closed", timeout=30)
        form.refresh_from_db()
        closes_at = not_none(form.closes_at)
        self.assertEqual(closes_at.isoformat(), "2020-01-02T18:29:00+00:00")
