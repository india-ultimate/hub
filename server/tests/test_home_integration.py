import os
from contextlib import ExitStack
from unittest import mock

import pytest
from seleniumbase import BaseCase

from server.core.models import User
from server.tests import test_ui
from server.tests.base import create_player
from server.tests.localserver import APP_URL, running_test_server
from server.utils import today

HERO = "Your home for"
FINISH = "Finish signing up"
COMPLETE_LINK = 'a[href="/registration/me"]'


@pytest.mark.django_db(transaction=True)
class TestHomeIntegration(BaseCase):
    sign_in_as = test_ui.TestIntegration.sign_in_as

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        # The server is a subprocess: a dead proxy keeps the contributors
        # endpoint off GitHub, and localhost bypasses it.
        with mock.patch.dict(
            os.environ,
            {"HTTPS_PROXY": "http://127.0.0.1:9", "NO_PROXY": "localhost,127.0.0.1"},
        ):
            cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def test_home_by_visitor_state(self) -> None:
        self.open(APP_URL)
        self.wait_for_text(HERO, timeout=30)
        self.assert_text_not_visible(FINISH)

        user = User.objects.create(username="asha", first_name="Asha", last_name="Verma")
        self.sign_in_as(user)
        self.open(APP_URL)
        self.wait_for_text(FINISH, timeout=30)
        self.assert_text_not_visible(HERO)
        self.assertEqual(len(self.find_elements(COMPLETE_LINK)), 1)
        self.assert_text("Complete my profile", COMPLETE_LINK)
        self.assert_text_not_visible("My child")

        create_player(user)
        self.open(APP_URL)
        self.wait_for_text("Hey Asha", timeout=30)
        self.assert_text(f"Your {today().year} season")
        self.assert_text_not_visible(HERO)

        for first_name, greeting in (("asha", "Hey Asha!"), ("A", "Welcome back!")):
            User.objects.filter(pk=user.pk).update(first_name=first_name)
            self.open(APP_URL)
            self.wait_for_text(greeting, "h1", timeout=30)
