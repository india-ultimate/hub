"""A player opens a participation letter, and a stranger checks it."""

import datetime
from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.core.models import Guardianship, Player
from server.tests import test_ui
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_letters import make_letter
from server.utils import today


@pytest.mark.django_db(transaction=True)
class TestLettersIntegration(BaseCase):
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

    def test_a_player_opens_a_letter_and_anyone_can_check_it(self) -> None:
        user = test_ui.make_player("asha@example.com", first="Asha", last="Iyer")
        letter = make_letter(Player.objects.get(user=user))
        self.sign_in_as(user)
        self.open(f"{APP_URL}/dashboard")
        self.click("summary#accordion-heading-letters")
        self.assert_text("Nationals 2026", "#accordion-body-letters")
        self.assert_text("Played", "#accordion-body-letters")
        self.assert_element(f'#accordion-body-letters a[href="/api/letters/{letter.pk}/pdf"]')
        self.assert_element('a[aria-label="Download PDF for Nationals 2026"]')
        self.click('a[aria-label="View letter for Nationals 2026"]')
        self.assert_element('a:contains("Download PDF")')
        self.assert_element('iframe[title="Participation letter, Nationals 2026"]')
        self.switch_to_frame("iframe")
        self.assert_text("PARTICIPATION LETTER")
        self.assert_text("Thalassa finished 3rd of 4 teams.")
        verify = self.get_attribute('a[href*="/verify/"]', "href")
        self.switch_to_default_content()

        self.delete_all_cookies()
        self.open(verify)
        self.assert_element('iframe[title="Letter check, Nationals 2026"]')
        self.switch_to_frame("iframe")
        self.assert_text("Compare them with the copy you hold")
        self.assert_text("Asha Iyer")
        self.assert_text("Thalassa finished 3rd of 4 teams.")
        self.switch_to_default_content()
        self.assert_element_absent('a:contains("Download PDF")')

    def test_a_guardians_links_name_the_ward(self) -> None:
        parent = test_ui.make_player("senthil@example.com", first="Senthil", last="J")
        kid = Player.objects.get(user=test_ui.make_player("tara@example.com", first="Tara"))
        kid.date_of_birth = today() - datetime.timedelta(days=15 * 365)
        kid.save()
        Guardianship.objects.create(user=parent, player=kid, relation="LG")
        make_letter(kid)
        self.sign_in_as(parent)
        self.open(f"{APP_URL}/dashboard")
        self.click("summary#accordion-heading-letters")
        self.assert_element('a[aria-label="View letter for Nationals 2026, for Tara Sharma"]')
        self.assert_element('a[aria-label="Download PDF for Nationals 2026, for Tara Sharma"]')
