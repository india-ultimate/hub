"""An over-limit roster page, and the new-ticket form its button opens."""

import os

import pytest

from server.tests.localserver import APP_URL
from server.tests.test_registration_integration import RegistrationPageCase
from server.ticket.models import TicketCategory
from server.tournament.models import Event, Registration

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
        key = TicketCategory.objects.get(name="Tournament").key
        self.over_the_limit()
        self.sign_in_as(self.admin)
        for width, name in ((1280, "desktop"), (390, "mobile")):
            self.driver.set_window_size(width, 900)
            self.open_page()
            self.assert_text("Registration not valid: 5 players, the limit is 2", timeout=30)
            self.assert_text("5/2", "[data-roster-totals]")
            self.shot(f"over-limit-{name}")
        self.driver.set_window_size(1280, 900)
        self.click('a:contains("Raise a ticket")')
        title = f"Remove 3 players from Home Team's roster for {self.event.title}"
        self.wait_for_element_present("input#title", timeout=20)
        self.assert_equal(title, self.get_value("input#title"))
        self.assert_true(self.get_value("textarea#description").endswith("3. "))
        self.assert_equal(key, self.get_value("select#category"))
        self.shot("new-ticket-prefilled")

    def test_the_new_ticket_form_still_opens_blank(self) -> None:
        self.sign_in_as(self.admin)
        self.open(f"{APP_URL}/tickets/new")
        self.wait_for_element_present("input#title", timeout=20)
        self.assert_equal("", self.get_value("input#title"))
