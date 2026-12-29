"""An over-limit roster page, and the new-ticket form its button opens."""

import os

import pytest
from django.contrib.auth.models import Permission

from server.core.models import Player
from server.tests import test_ui
from server.tests.localserver import APP_URL
from server.tests.test_registration_integration import RegistrationPageCase
from server.ticket.actions.money import REFUND_PERMISSIONS
from server.ticket.actions.runner import prepare
from server.ticket.models import Ticket, TicketCategory
from server.tournament.models import Event, Registration
from server.transaction.models import RazorpayTransaction, RazorpayTransactionPlayer

SHOTS = os.environ.get("LIMITS_SHOTS", "")


@pytest.mark.django_db(transaction=True)
class TestRosterLimitIntegration(RegistrationPageCase):
    def shot(self, name: str) -> None:
        if SHOTS:
            os.makedirs(SHOTS, exist_ok=True)
            self.driver.save_screenshot(f"{SHOTS}/{name}.png")

    def over_the_limit(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(series=None, max_roster_players=2)
        self.event.refresh_from_db()
        for first in ("Kiran", "Meera", "Tara", "Vikram", "Zoya"):
            p = self.player(first, "Rao", on_series=False, entry=False)
            Registration.objects.create(event=self.event, team=self.team, player=p)

    def test_an_admin_is_told_to_raise_a_ticket_and_the_form_is_prefilled(self) -> None:
        # Another browser test may have flushed the migration-made categories
        key = TicketCategory.objects.get_or_create(
            name="Tournament", defaults={"key": "Tournament"}
        )[0].key
        self.over_the_limit()
        self.sign_in_as(self.admin)
        for width, name in ((1280, "desktop"), (390, "mobile")):
            self.driver.set_window_size(width, 900)
            self.open_page()
            self.assert_text("Registration not valid", timeout=30)
            self.assert_text("5 players · limit 2")
            self.wait_for_element_present("[data-roster-bars]")
            self.assertEqual(["Up to 2 players 5 on the roster · 3 over"], self.bar_rows())
            self.assert_element_absent("[data-roster-totals]")
            wide = "return document.documentElement.scrollWidth > window.innerWidth"
            self.assertFalse(self.execute_script(wide), f"scrolls sideways at {width}")
            self.shot(f"over-limit-{name}")
        self.driver.set_window_size(1280, 900)
        self.click('a:contains("Raise a ticket")')
        title = f"Remove 3 players from Home Team's roster for {self.event.title}"
        self.wait_for_element_present("input#title", timeout=20)
        self.assert_equal(title, self.get_value("input#title"))
        self.assert_true(self.get_value("textarea#description").endswith("3. "))
        self.assert_equal(key, self.get_value("select#category"))
        self.assertTrue(self.is_selected("input#is_private"))
        self.execute_script(
            "document.getElementById('is_private').scrollIntoView({block: 'center'})"
        )
        self.sleep(0.3)
        self.shot("new-ticket-prefilled")

    def test_a_roster_over_the_matching_limits(self) -> None:
        # Beach Nationals: 12 M and 9 F against 15 total and 8 of each
        TicketCategory.objects.get_or_create(name="Tournament", defaults={"key": "Tournament"})
        Event.objects.filter(pk=self.event.pk).update(
            series=None, max_roster_players=15, max_roster_male=8, max_roster_female=8
        )
        men = "Arjun Dev Farhan Gautam Ishaan Karan Manav Nikhil Omar Pranav Rohan Siddharth"
        women = "Ananya Bhavna Divya Gauri Isha Kavya Lakshmi Nandini Riya"
        for names, match_up in ((men, "M"), (women, "F")):
            for first in names.split():
                p = self.player(first, "Rao", on_series=False, entry=False)
                Player.objects.filter(pk=p.pk).update(match_up=match_up)
                Registration.objects.create(event=self.event, team=self.team, player=p)
        self.sign_in_as(self.admin)
        for width, name in ((1280, "desktop"), (390, "mobile")):
            self.driver.set_window_size(width, 900)
            self.open_page()
            self.assert_text("Remove 6 players (at least 4 male-matching", timeout=30)
            lines = self.execute_script(
                "return [...document.querySelectorAll('ul li')].map(li => li.textContent)"
            )
            for line in ("21 players · limit 15", "12 male-matching · limit 8"):
                self.assertIn(line, lines)
            self.assert_element_absent("[data-roster-totals]")
            wide = "return document.documentElement.scrollWidth > window.innerWidth"
            self.assertFalse(self.execute_script(wide), f"scrolls sideways at {width}")
            self.shot(f"over-limit-matching-{name}")
        self.driver.set_window_size(1280, 900)
        self.click('a:contains("Raise a ticket")')
        self.wait_for_element_present("input#title", timeout=20)
        self.assert_true(self.get_value("textarea#description").endswith("6. "))
        self.execute_script(
            "document.getElementById('description').scrollIntoView({block: 'center'})"
        )
        self.sleep(0.3)
        self.shot("new-ticket-matching")

    def add_matching_players(self) -> None:
        men = "Arjun Dev Farhan Gautam Ishaan Karan Manav Nikhil Omar Pranav Rohan Siddharth"
        women = "Ananya Bhavna Divya Gauri Isha Kavya Lakshmi Nandini Riya"
        for names, match_up in ((men, "M"), (women, "F")):
            for first in names.split():
                p = self.player(first, "Rao", on_series=False, entry=False)
                Player.objects.filter(pk=p.pk).update(match_up=match_up)
                Registration.objects.create(event=self.event, team=self.team, player=p)

    def assert_no_green(self) -> None:
        green = self.execute_script(
            "return [...document.querySelectorAll('[data-roster-bars], [data-roster-bars] *')]"
            ".some(e => String(e.getAttribute('class')).includes('green'))"
        )
        self.assertFalse(green)

    def bar_rows(self) -> list[str]:
        return self.execute_script(
            "return [...document.querySelectorAll('[data-roster-bars] [data-bar-row]')]"
            ".filter(r => !r.closest('dialog')).map(r => r.textContent.replace(/ ·, /g, ' · ').replace(/\\s+/g, ' ').trim())"
        )

    def test_the_roster_step_and_add_dialog_show_limit_bars(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(
            series=None, max_roster_players=15, max_roster_male=8, max_roster_female=8
        )
        self.add_matching_players()
        self.sign_in_as(self.admin)
        for width, name in ((1280, "desktop"), (390, "mobile")):
            self.driver.set_window_size(width, 900)
            self.open_page()
            self.wait_for_element_present("[data-roster-bars]", timeout=30)
            self.assert_text("Roster maximums", "[data-roster-bars]")
            self.assert_text("Maximum per team. You can have fewer.", "[data-roster-bars]")
            hint = self.execute_script(
                "const g = document.querySelector('[data-roster-bars]');"
                "return document.getElementById(g.getAttribute('aria-describedby')).textContent"
            )
            self.assertEqual("Maximum per team. You can have fewer.", hint)
            self.assert_element("[data-roster-bars] .sr-only")
            self.assert_no_green()
            tops = self.execute_script(
                "return [...document.querySelectorAll('[data-roster-bars] p span')]"
                ".slice(0, 2).map(e => e.getBoundingClientRect().top)"
            )
            self.assertLess(tops[0], tops[1], "the hint sits under the heading")
            self.assertEqual(
                [
                    "Up to 15 players 21 on the roster · 6 over",
                    "Up to 8 male-matching 12 on the roster · 4 over",
                    "Up to 8 female-matching 9 on the roster · 1 over",
                ],
                self.bar_rows(),
            )
            wide = "return document.documentElement.scrollWidth > window.innerWidth"
            self.assertFalse(self.execute_script(wide), f"scrolls sideways at {width}")
            self.shot(f"bars-roster-{name}")
            self.click('button:contains("Add people")')
            self.wait_for_element_visible("dialog [data-roster-bars]", timeout=10)
            self.assertEqual(3, len(self.find_elements("dialog [data-roster-bars] [data-bar-row]")))
            self.shot(f"bars-add-dialog-{name}")
            self.driver.refresh()

    def dialog_rows(self) -> list[str]:
        self.open_page()
        self.click('button:contains("Add people")')
        self.wait_for_element_visible("dialog [data-roster-bars]", timeout=30)
        return self.execute_script(
            "return [...document.querySelectorAll('dialog [data-bar-row]')]"
            ".map(r => r.textContent.replace(/ ·, /g, ' · ').replace(/\\s+/g, ' ').trim())"
        )

    def limit_8_each(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(
            series=None, max_roster_players=15, max_roster_male=8, max_roster_female=8
        )

    def test_the_add_dialog_shows_only_the_total_when_under_every_limit(self) -> None:
        self.limit_8_each()
        self.add_split(5, 4)
        self.sign_in_as(self.admin)
        self.assertEqual(["Up to 15 players 9 on the roster"], self.dialog_rows())

    def test_the_add_dialog_adds_a_matching_row_that_is_over(self) -> None:
        self.limit_8_each()
        self.add_split(9, 4)
        self.sign_in_as(self.admin)
        self.assertEqual(
            ["Up to 15 players 13 on the roster", "Up to 8 male-matching 9 on the roster · 1 over"],
            self.dialog_rows(),
        )

    def test_a_series_minimum_is_a_line_apart_from_the_maximums(self) -> None:
        self.series.event_min_players_total = 3
        self.series.save()
        self.player("Ravi", "Ready")
        self.sign_in_as(self.admin)
        for width, name in ((1280, "desktop"), (390, "mobile")):
            self.driver.set_window_size(width, 900)
            self.open_page()
            self.assert_text(
                "This series needs at least 3 players", "[data-roster-minimum]", timeout=30
            )
            self.assert_element_absent("[data-roster-bars] [data-roster-minimum]")
            hint = self.execute_script(
                "const g = document.querySelector('[data-roster-bars]');"
                "return document.getElementById(g.getAttribute('aria-describedby')).textContent"
            )
            self.assertEqual("Maximum per team.", hint)
            self.shot(f"bars-minimum-{name}")

    def open_dialog(self) -> None:
        self.open_page()
        self.click('button:contains("Add people")')
        self.wait_for_element_visible("#add-players-search", timeout=30)

    def test_the_dialog_has_no_box_when_compact_leaves_no_rows(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(
            series=None, max_roster_players=None, max_roster_male=8, max_roster_female=None
        )
        self.add_split(5, 0)
        self.sign_in_as(self.admin)
        self.open_dialog()
        self.assert_element_absent("dialog [data-roster-bars]")
        self.assert_text("Roster maximums", "[data-roster-bars]")  # the roster step keeps it

    def test_the_dialog_shows_a_lone_matching_row_once_over(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(
            series=None, max_roster_players=None, max_roster_male=8, max_roster_female=None
        )
        self.add_split(9, 0)
        self.sign_in_as(self.admin)
        self.open_dialog()
        self.assertEqual(
            ["Up to 8 male-matching 9 on the roster · 1 over"],
            self.execute_script(
                "return [...document.querySelectorAll('dialog [data-bar-row]')]"
                ".map(r => r.textContent.replace(/ ·, /g, ' · ').replace(/\\s+/g, ' ').trim())"
            ),
        )

    def test_an_under_limit_roster_shows_only_the_total_bar(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(series=None, max_roster_players=15)
        for first in ("Kiran", "Meera", "Tara"):
            p = self.player(first, "Rao", on_series=False, entry=False)
            Registration.objects.create(event=self.event, team=self.team, player=p)
        self.sign_in_as(self.admin)
        self.open_page()
        self.wait_for_element_present("[data-roster-bars]", timeout=30)
        self.assertEqual(["Up to 15 players 3 on the roster"], self.bar_rows())
        self.assert_element_absent("[data-roster-totals]")
        self.assert_element_absent("[data-roster-bars-note]")

    def test_an_unlimited_event_shows_no_bars(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(series=None, max_roster_players=None)
        self.sign_in_as(self.admin)
        self.open_page()
        self.assert_element_present("[data-roster-totals]", timeout=30)
        self.assert_element_absent("[data-roster-bars]")

    def add_split(self, men: int, women: int) -> None:
        for match_up, count, names in (
            (
                "M",
                men,
                ["Arjun", "Dev", "Farhan", "Gautam", "Ishaan", "Karan", "Manav", "Nikhil", "Omar"],
            ),
            (
                "F",
                women,
                ["Ananya", "Bhavna", "Divya", "Gauri", "Isha", "Kavya", "Lakshmi", "Nandini"],
            ),
        ):
            for first in names[:count]:
                p = self.player(first, "Rao", on_series=False, entry=False)
                Player.objects.filter(pk=p.pk).update(match_up=match_up)
                Registration.objects.create(event=self.event, team=self.team, player=p)

    def shoot_bars(self, expected: list[str], prefix: str) -> None:
        self.sign_in_as(self.admin)
        for width, name in ((1280, "desktop"), (390, "mobile")):
            self.driver.set_window_size(width, 900)
            self.open_page()
            self.wait_for_element_present("[data-roster-bars]", timeout=30)
            self.assertEqual(expected, self.bar_rows())
            self.assert_element_absent("[data-roster-totals]")
            self.assert_no_green()
            self.shot(f"{prefix}-{name}")

    def test_an_under_limit_roster_with_matching_limits(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(
            series=None, max_roster_players=15, max_roster_male=8, max_roster_female=8
        )
        self.add_split(5, 4)
        self.shoot_bars(
            [
                "Up to 15 players 9 on the roster",
                "Up to 8 male-matching 5 on the roster",
                "Up to 8 female-matching 4 on the roster",
            ],
            "bars-under",
        )

    def test_a_full_row_says_full(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(
            series=None, max_roster_players=15, max_roster_male=8, max_roster_female=8
        )
        self.add_split(8, 4)
        self.shoot_bars(
            [
                "Up to 15 players 12 on the roster",
                "Up to 8 male-matching 8 on the roster · limit reached",
                "Up to 8 female-matching 4 on the roster",
            ],
            "bars-full",
        )

    def test_an_event_allowing_no_players_keeps_the_text_line(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(series=None, max_roster_players=0)
        self.sign_in_as(self.admin)
        self.open_page()
        self.assert_text("Not eligible · 0 players allowed", "[data-roster-totals]", timeout=30)
        self.assert_element_absent("[data-roster-bars]")

    def test_a_gender_allowed_none_shows_only_with_players_on_it(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(
            series=None, max_roster_players=15, max_roster_male=0, max_roster_female=8
        )
        self.add_split(3, 2)
        self.sign_in_as(self.admin)
        self.open_page()
        self.wait_for_element_present("[data-roster-bars]", timeout=30)
        self.assertEqual(
            [
                "Up to 15 players 5 on the roster",
                "No male-matching allowed 3 on the roster · 3 over",
                "Up to 8 female-matching 2 on the roster",
            ],
            self.bar_rows(),
        )
        Registration.objects.filter(event=self.event, player__match_up="M").delete()
        self.open_page()
        self.wait_for_element_present("[data-roster-bars]", timeout=30)
        self.assertEqual(
            ["Up to 15 players 2 on the roster", "Up to 8 female-matching 2 on the roster"],
            self.bar_rows(),
        )

    def test_the_new_ticket_form_still_opens_blank(self) -> None:
        self.sign_in_as(self.admin)
        self.open(f"{APP_URL}/tickets/new")
        self.wait_for_element_present("input#title", timeout=20)
        self.assert_equal("", self.get_value("input#title"))

    def test_staff_see_the_remove_players_card(self) -> None:
        """The card an over-limit ticket gets, for the screenshots."""
        self.over_the_limit()
        regs = list(Registration.objects.filter(event=self.event, team=self.team).order_by("pk"))
        for n, reg in enumerate(regs):
            order = RazorpayTransaction.objects.create(
                order_id=f"order_card_{n}",
                payment_id=f"pay_card_{n}",
                amount=self.event.player_fee,
                currency="INR",
                status="completed",
                user=self.admin,
                event=self.event,
                team=self.team,
                type="player-reg",
            )
            RazorpayTransactionPlayer.objects.create(
                transaction=order, player=reg.player, amount=self.event.player_fee
            )
        staff = test_ui.make_player("staff@example.com", first="Sam", last="Staff")
        names = ["server.delete_registration", *REFUND_PERMISSIONS]
        staff.user_permissions.add(
            *Permission.objects.filter(codename__in=[n.split(".")[-1] for n in names])
        )
        staff.is_staff = True
        staff.save()
        ticket = Ticket.objects.create(
            title="Remove 3 players from Home Team's roster",
            description="Please remove Kiran Rao, Meera Rao and Tara Rao and refund them.",
            created_by=self.admin,
            is_private=True,
        )
        prepare(
            ticket,
            "remove_players",
            {"registrations": [r.id for r in regs[:3]]},
            source="ai",
            by=None,
            asker=self.admin,
        )
        self.sign_in_as(staff)
        for width, name in ((1280, "card-1280"), (390, "card-390")):
            self.driver.set_window_size(width, 1100)
            self.open(f"{APP_URL}/tickets/{ticket.id}")
            self.assert_text("What changes", timeout=30)
            self.execute_script(
                "[...document.querySelectorAll('*')].filter(e => "
                "e.textContent.trim().startsWith('Staff action')).pop()"
                ".scrollIntoView();window.scrollBy(0, -20);"
            )
            self.sleep(0.5)
            self.shot(name)
