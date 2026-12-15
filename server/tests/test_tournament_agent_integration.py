"""The AI Agent tab in the tournament manager."""

import os
from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.core.models import User
from server.tests import test_ui
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_partners_integration import held

SHOTS = os.environ.get("AGENT_SHOTS", "")


@pytest.mark.django_db(transaction=True)
class TestTournamentAgentIntegration(BaseCase):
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

    def test_director_gets_the_agent_without_a_model_picker(self) -> None:
        tournament = held()
        director = User.objects.create_user("d@example.com", "d@example.com", "pw")
        tournament.directors.add(director)
        self.sign_in_as(director)
        self.open(f"{APP_URL}/tournament-manager")
        self.select_option_by_text("select#tournaments", tournament.event.title)
        self.click('button:contains("AI Agent")')
        self.wait_for_element_visible("#tournament-agent-chat", timeout=10)
        self.assert_element_not_present("#tournament-agent-model")
        if SHOTS:
            self.driver.save_screenshot(f"{SHOTS}/agent-tab.png")
