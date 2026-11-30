"""The staff tools load for staff: each shows its title and its main control."""

from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.core.models import User
from server.tests import test_ui
from server.tests.localserver import APP_URL, running_test_server
from server.transaction.models import ManualTransaction


@pytest.mark.django_db(transaction=True)
class TestStaffToolsIntegration(BaseCase):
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
        self.staff = User.objects.create_user(
            "staff@example.com", "staff@example.com", "pw", is_staff=True, phone="+919999999999"
        )
        ManualTransaction.objects.create(
            transaction_id="txn-1", amount=100, currency="INR", user=self.staff
        )
        ManualTransaction.objects.create(
            transaction_id="txn-2", amount=200, currency="INR", user=self.staff, validated=True
        )

    def test_each_tool_loads_with_its_title_and_main_control(self) -> None:
        self.sign_in_as(self.staff)
        for path, title, control in (
            ("/check-subscriptions", "Check subscriptions", 'button[type="submit"]'),
            ("/players", "Registered players", "#input-group-search"),
            ("/validate-transactions", "Validate transactions", 'button:contains("Validate")'),
        ):
            self.open(f"{APP_URL}{path}")
            self.wait_for_text(title, "h1", timeout=5)
            self.wait_for_element_visible(control, timeout=5)
            self.sleep(1)
            self.assert_element_absent("#webpack-dev-server-client-overlay")

    def test_the_toggle_switches_between_pending_and_all_transactions(self) -> None:
        self.sign_in_as(self.staff)
        self.open(f"{APP_URL}/validate-transactions")
        self.wait_for_text("txn-1", "tbody", timeout=5)
        self.assert_text_not_visible("txn-2", "tbody")
        self.click('label:contains("Show only transactions yet to be validated")')
        self.wait_for_text("txn-2", "tbody", timeout=5)
        self.assert_text("txn-1", "tbody")
        self.click('label:contains("Show only transactions yet to be validated")')
        self.wait_for_text_not_visible("txn-2", "tbody", timeout=5)
