"""The pill tabs' edge fade shows only when the row overflows and has more."""

import datetime
from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.core.models import Team
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament import utils
from server.tournament.models import Tournament
from server.utils import today

PHONE = (375, 800)
LIST = "ul:has(button[aria-pressed])"
FADE = "ul ~ div.right-0[aria-hidden=true]"
NAMES = ["Alpha", "Bravo", "Charlie", "Delta"]


@pytest.mark.django_db(transaction=True)
class TestPillTabsFadeIntegration(BaseCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def tournament(self, status: str) -> Tournament:
        day = today()
        event = open_event(
            title="Tabs Open",
            type="OPN",
            start_date=day - datetime.timedelta(days=1),
            end_date=day + datetime.timedelta(days=1),
        )
        tournament = Tournament.objects.create(event=event, status=status)
        teams = [Team.objects.create(name=n) for n in NAMES]
        tournament.teams.set(teams)
        seeding = {str(i + 1): t.id for i, t in enumerate(teams)}
        tournament.initial_seeding = tournament.current_seeding = seeding
        tournament.save()
        return tournament

    def fades(self) -> int:
        return len(self.find_elements(FADE))

    def test_a_short_row_has_no_fade(self) -> None:
        tournament = self.tournament(Tournament.Status.COMPLETED)
        self.set_window_size(*PHONE)
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}")
        self.wait_for_element('button[aria-pressed="true"]')
        self.sleep(0.5)
        self.assertEqual(self.fades(), 0)

    def test_an_overflowing_row_fades_until_the_end(self) -> None:
        tournament = self.tournament(Tournament.Status.COMPLETED)
        utils.build_bracket(tournament, name="1-4", sequence_number=1)
        self.set_window_size(*PHONE)
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/standings")
        self.wait_for_element('button[aria-pressed="true"]')
        # The headless window is never under 500px: squeeze the row instead.
        self.execute_script(f"document.querySelector('{LIST}').parentElement.style.width = '150px'")
        self.sleep(0.5)
        self.assertEqual(self.fades(), 1)
        self.execute_script(f"document.querySelector('{LIST}').scrollLeft = 9999")
        self.sleep(0.3)
        self.assertEqual(self.fades(), 0)
