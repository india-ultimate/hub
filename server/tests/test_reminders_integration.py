"""Email settings, the unsubscribe page and the director's reminders switch."""

import datetime
import os
from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.reminders import tokens
from server.reminders.models import PausedTournament, ReminderOptOut
from server.tests import test_ui
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament.models import Match, Tournament

SHOTS = os.environ.get("REMINDER_SHOTS", "")


@pytest.mark.django_db(transaction=True)
class TestRemindersIntegration(BaseCase):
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
        self.set_window_size(1280, 900)
        self.user = User.objects.create_user(
            "asha@example.com", "asha@example.com", "pw", first_name="Asha"
        )
        self.user.admin_teams.add(Team.objects.create(name="Goosebumps"))

    def nationals(self) -> Tournament:
        tournament = Tournament.objects.create(
            event=open_event(title="Nationals"), status=Tournament.Status.SCHEDULING
        )
        tournament.directors.add(self.user)
        # A timed first match adds the directors' "an hour before" row.
        start = datetime.datetime.combine(
            tournament.event.start_date, datetime.time(9), tzinfo=datetime.UTC
        )
        Match.objects.create(
            tournament=tournament,
            sequence_number=1,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
            time=start,
        )
        return tournament

    def shot(self, name: str) -> None:
        if SHOTS:
            self.driver.save_screenshot(f"{SHOTS}/{name}.png")

    def test_email_settings_toggle_persists(self) -> None:
        self.sign_in_as(self.user)
        self.open(f"{APP_URL}/settings/emails")
        self.assert_text("Email settings", "h1")
        self.assert_attribute("#pref-team_admin", "aria-checked", "true")
        self.click("#pref-team_admin")
        self.assert_text("Saved")
        self.assert_attribute("#pref-team_admin", "aria-checked", "false")
        self.assertTrue(ReminderOptOut.objects.filter(user=self.user, group="team_admin").exists())
        self.shot("email-settings-desktop")
        self.refresh()
        self.assert_attribute("#pref-team_admin", "aria-checked", "false")

    def test_unsubscribe_link_flow(self) -> None:
        token = tokens.mint(self.user, "team_admin")
        self.open(f"{APP_URL}/reminders/unsubscribe?t={token}")
        self.assert_text("Stop getting team admin reminders?")
        self.assertFalse(ReminderOptOut.objects.exists())
        self.shot("unsubscribe-desktop")
        self.click('button:contains("Turn off")')
        self.assert_text("Done. You won't get team admin reminders any more.")
        self.assertTrue(ReminderOptOut.objects.filter(user=self.user).exists())
        self.refresh()
        self.assert_text("Done. You won't get team admin reminders any more.")
        self.click('button:contains("Turn back on")')
        self.assert_text("Team admin reminders are back on.")
        self.assertFalse(ReminderOptOut.objects.exists())
        self.open(f"{APP_URL}/reminders/unsubscribe?t=nonsense")
        self.assert_text("This link doesn't work.")
        self.assert_element('a[href="/settings/emails"]')

    def test_announcement_emails_can_be_turned_off(self) -> None:
        self.sign_in_as(self.user)
        self.open(f"{APP_URL}/settings/emails")
        self.assert_text("News and updates from India Ultimate")
        self.assert_attribute("#pref-announcements", "aria-checked", "true")
        self.shot("email-settings-announcements")
        token = tokens.mint(self.user, "announcements")
        self.open(f"{APP_URL}/reminders/unsubscribe?t={token}")
        self.assert_text("Stop getting announcement emails?")
        self.shot("unsubscribe-announcements")
        self.click('button:contains("Turn off")')
        self.assert_text("Done. You won't get announcement emails any more.")
        self.assertTrue(
            ReminderOptOut.objects.filter(user=self.user, group="announcements").exists()
        )

    def test_director_can_pause_reminders(self) -> None:
        tournament = self.nationals()
        self.sign_in_as(self.user)
        self.open(f"{APP_URL}/tournament-manager")
        self.select_option_by_text("#tournaments", "Nationals")
        self.assert_text("Send reminders for this tournament")
        self.assert_text("Sent in the last 24 hours")
        self.scroll_to("#tournament-reminders-switch")
        self.shot("tournament-reminders-desktop")
        self.click("#tournament-reminders-switch")
        self.assert_attribute("#tournament-reminders-switch", "aria-checked", "false")
        self.assertTrue(PausedTournament.objects.filter(tournament=tournament).exists())

    def test_email_settings_phone_width(self) -> None:
        self.set_window_size(390, 844)
        self.sign_in_as(self.user)
        self.open(f"{APP_URL}/settings/emails")
        self.assert_element("#pref-playing")
        self.shot("email-settings-390")
        self.assertTrue(
            self.execute_script("return document.documentElement.scrollWidth <= innerWidth")
        )
        token = tokens.mint(self.user, "playing")
        self.open(f"{APP_URL}/reminders/unsubscribe?t={token}")
        self.assert_text("Stop getting player reminders?")
        self.shot("unsubscribe-390")
        self.assertTrue(
            self.execute_script("return document.documentElement.scrollWidth <= innerWidth")
        )
        self.click('button:contains("Turn off")')
        self.assert_text("Done.")
        self.shot("unsubscribe-done-390")
        self.assertTrue(
            self.execute_script("return document.documentElement.scrollWidth <= innerWidth")
        )
        self.open(f"{APP_URL}/reminders/unsubscribe?t=nonsense")
        self.assert_text("This link doesn't work.")
        self.shot("unsubscribe-badlink-390")
        self.assertTrue(
            self.execute_script("return document.documentElement.scrollWidth <= innerWidth")
        )

    def test_reminders_panel_phone_width(self) -> None:
        tournament = self.nationals()
        self.set_window_size(390, 844)
        self.sign_in_as(self.user)
        self.open(f"{APP_URL}/tournament-manager")
        self.select_option_by_text("#tournaments", "Nationals")
        self.assert_text("Send reminders for this tournament")
        self.scroll_to("#tournament-reminders-switch")
        self.shot("tournament-reminders-390")
        self.assert_text("Directors' readiness email")
        self.assert_text("Directors' check before the first match")
        self.assert_text(f"{tournament.event.start_date:%-d %b}, 8:00 am")
        self.scroll_to('//*[text()="Sent in the last 24 hours"]')
        self.shot("tournament-reminders-390-list")
        card = self.find_element("#tournament-reminders-switch").find_element(
            "xpath", "./ancestor::div[contains(@class, 'rounded-lg')][1]"
        )
        widths = self.execute_script(
            "return [arguments[0].scrollWidth, arguments[0].clientWidth]", card
        )
        self.assertLessEqual(widths[0], widths[1])
