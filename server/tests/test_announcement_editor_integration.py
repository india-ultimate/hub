"""Writing announcements in the Hub: the editor, the email panel and the committee switches."""

import datetime
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from PIL import Image
from seleniumbase import BaseCase

from server.announcements.models import Announcement
from server.committee.models import Committee, Role
from server.core.models import User
from server.forms.models import Form
from server.tests import test_ui
from server.tests.localserver import APP_URL, running_test_server
from server.utils import today

EDITOR = ".ProseMirror"


@pytest.mark.django_db(transaction=True)
class TestAnnouncementEditorIntegration(BaseCase):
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

    def setUp(self, masterqa_mode: bool = False) -> None:
        super().setUp()
        self.staff = User.objects.create_user(
            "staff@example.com", "staff@example.com", "pw", is_staff=True
        )
        self.meera = User.objects.create_user(
            "meera@example.com", "meera@example.com", "pw", first_name="Meera", last_name="Rao"
        )
        self.zonal = Committee.objects.create(
            name="Zonal", slug="zonal", order=99, can_post_announcements=True
        )
        Role.objects.create(
            committee=self.zonal,
            user=self.meera,
            title="Chair",
            is_chair=True,
            start_date=today() - datetime.timedelta(days=30),
        )

    def publish_as_meera(self) -> Announcement:
        return Announcement.objects.create(
            title="Zonal dates",
            content="<p>See you there</p>",
            author=self.meera,
            is_published=True,
        )

    def test_a_chair_writes_saves_a_draft_publishes_and_edits_a_post(self) -> None:
        self.sign_in_as(self.meera)
        self.open(f"{APP_URL}/announcements")
        self.click('a:contains("New announcement")')
        self.type("#announcement-title", "Zonal dates")
        self.click(EDITOR)
        self.click('button[aria-label="Bold"]')
        self.send_keys(EDITOR, "Bold start")
        self.click('button[aria-label="Bold"]')
        self.send_keys(EDITOR, " then plain")
        self.click('button[aria-label="Bulleted list"]')
        self.send_keys(EDITOR, "\none\ntwo")

        self.click('button:contains("Save draft")')
        self.wait_for_element('button:contains("Publish")', timeout=10)
        self.wait_for_element("#email-heading", timeout=10)  # the post exists now
        post = Announcement.objects.get(title="Zonal dates")
        self.assertFalse(post.is_published)
        self.assertEqual(post.author, self.meera)
        self.assertIn("<strong>Bold start</strong>", post.content)
        self.assertIn("<li>", post.content)

        self.click('button:contains("Publish")')
        self.click('dialog[open] button:contains("Publish")')
        self.wait_for_text("Zonal dates", "h1", timeout=10)
        post.refresh_from_db()
        self.assertTrue(post.is_published)

        self.click('a:contains("Edit")')
        self.type("#announcement-title", "Zonal dates, updated")
        self.click('button:contains("Save changes")')
        self.wait_for_text("Saved", timeout=10)
        post.refresh_from_db()
        self.assertEqual(post.title, "Zonal dates, updated")
        self.assertTrue(post.is_published)

    def test_only_staff_see_the_buttons_that_email_everyone(self) -> None:
        post = self.publish_as_meera()
        self.sign_in_as(self.staff)
        self.open(f"{APP_URL}/announcement/{post.slug}/edit")
        self.wait_for_element("#email-heading", timeout=10)
        self.assert_element('button:contains("Send to all users")')
        self.assert_element('button:contains("Send to members")')

        self.sign_in_as(self.meera)
        self.open(f"{APP_URL}/announcement/{post.slug}/edit")
        self.wait_for_element("#email-heading", timeout=10)
        self.assert_element('button:contains("Send a test to me")')
        self.assert_element_absent('button:contains("Send to all users")')
        self.assert_element_absent('button:contains("Send to members")')

    def test_staff_switch_on_a_committees_posting_and_delete_a_committee(self) -> None:
        self.zonal.can_post_announcements = False
        self.zonal.save()
        form = "form:has(#zonal-name)"
        self.sign_in_as(self.staff)
        self.open(f"{APP_URL}/committees/manage")
        self.click("#committees-tab")
        self.js_click(f'{form} input[role="switch"]')
        self.wait_for_text("Saved", timeout=10)
        self.zonal.refresh_from_db()
        self.assertTrue(self.zonal.can_post_announcements)

        self.click(f'{form} button:contains("Delete committee")')
        self.wait_for_text("1 current and 0 past roles", "dialog[open]", timeout=10)
        self.click('dialog[open] button:contains("Delete committee")')
        self.wait_for_element_absent("#zonal-name", timeout=10)
        self.assertFalse(Committee.objects.filter(slug="zonal").exists())

    def test_applying_a_link_does_not_save_the_post(self) -> None:
        post = self.publish_as_meera()
        self.sign_in_as(self.meera)
        self.open(f"{APP_URL}/announcement/{post.slug}/edit")
        self.wait_for_element("#announcement-title", timeout=10)
        self.click(EDITOR)
        self.send_keys(EDITOR, " unreviewed")
        self.click('button[aria-label="Link"]')
        self.type("#link-url", "https://example.com/dates")
        self.click('button:contains("Apply")')
        self.wait_for_element_absent("#link-url", timeout=5)
        self.assert_element(f'{EDITOR} a[href="https://example.com/dates"]')
        self.sleep(1)
        post.refresh_from_db()
        self.assertEqual(post.content, "<p>See you there</p>")

    def test_an_uploaded_image_takes_a_description(self) -> None:
        self.sign_in_as(self.meera)
        self.open(f"{APP_URL}/announcements/new")
        self.type("#announcement-title", "Photos")
        self.click(EDITOR)
        self.send_keys(EDITOR, "Look")
        with TemporaryDirectory() as folder:
            path = Path(folder) / "team.png"
            Image.new("RGB", (20, 20), "blue").save(path)
            self.choose_file("#image-file", str(path))
            # The browser reads the file as it uploads: keep it until then.
            self.wait_for_element("#image-alt", timeout=10)
        self.type("#image-alt", "Team photo")
        self.click('button:contains("Save draft")')
        self.wait_for_element("#email-heading", timeout=10)
        self.assertIn('alt="Team photo"', Announcement.objects.get(title="Photos").content)

    def test_someone_who_cannot_post_is_refused(self) -> None:
        asha = User.objects.create_user("asha@example.com", "asha@example.com", "pw")
        self.sign_in_as(asha)
        self.open(f"{APP_URL}/announcements/new")
        self.wait_for_text("you do not have access", timeout=10)
        self.assert_element_absent("#announcement-title")

    def test_a_post_with_formatting_the_editor_would_drop_shows_a_notice_first(self) -> None:
        post = self.publish_as_meera()
        post.content = '<p style="color:red">Hi</p><video src="https://example.com/a.mp4"></video>'
        post.save()
        self.sign_in_as(self.staff)
        self.open(f"{APP_URL}/announcement/{post.slug}/edit")
        self.wait_for_text("formatting the Hub editor can't keep", timeout=10)
        self.assert_element(f'a[href="/admin/server/announcement/{post.id}/change/"]')
        self.assert_element_absent("#announcement-title")
        self.click('button:contains("Continue here")')
        self.wait_for_element("#announcement-title", timeout=5)

    def test_leaving_with_unsaved_changes_asks_first(self) -> None:
        self.sign_in_as(self.meera)
        self.open(f"{APP_URL}/announcements/new")
        self.type("#announcement-title", "Half written")
        self.click('a:contains("Back")')
        self.wait_for_text("Leave without saving?", "dialog[open]", timeout=5)
        self.click('dialog[open] button:contains("Cancel")')
        self.assert_element("#announcement-title")
        self.click('a:contains("Back")')
        self.click('dialog[open] button:contains("Leave")')
        self.wait_for_text("Announcements", "h1", timeout=10)
        self.assertFalse(Announcement.objects.filter(title="Half written").exists())

    def test_each_image_keeps_its_own_description(self) -> None:
        self.sign_in_as(self.meera)
        self.open(f"{APP_URL}/announcements/new")
        self.type("#announcement-title", "Two photos")
        self.click(EDITOR)
        self.send_keys(EDITOR, "Look")
        with TemporaryDirectory() as folder:
            for name, alt in (("a.png", "First"), ("b.png", "Second")):
                path = Path(folder) / name
                Image.new("RGB", (20, 20), "blue").save(path)
                before = len(self.find_elements(f"{EDITOR} img"))
                self.choose_file("#image-file", str(path))
                self.wait_for_element(f"{EDITOR} img.ProseMirror-selectednode", timeout=10)
                for _ in range(20):
                    if len(self.find_elements(f"{EDITOR} img")) > before:
                        break
                    self.sleep(0.5)
                self.assert_equal(self.get_value("#image-alt"), "")
                self.type("#image-alt", alt)
        self.find_elements(f"{EDITOR} img")[0].click()
        self.assert_equal(self.get_value("#image-alt"), "First")
        self.click('button:contains("Save draft")')
        self.wait_for_element("#email-heading", timeout=10)
        content = Announcement.objects.get(title="Two photos").content
        self.assertIn('alt="First"', content)
        self.assertIn('alt="Second"', content)

    def test_an_uploaded_video_goes_in_the_post(self) -> None:
        self.sign_in_as(self.meera)
        self.open(f"{APP_URL}/announcements/new")
        self.type("#announcement-title", "How to merge accounts")
        self.click(EDITOR)
        self.send_keys(EDITOR, "Watch")
        with TemporaryDirectory() as folder:
            path = Path(folder) / "merge.mp4"
            path.write_bytes(b"\x00\x00\x00\x18ftypmp42")
            self.choose_file("#video-file", str(path))
            # The browser reads the file as it uploads: keep it until then.
            self.wait_for_element(f"{EDITOR} video", timeout=10)
        self.click('button:contains("Save draft")')
        self.wait_for_element("#email-heading", timeout=10)
        content = Announcement.objects.get(title="How to merge accounts").content
        self.assertIn("<video", content)
        self.assertIn("announcement_videos/", content)
        self.assertIn("controls", content)

    def set_date(self, row: int, day: str) -> None:
        self.execute_script(
            "const e = document.querySelectorAll('input[aria-label^=\"Date\"]')[arguments[0]];"
            "e.value = arguments[1]; e.dispatchEvent(new Event('input', {bubbles: true}));",
            row,
            day,
        )

    def test_a_label_without_a_date_is_an_error_under_the_row(self) -> None:
        post = self.publish_as_meera()
        self.sign_in_as(self.meera)
        self.open(f"{APP_URL}/announcement/{post.slug}/edit")
        self.click('button:contains("Add a date")', timeout=30)
        self.find_element('input[aria-label^="What happens"]').send_keys("Squads due")
        self.click('button:contains("Save changes")')
        self.wait_for_text("Pick a date for this row.", '[role="alert"]', timeout=5)
        self.assert_element('input[aria-label^="Date"][aria-invalid="true"]')
        self.assert_element('input[aria-describedby="key-date-error-0"] + p#key-date-error-0')
        post.refresh_from_db()
        self.assertEqual(post.key_dates, [])

    def test_add_a_date_stops_at_twenty_rows(self) -> None:
        post = self.publish_as_meera()
        self.sign_in_as(self.meera)
        self.open(f"{APP_URL}/announcement/{post.slug}/edit")
        self.click('button:contains("Add a date")', timeout=30)
        self.execute_script(
            "const b = [...document.querySelectorAll('button')]"
            ".find(b => b.textContent.includes('Add a date'));"
            "for (let i = 0; i < 19; i++) b.click();"
        )
        self.assert_element('button:contains("Add a date")[disabled]')
        self.assert_text("You can add up to 20 dates.")
        self.assert_equal(len(self.find_elements('input[aria-label^="Date"]')), 20)

    def test_changing_the_button_link_replaces_the_stale_linked_row(self) -> None:
        form = Form.objects.create(
            title="Interest form",
            slug="interest",
            closes_at=datetime.datetime(2026, 11, 30, 9, 0, tzinfo=datetime.UTC),
        )
        post = self.publish_as_meera()
        url = f"https://hub.indiaultimate.org/forms/{form.slug}"
        post.action_text = "Fill it"
        post.action_url = url
        post.save()
        self.sign_in_as(self.meera)
        self.open(f"{APP_URL}/announcement/{post.slug}/edit")
        self.wait_for_text("Interest form closes · from the linked form", timeout=10)
        self.type("#action-url", "https://example.com/other")
        self.assert_text("The linked form's closing date updates when you save.")
        self.assert_text_not_visible("from the linked form")
        self.type("#action-url", url)
        self.assert_text("Interest form closes · from the linked form")
        self.assert_text_not_visible("updates when you save")

    def test_key_dates_round_trip(self) -> None:
        form = Form.objects.create(
            title="Interest form",
            slug="interest",
            closes_at=datetime.datetime(2026, 11, 30, 9, 0, tzinfo=datetime.UTC),
        )
        post = self.publish_as_meera()
        post.action_text = "Fill it"
        post.action_url = f"https://hub.indiaultimate.org/forms/{form.slug}"
        post.save()
        self.sign_in_as(self.meera)
        self.open(f"{APP_URL}/announcement/{post.slug}/edit")
        self.wait_for_text("Interest form closes · from the linked form", timeout=10)
        self.click('button:contains("Add a date")')
        self.click('button:contains("Add a date")')
        self.click('button:contains("Add a date")')
        self.set_date(0, "2026-12-18")
        self.set_date(1, "2026-12-01")
        self.set_date(2, "2027-03-12")
        labels = 'input[aria-label^="What happens"]'
        fields = self.find_elements(labels)
        fields[0].send_keys("Bid allocations announced")
        fields[1].send_keys("Minimum roster due")
        self.click('button:contains("Save changes")')
        self.wait_for_text("Say what happens on this date.", '[role="alert"]', timeout=5)
        self.assert_element(f'{labels}[aria-invalid="true"]')
        self.assert_element(f'{labels}[aria-describedby="key-label-error-2"] + p#key-label-error-2')
        post.refresh_from_db()
        self.assertEqual(post.key_dates, [])

        self.find_elements(labels)[2].send_keys("Last day")
        self.click('button:contains("Save changes")')
        self.wait_for_text("Saved", timeout=10)
        self.assert_equal(
            [e.get_attribute("value") for e in self.find_elements('input[aria-label^="Date"]')],
            ["2026-12-01", "2026-12-18", "2027-03-12"],
        )
        post.refresh_from_db()
        self.assertEqual(
            post.key_dates,
            [
                {"date": "2026-12-01", "label": "Minimum roster due"},
                {"date": "2026-12-18", "label": "Bid allocations announced"},
                {"date": "2027-03-12", "label": "Last day"},
            ],
        )

        self.open(f"{APP_URL}/announcement/{post.slug}/edit")
        self.wait_for_element(labels, timeout=10)
        self.assert_equal(
            [e.get_attribute("value") for e in self.find_elements(labels)],
            ["Minimum roster due", "Bid allocations announced", "Last day"],
        )
        self.assert_text("30 Nov 2026")
        names = self.execute_script(
            "return [...document.querySelectorAll('fieldset input')]"
            ".map(e => e.getAttribute('aria-label'))"
        )
        self.assert_equal(len(names), len(set(names)))
        self.assert_true(all("row" in n for n in names))
        self.click('button[aria-label="Remove Minimum roster due"]')
        self.assert_equal(
            self.execute_script("return document.activeElement.getAttribute('aria-label')"),
            "Date, row 1",
        )
        self.click('button[aria-label="Remove Last day"]')
        self.assert_equal(
            self.execute_script("return document.activeElement.textContent.trim()"),
            "Add a date",
        )
        self.click('button:contains("Save changes")')
        self.wait_for_text("Saved", timeout=10)
        post.refresh_from_db()
        self.assertEqual(len(post.key_dates), 1)

    def test_key_dates_show_on_the_post_and_the_next_one_in_the_list(self) -> None:
        post = self.publish_as_meera()
        post.key_dates = [
            {"date": str(today() - datetime.timedelta(days=5)), "label": "Interest form closes"},
            {"date": str(today() + datetime.timedelta(days=12)), "label": "Bids announced"},
        ]
        post.save()
        self.sign_in_as(self.staff)
        self.open(f"{APP_URL}/announcement/{post.slug}")
        self.wait_for_text("Key dates", "h2", timeout=10)
        self.assert_text("Passed", "ol")
        self.assert_text("In 12 days", "ol")
        soon = today() + datetime.timedelta(days=12)
        spoken = self.execute_script(
            "return [...document.querySelectorAll('ol li .sr-only')].map(e => e.textContent)"
        )
        self.assertIn(f"{soon.day} {soon:%b} {soon.year}", " ".join(spoken))
        self.assertEqual(1, " ".join(spoken).count("Next up:"))
        self.open(f"{APP_URL}/announcements")
        self.wait_for_text("Next: Bids announced", timeout=10)

    def test_a_members_only_post_shows_a_non_member_no_key_dates(self) -> None:
        post = self.publish_as_meera()
        post.is_members_only = True
        post.key_dates = [{"date": str(today() + datetime.timedelta(days=3)), "label": "Secret"}]
        post.save()
        asha = User.objects.create_user("asha@example.com", "asha@example.com", "pw")
        self.sign_in_as(asha)
        self.open(f"{APP_URL}/announcement/{post.slug}")
        self.wait_for_text("This announcement is for members only.", timeout=10)
        self.assert_element_absent("#key-dates-heading")
        self.open(f"{APP_URL}/announcements")
        self.wait_for_text("Zonal dates", timeout=10)
        self.assert_text_not_visible("Next: Secret")
