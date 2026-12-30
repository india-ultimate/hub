"""The payment account setup page. State is seeded in the database: the test
servers are separate processes, so nothing can be mocked from here."""

import datetime
from contextlib import ExitStack

import pytest
from django.utils.timezone import now
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.payment_account.models import PaymentAccount, PaymentAccountCheck
from server.tests import test_ui
from server.tests.base import fake_id, make_account, make_invite
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.transaction.models import RazorpayRefund, RazorpayTransaction


@pytest.mark.django_db(transaction=True)
class TestPaymentAccountSetupIntegration(BaseCase):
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

    def person(self, name: str) -> User:
        address = f"{name}@example.com"
        return User.objects.create_user(address, address, "pw", first_name=name.title())

    def managed_account(self, owner: User, **fields: object) -> PaymentAccount:
        account = make_account("kerala-ultimate", name="Kerala Ultimate", **fields)
        account.managers.add(owner)
        account.viewers.add(owner)
        return account

    def test_another_user_sees_the_link_is_not_theirs(self) -> None:
        invite = make_invite(self.person("invitee"))
        self.sign_in_as(self.person("other"))
        self.open(f"{APP_URL}/payments/setup/{invite.token}")
        self.assert_text("This link isn't for you")

    def test_a_malformed_key_id_is_explained_under_the_field(self) -> None:
        invite = make_invite(self.person("invitee"))
        self.sign_in_as(invite.invitee)
        self.open(f"{APP_URL}/payments/setup/{invite.token}")
        self.assert_text("Step 1 of 4")
        self.type("#setup-key-id", "not-a-key")
        self.type("#setup-key-secret", "whatever")
        self.click('button:contains("Save keys")')
        self.assert_element('#setup-key-id-error[role="alert"]')
        self.assert_text("rzp_", "#setup-key-id-error")

    def test_an_inactive_account_resumes_at_the_webhook_step(self) -> None:
        owner = self.person("owner")
        account = self.managed_account(owner, is_active=False)
        self.sign_in_as(owner)
        self.open(f"{APP_URL}/payments/{account.slug}/setup")
        self.assert_text("Step 2 of 4")
        self.assertTrue(
            self.get_value("#setup-webhook-url").endswith(
                f"/api/transactions/razorpay/webhook/{account.slug}"
            )
        )
        self.assert_element('button:contains("Copy")')
        self.click('button:contains("Make a new secret")')
        self.assert_element("#setup-webhook-secret")
        self.assert_text("shown only now")

    def test_a_verified_account_is_ready(self) -> None:
        owner = self.person("owner")
        account = self.managed_account(owner, is_active=True, verified_at=now())
        self.sign_in_as(owner)
        self.open(f"{APP_URL}/payments/{account.slug}/setup")
        self.assert_text("Your account is ready")
        self.assert_text("The IU Tech Team has been told.")
        self.assert_element(f'a[href="/payments/{account.slug}"]')

    def seeded_check(self, owner: User, **fields: object) -> PaymentAccountCheck:
        account = self.managed_account(owner, is_active=False)
        check = PaymentAccountCheck.objects.create(
            account=account, order_id="order_seed1", **fields
        )
        self.sign_in_as(owner)
        return check

    def test_a_check_with_no_webhook_after_three_minutes_can_be_retried(self) -> None:
        check = self.seeded_check(self.person("owner"), status="paid")
        PaymentAccountCheck.objects.filter(pk=check.pk).update(
            created_at=now() - datetime.timedelta(seconds=200)
        )
        self.open(f"{APP_URL}/payments/{check.account.slug}/setup")
        self.assert_text("Razorpay hasn't called Hub")
        self.assert_element('button:contains("Try again")')
        PaymentAccountCheck.objects.filter(pk=check.pk).update(status="refunded", problem="")
        self.assert_text("Your account is ready", timeout=20)

    def test_a_failed_refund_offers_to_try_it_again(self) -> None:
        check = self.seeded_check(
            self.person("owner"), status="failed", problem="refund_failed", payment_id="pay_1"
        )
        self.open(f"{APP_URL}/payments/{check.account.slug}/setup")
        self.assert_text("Razorpay couldn't refund the")
        self.assert_element('button:contains("Try the refund again")')

    def test_a_check_refunded_while_the_page_polls_ends_at_ready(self) -> None:
        check = self.seeded_check(self.person("owner"), status="started")
        self.open(f"{APP_URL}/payments/{check.account.slug}/setup")
        self.assert_text("Waiting for Razorpay")
        PaymentAccountCheck.objects.filter(pk=check.pk).update(status="refunded")
        self.assert_text("Your account is ready", timeout=10)

    def test_a_manager_tells_two_people_with_one_name_apart(self) -> None:
        owner = self.person("owner")
        account = self.managed_account(owner)
        for local in ("sam.roy", "samuel.roy"):
            address = f"{local}@example.com"
            User.objects.create_user(address, address, "pw", first_name="Sam", last_name="Roy")
        self.sign_in_as(owner)
        self.open(f"{APP_URL}/payments/{account.slug}")
        self.type("#viewer-search", "sam roy")
        self.assert_element('button[aria-label^="Add Sam Roy ("]')
        self.assertEqual(2, len(self.find_elements('button[aria-label^="Add Sam Roy ("]')))
        self.click('button[aria-label^="Add Sam Roy ("]')
        self.assert_element('button[aria-label^="Remove Sam Roy ("]')
        self.assert_text("Update keys")

    def test_a_partly_refunded_payment_is_under_refunded(self) -> None:
        owner = self.person("owner")
        account = self.managed_account(owner)
        event = open_event(title="KL State Open", payment_account=account)
        order = RazorpayTransaction.objects.create(
            order_id=f"order_{fake_id(14)}",
            payment_id=f"pay_{fake_id(14)}",
            amount=1280000,
            currency="INR",
            status="completed",
            user=owner,
            event=event,
            team=Team.objects.create(name="Air Traffic Control"),
            type=RazorpayTransaction.TransactionTypeChoices.PLAYER_REGISTRATION,
            account=account,
        )
        RazorpayRefund.objects.create(  # accepted by Razorpay, not yet synced
            transaction=order, amount=80000, status=RazorpayRefund.Status.PENDING, reason="x"
        )
        self.sign_in_as(owner)
        self.open(f"{APP_URL}/payments/{account.slug}")
        self.click('div[aria-label="Status"] button:contains("Refunded")')
        self.assert_text("Air Traffic Control")
        self.assert_text("₹800 back")
