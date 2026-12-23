"""The fees a tournament charged stay on its page, so past years can be compared."""

import datetime
from contextlib import ExitStack
from typing import Any

import pytest
from seleniumbase import BaseCase

from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament.models import Event, Tournament
from server.utils import today

DAY = datetime.timedelta(days=1)
FEES = 'dl[aria-label="Fees"]'
TOGGLE = 'summary:contains("Fees")'


@pytest.mark.django_db(transaction=True)
class TestTournamentFeesIntegration(BaseCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def finished(self, **fees: Any) -> Event:
        start = today() - 300 * DAY
        event = open_event(
            title="Beach Nationals 2026",
            start_date=start,
            end_date=start + DAY,
            team_registration_start_date=start - 30 * DAY,
            team_registration_end_date=start - 20 * DAY,
            player_registration_start_date=start - 19 * DAY,
            player_registration_end_date=start - DAY,
            **fees,
        )
        Tournament.objects.create(event=event, status=Tournament.Status.COMPLETED)
        return event

    def show_fees(self, event: Event) -> None:
        self.open(f"{APP_URL}/tournament/{event.slug}")
        self.click(TOGGLE)

    def test_the_fees_start_closed_and_open_on_a_tap(self) -> None:
        event = self.finished(player_fee=55000)
        self.open(f"{APP_URL}/tournament/{event.slug}")
        self.assert_element_not_visible(FEES)
        self.click(TOGGLE)
        self.assert_element(f'{FEES} div:contains("Player fee"):contains("₹550")')

    def test_a_finished_tournament_still_shows_what_it_charged(self) -> None:
        event = self.finished(
            team_fee=750000, partial_team_fee=300000, player_fee=55000, non_player_fee=30000
        )
        self.show_fees(event)
        self.assert_element(f'{FEES} div:contains("Team fee"):contains("₹7,500")')
        self.assert_element(f'{FEES} div:contains("Team fee"):contains("₹3,000 to hold a spot")')
        self.assert_element(f'{FEES} div:contains("Player fee"):contains("₹550")')
        self.assert_element(f'{FEES} div:contains("Non-player fee"):contains("₹300")')

    def test_only_the_fees_it_charged_are_shown(self) -> None:
        event = self.finished(team_fee=0, partial_team_fee=0, player_fee=55000)
        self.show_fees(event)
        self.assert_element(f'{FEES} div:contains("Player fee"):contains("₹550")')
        self.assert_element_not_present(f'{FEES} div:contains("Team fee")')
        self.assert_element_not_present(f'{FEES} div:contains("Non-player fee")')

    def test_free_non_players_are_shown_as_free(self) -> None:
        event = self.finished(player_fee=55000, non_player_fee=0)
        self.show_fees(event)
        self.assert_element(f'{FEES} div:contains("Non-player fee"):contains("Free")')

    def assert_only_the_player_fee(self, event: Event) -> None:
        self.show_fees(event)
        self.assert_element(f'{FEES} div:contains("Player fee"):contains("₹550")')
        self.assert_element_not_present(f'{FEES} div:contains("Non-player fee")')

    def test_a_blank_non_player_fee_is_the_player_fee(self) -> None:
        self.assert_only_the_player_fee(self.finished(player_fee=55000, non_player_fee=None))

    def test_a_non_player_fee_like_the_player_fee_is_not_repeated(self) -> None:
        self.assert_only_the_player_fee(self.finished(player_fee=55000, non_player_fee=55000))

    def test_a_free_tournament_has_no_fees_line(self) -> None:
        event = self.finished(team_fee=0, partial_team_fee=0, player_fee=0)
        self.open(f"{APP_URL}/tournament/{event.slug}")
        self.assert_text("Beach Nationals 2026", "h1")
        self.assert_element_not_present(FEES)
        self.assert_element_not_present(TOGGLE)
