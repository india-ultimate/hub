"""Editing a rostered player on the tournament team page. "Integration" in
the class name puts it in CI's browser job."""

import uuid
from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.core.models import Player, Team
from server.tests import test_ui
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament.models import Registration, Tournament


@pytest.mark.django_db(transaction=True)
class TestRosterEditIntegration(BaseCase):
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
        self.event = open_event(title=f"Edit Open {uuid.uuid4().hex[:6]}")
        self.tournament = Tournament.objects.create(event=self.event)
        self.team = Team.objects.create(name="Home Team")
        self.tournament.teams.add(self.team)
        self.admin = test_ui.make_player("captain@example.com", first="Asha", last="Captain")
        self.team.admins.add(self.admin)
        self.registration = Registration.objects.create(
            event=self.event,
            team=self.team,
            player=Player.objects.get(user=self.admin),
            role=Registration.Role.CAPTAIN,
            is_playing=True,
        )

    def open_edit_dialog(self) -> None:
        self.sign_in_as(self.admin)
        self.open(f"{APP_URL}/tournament/{self.event.slug}/team/{self.team.slug}")
        self.click('button:contains("Roster")')
        self.click('button:contains("Edit registration")')
        self.assert_element("dialog[open] select")

    def test_the_edit_dialog_opens_on_the_current_role(self) -> None:
        self.open_edit_dialog()
        self.assertEqual("CAP", self.get_value("dialog select"))

    def test_changing_only_playing_keeps_the_role(self) -> None:
        self.open_edit_dialog()
        self.click('dialog input[type="checkbox"]')
        self.click('dialog button[type="submit"]')
        self.wait_for_element_not_visible("dialog", timeout=10)
        self.registration.refresh_from_db()
        self.assertFalse(self.registration.is_playing)
        self.assertEqual(Registration.Role.CAPTAIN, self.registration.role)
