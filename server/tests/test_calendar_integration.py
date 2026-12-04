"""The calendar page, in a real browser."""

import datetime
from contextlib import ExitStack

import pytest
import requests
from selenium.webdriver.common.keys import Keys
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.tests import test_ui
from server.tests.base import create_player
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tests.test_schedule_ux_integration import FROZEN_CLOCK, IST, NOON, at, preload
from server.tournament.models import Match, Registration, Tournament, TournamentField
from server.utils import today

DIALOG = "dialog[open]"


@pytest.mark.django_db(transaction=True)
class TestCalendarIntegration(BaseCase):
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

    def make_match(self) -> Match:
        day = today()
        event = open_event(
            title="Calendar Open",
            type="OPN",
            start_date=day,
            end_date=day + datetime.timedelta(days=1),
        )
        tournament = Tournament.objects.create(event=event, status=Tournament.Status.SCHEDULING)
        field = TournamentField.objects.create(name="Field 1", tournament=tournament)
        one = Team.objects.create(name="Calendar Thunder")
        two = Team.objects.create(name="Calendar Monsoon")
        user = User.objects.create(username="cal", first_name="Cal", last_name="Player")
        Registration.objects.create(event=event, team=one, player=create_player(user))
        self.sign_in_as(user)
        return Match.objects.create(
            tournament=tournament,
            team_1=one,
            team_2=two,
            field=field,
            time=at(NOON + 1),
            sequence_number=1,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
            duration_mins=75,
            status=Match.Status.SCHEDULED,
        )

    def test_a_row_opens_its_panel_and_escape_closes_it(self) -> None:
        match = self.make_match()
        self.open(f"{APP_URL}/calendar?view=list")
        row = f'button[data-id="match-{match.pk}"]'
        for close in (Keys.ESCAPE, "button"):
            self.wait_for_element(row, timeout=30)
            self.click(row)
            self.wait_for_element(DIALOG, timeout=10)
            self.assert_text("Calendar Thunder vs Calendar Monsoon", f"{DIALOG} h2")
            self.assert_element(f'{DIALOG} a:contains("Open the schedule")')
            if close == "button":
                self.click(f'{DIALOG} button[aria-label="Close"]')
            else:
                self.send_keys("body", close)
            self.wait_for_element_not_visible(DIALOG, timeout=10)
            self.assertEqual(self.execute_script("return location.hash"), "")

    def test_following_gives_a_working_link_and_reset_retires_it(self) -> None:
        self.make_match()
        self.open(f"{APP_URL}/calendar?view=list")
        self.wait_for_element("#calendar-follow", timeout=30)
        self.click("#calendar-follow")
        code = f"{DIALOG} code"
        self.wait_for_element(code, timeout=10)
        self.assert_text("/api/calendar/feeds/me/", code, timeout=10)
        old = self.get_text(code)
        response = requests.get(old, timeout=10)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.text.startswith("BEGIN:VCALENDAR"))
        self.click(f'{DIALOG} button:contains("Reset link")')
        self.click(f'{DIALOG} {DIALOG} button:contains("Reset link")')
        self.assert_text("New link ready", DIALOG, timeout=10)
        self.assertNotEqual(self.get_text(code), old)
        self.assertEqual(requests.get(old, timeout=10).status_code, 404)

    def test_signed_out_follows_the_whole_hub_feed(self) -> None:
        self.open(f"{APP_URL}/calendar?view=list")
        self.wait_for_element("#calendar-follow", timeout=30)
        self.click("#calendar-follow")
        code = f"{DIALOG} code"
        self.wait_for_element(code, timeout=10)
        url = self.get_text(code)
        self.assertTrue(url.endswith("/api/calendar/feeds/all.ics"))
        self.assert_element_absent(f'{DIALOG} button:contains("Reset link")')
        link = self.get_attribute(f'{DIALOG} a:contains("Sign in to follow")', "href")
        self.assertIn("/login?redirect=", link)
        self.assertTrue(requests.get(url, timeout=10).text.startswith("BEGIN:VCALENDAR"))

    def test_the_tournament_page_adds_its_own_feed(self) -> None:
        match = self.make_match()
        slug = match.tournament.event.slug
        self.open(f"{APP_URL}/tournament/{slug}")
        self.wait_for_element('button:contains("Add to calendar")', timeout=30)
        self.click('button:contains("Add to calendar")')
        code = f"{DIALOG} code"
        self.wait_for_element(code, timeout=10)
        self.assert_text("Add Calendar Open to your calendar", DIALOG)
        self.assert_text(
            "Every match and deadline for Calendar Open shows up in the calendar app",
            DIALOG,
        )
        url = self.get_text(code)
        self.assertTrue(url.endswith(f"/api/calendar/feeds/tournament/{slug}.ics"), url)
        self.assertTrue(requests.get(url, timeout=10).text.startswith("BEGIN:VCALENDAR"))

    def test_the_dashboard_links_to_your_calendar(self) -> None:
        self.make_match()
        self.open(f"{APP_URL}/dashboard")
        link = 'a:contains("Your calendar")'
        self.wait_for_element(link, timeout=30)
        self.assertTrue(self.get_attribute(link, "href").endswith("/calendar?mine=1"))

    def make_long_tournament(self) -> list[Match]:
        day = today()
        event = open_event(
            title="Long Open",
            type="OPN",
            start_date=day - datetime.timedelta(days=1),
            end_date=day + datetime.timedelta(days=2),
        )
        tournament = Tournament.objects.create(event=event, status=Tournament.Status.SCHEDULING)
        field = TournamentField.objects.create(name="Field 1", tournament=tournament)
        one = Team.objects.create(name="Long Thunder")
        two = Team.objects.create(name="Long Monsoon")
        last = day + datetime.timedelta(days=2)
        return [
            Match.objects.create(
                tournament=tournament,
                team_1=one,
                team_2=two,
                field=field,
                time=datetime.datetime.combine(
                    last, datetime.time(8 + number), tzinfo=datetime.UTC
                ),
                sequence_number=number,
                placeholder_seed_1=1,
                placeholder_seed_2=2,
                duration_mins=60,
                status=Match.Status.SCHEDULED,
            )
            for number in range(1, 10)
        ]

    def open_schedule(self, matches: list[Match], query: str = "") -> None:
        slug = matches[0].tournament.event.slug
        preload(self, FROZEN_CLOCK.format(ms=int((at(NOON) - IST).timestamp() * 1000)))
        self.set_window_size(1280, 500)
        self.open(f"{APP_URL}/tournament/{slug}/schedule{query}")

    def test_a_match_link_opens_its_day_and_scrolls_to_it(self) -> None:
        matches = self.make_long_tournament()
        target = matches[-1]
        self.open_schedule(matches, f"?match={target.pk}")
        self.wait_for_element(f"[id='{target.pk}']", timeout=30)
        event = target.tournament.event
        if target.time is None:
            raise ValueError("the target match has no time")
        tab = (target.time.date() - event.start_date).days + 1
        self.assert_element(f"[id='{tab}-tab'].text-white")
        self.wait_for_element(f"[id='{target.pk}'].\\!bg-field-indigo-50", timeout=10)
        visible = self.execute_script(
            "const r = document.getElementById(arguments[0]).getBoundingClientRect();"
            "return r.top >= 0 && r.bottom <= window.innerHeight",
            str(target.pk),
        )
        self.assertTrue(visible)

    def test_the_schedule_without_a_match_link_opens_on_today(self) -> None:
        matches = self.make_long_tournament()
        self.open_schedule(matches)
        self.wait_for_element("[id='2-tab'].text-white", timeout=30)
        self.assert_element_absent("[id='4-tab'].text-white")

    def test_an_unknown_match_link_opens_on_today(self) -> None:
        matches = self.make_long_tournament()
        self.open_schedule(matches, "?match=999999")
        self.wait_for_element("[id='2-tab'].text-white", timeout=30)
