"""The calendar page, in a real browser."""

import datetime
from contextlib import ExitStack

import pytest
import requests
from selenium.webdriver.common.keys import Keys
from seleniumbase import BaseCase

from server.announcements.models import Announcement
from server.core.models import Team, User
from server.forms.models import Form
from server.tests import test_ui
from server.tests.base import create_player
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_following_integration import BLOCK_STORAGE
from server.tests.test_payment_accounts import open_event
from server.tests.test_schedule_ux_integration import FROZEN_CLOCK, IST, NOON, at, preload
from server.tournament.models import Match, Registration, Tournament, TournamentField
from server.utils import today

DIALOG = "dialog[open]"
LABEL = "p[aria-live=polite].font-display"
LIST = "section[aria-label=Calendar]"


def month_start(offset: int = 0) -> datetime.date:
    first = today().replace(day=1)
    for _ in range(abs(offset)):
        first = (
            first + datetime.timedelta(days=32)
            if offset > 0
            else first - datetime.timedelta(days=1)
        ).replace(day=1)
    return first


def label(offset: int = 0) -> str:
    return month_start(offset).strftime("%B %Y")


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
        self.assertIn("/login?redirect=%2Fcalendar%3Fview%3Dlist", link)
        self.assert_text(
            "Every tournament, deadline and election on Hub shows up in the calendar app",
            DIALOG,
        )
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

    def wait_for_url_without(self, text: str) -> None:
        for _ in range(40):
            if text not in self.get_current_url():
                return
            self.sleep(0.25)
        self.assertNotIn(text, self.get_current_url())

    def test_a_match_link_clears_a_team_filter_that_hides_the_match(self) -> None:
        matches = self.make_long_tournament()
        target = matches[-1]
        other = Team.objects.create(name="Long Other")
        target.tournament.teams.add(other)
        self.open(f"{APP_URL}/tournaments")
        self.wait_for_element("h1", timeout=30)
        before = self.execute_script("return history.length")
        self.open_schedule(matches, f"?match={target.pk}&team={other.slug}")
        self.wait_for_element(f"[id='{target.pk}'].\\!bg-field-indigo-50", timeout=30)
        self.wait_for_url_without("team=")
        self.assertEqual(self.execute_script("return history.length"), before + 1)
        visible = self.execute_script(
            "const r = document.getElementById(arguments[0]).getBoundingClientRect();"
            "return r.top >= 0 && r.bottom <= window.innerHeight",
            str(target.pk),
        )
        self.assertTrue(visible)
        self.select_option_by_text("#team-filter", other.name)
        self.wait_for_element_absent(f"[id='{target.pk}']", timeout=10)
        self.assertIn(f"team={other.slug}", self.get_current_url())

    def test_the_schedule_without_a_match_link_opens_on_today(self) -> None:
        matches = self.make_long_tournament()
        self.open_schedule(matches)
        self.wait_for_element("[id='2-tab'].text-white", timeout=30)
        self.assert_element_absent("[id='4-tab'].text-white")

    def test_an_unknown_match_link_opens_on_today(self) -> None:
        matches = self.make_long_tournament()
        self.open_schedule(matches, "?match=999999")
        self.wait_for_element("[id='2-tab'].text-white", timeout=30)

    def open_calendar(self, query: str = "", width: int = 390) -> None:
        preload(self, FROZEN_CLOCK.format(ms=int((at(NOON) - IST).timestamp() * 1000)))
        self.set_window_size(width, 900)
        self.open(f"{APP_URL}/calendar{query}")

    def make_public_tournament(self, title: str = "Public Open") -> Tournament:
        day = today()
        event = open_event(
            title=title,
            type="OPN",
            start_date=day,
            end_date=day,
            team_registration_end_date=day,
            player_registration_end_date=day,
        )
        return Tournament.objects.create(event=event, status=Tournament.Status.SCHEDULING)

    def test_anonymous_sees_a_tournament_and_a_deadline(self) -> None:
        tournament = self.make_public_tournament()
        self.open_calendar("?view=list")
        self.wait_for_element(
            f'{LIST} button[data-id="tournament-{tournament.event.pk}"]', timeout=30
        )
        self.assert_text("Public Open", LIST)
        self.assert_text("Team registration closes", LIST)
        self.assert_element_absent('button[role="switch"]')

    def test_only_mine_keeps_my_match_with_its_field(self) -> None:
        mine = self.make_match()
        other = Match.objects.create(
            tournament=mine.tournament,
            team_1=Team.objects.create(name="Other Lions"),
            team_2=Team.objects.create(name="Other Tigers"),
            field=mine.field,
            time=at(NOON + 3),
            sequence_number=2,
            placeholder_seed_1=3,
            placeholder_seed_2=4,
            duration_mins=75,
            status=Match.Status.SCHEDULED,
        )
        self.open_calendar("?view=list&mine=0")
        self.wait_for_element("#calendar-follow", timeout=30)
        self.execute_script(
            f"localStorage.setItem('follow:{mine.tournament.event.slug}', '[{other.team_1_id}]')"
        )
        self.open(f"{APP_URL}/calendar?view=list&mine=0")
        mine_row = f'{LIST} button[data-id="match-{mine.pk}"]'
        other_row = f'{LIST} button[data-id="match-{other.pk}"]'
        switch = 'button[role="switch"]'
        self.wait_for_element(other_row, timeout=30)
        self.assert_element(mine_row)
        self.assertEqual(self.get_attribute(switch, "aria-checked"), "false")
        self.click(switch)
        self.wait_for_element_absent(other_row, timeout=10)
        self.assertEqual(self.get_attribute(switch, "aria-checked"), "true")
        self.assert_text("Field 1", mine_row)
        self.assertIn("mine=1", self.get_current_url())

    def test_month_navigation_follows_the_browser_history(self) -> None:
        self.make_public_tournament()
        self.open_calendar("?view=list")
        self.assert_text(label(), LABEL, timeout=30)
        self.click('button[aria-label="Next month"]')
        self.assert_text(label(1), LABEL, timeout=10)
        self.assertIn(f"month={month_start(1):%Y-%m}", self.get_current_url())
        self.assert_text("Nothing scheduled yet", timeout=10)
        self.assert_element_absent(LIST)
        self.click('button[aria-label="Previous month"]')
        self.click('button[aria-label="Previous month"]')
        self.assert_text(label(-1), LABEL, timeout=10)
        self.go_back()
        self.assert_text(label(), LABEL, timeout=10)
        self.assertNotIn("month=", self.get_current_url())
        self.wait_for_element(LIST, timeout=10)
        self.assert_text("Public Open", LIST)

    def test_today_returns_from_another_month(self) -> None:
        self.make_public_tournament()
        self.open_calendar("?view=list")
        self.wait_for_element("[data-cal-today]", timeout=30)
        self.click('button[aria-label="Next month"]')
        self.assert_text(label(1), LABEL, timeout=10)
        self.click('button:contains("Today")')
        self.assert_text(label(), LABEL, timeout=10)
        self.wait_for_element('button[aria-label*=", today"] [data-cal-today]', timeout=10)
        self.assert_text("Public Open", LIST)
        self.assertNotIn("month=", self.get_current_url())

    def test_tapping_an_item_opens_the_tournament(self) -> None:
        tournament = self.make_public_tournament()
        slug = tournament.event.slug
        self.open_calendar("?view=list")
        row = f'button[data-id="tournament-{tournament.event.pk}"]'
        self.wait_for_element(row, timeout=30)
        self.click(row)
        self.wait_for_element(DIALOG, timeout=10)
        self.assert_text("Public Open", f"{DIALOG} h2")
        self.click(f'{DIALOG} a:contains("Open tournament")')
        self.wait_for_element('button:contains("Add to calendar")', timeout=30)
        self.assertTrue(self.get_current_url().endswith(f"/tournament/{slug}"))

    def test_a_garbage_query_falls_back_to_the_defaults(self) -> None:
        self.make_public_tournament()
        self.open_calendar("?month=abc&show=bogus&view=x&day=2026-02-31&mine=zzz")
        self.assert_text(label(), LABEL, timeout=30)
        self.wait_for_element(LIST, timeout=10)
        self.assert_text("Public Open", LIST)
        self.assert_text("Team registration closes", LIST)
        self.assertEqual(
            self.get_attribute(
                '[role=group][aria-label=Show] button:contains("All")', "aria-pressed"
            ),
            "true",
        )
        self.assert_element_absent(DIALOG)

    def test_blocked_storage_still_loads_the_calendar(self) -> None:
        self.make_public_tournament()
        preload(self, BLOCK_STORAGE)
        self.open_calendar("?view=list")
        self.wait_for_element(LIST, timeout=30)
        self.assert_text("Public Open", LIST)
        self.click("#calendar-follow")
        self.wait_for_element(f"{DIALOG} code", timeout=10)

    def test_a_tournament_across_two_months_shows_in_both(self) -> None:
        first = month_start()
        event = open_event(
            title="Bridge Open",
            type="OPN",
            start_date=first - datetime.timedelta(days=8),
            end_date=first + datetime.timedelta(days=1),
        )
        Tournament.objects.create(event=event, status=Tournament.Status.SCHEDULING)
        self.open_calendar(width=1280)
        bar = '[data-cal-bar="tournament"]'
        self.assert_text(label(), LABEL, timeout=30)
        self.wait_for_element(bar, timeout=30)
        self.assert_text("Bridge Open", bar)
        self.assertTrue(self.get_text(bar).startswith("\u2039"))
        self.click('button[aria-label="Previous month"]')
        self.assert_text(label(-1), LABEL, timeout=10)
        self.wait_for_element(bar, timeout=10)
        self.assert_text("Bridge Open", bar)
        self.assertFalse(self.get_text(bar).startswith("\u2039"))

    def make_closing_form(self) -> Form:
        return Form.objects.create(
            title="Kit Order",
            slug="kit-order",
            fields=[
                {"key": "name", "label": "Name", "type": "text", "required": True, "options": []}
            ],
            closes_at=at(NOON) - IST + datetime.timedelta(days=3),
        )

    def test_the_announcements_chip_shows_only_key_dates(self) -> None:
        author = User.objects.create(username="a@x.com", email="a@x.com", is_staff=True)
        Announcement.objects.create(
            title="Nationals Update",
            slug="nationals-update",
            content="x",
            author=author,
            is_published=True,
            key_dates=[{"date": today().isoformat(), "label": "Rosters lock"}],
        )
        self.make_public_tournament()
        self.open_calendar("?view=list")
        self.wait_for_element(f"{LIST} button", timeout=30)
        self.assert_text("Public Open", LIST)
        self.click('button[aria-pressed]:contains("Announcements")')
        self.assert_text("Rosters lock", LIST, timeout=10)
        self.assert_text("From Nationals Update", LIST)
        self.assert_text_not_visible("Public Open", LIST)

    def test_a_form_closing_soon_is_filled_after_the_user_submits_it(self) -> None:
        form = self.make_closing_form()
        user = User.objects.create_user(username="m", email="m@example.com", phone="1")
        self.sign_in_as(user)
        # The list shows one month: from the 29th, three days on is the next one
        closes = (today() + datetime.timedelta(days=3)).strftime("%Y-%m")
        self.open_calendar(f"?view=list&month={closes}")
        row = f'{LIST} button[data-id="form_closes-{form.pk}"]'
        self.wait_for_element(row, timeout=30)
        self.assert_text("3 days", row)
        self.assert_text("Form closes 12 pm", row)
        self.assert_text_not_visible("Filled", row)
        label = self.get_attribute(row, "aria-label")
        self.assertTrue(label.startswith(f"Form: {form.title}, "), label)
        self.assertTrue(label.endswith(", closes 12 pm"), label)
        self.assertEqual(label.count("closes"), 1, label)
        self.click(row)
        self.assert_text("Fill in the form", DIALOG, timeout=10)
        self.assert_text(", 12 pm · 3 days left", DIALOG)
        self.click(f'{DIALOG} a:contains("Fill in the form")')
        self.type('input[type="text"]', "Asha", timeout=30)
        self.click('button:contains("Submit")')
        self.assert_text("Thank", "body", timeout=30)
        self.go_back()
        self.wait_for_element(row, timeout=30)
        self.assert_text("Filled", row)
        self.assertTrue(self.get_attribute(row, "aria-label").endswith(", closes 12 pm, filled"))
        self.click(row)
        self.assert_text("See your response", DIALOG, timeout=10)
