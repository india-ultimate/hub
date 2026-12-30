"""Tournament fees paid into a state association's own Razorpay account."""

import csv
import datetime
import hashlib
import hmac
import json
from io import StringIO
from typing import Any, cast
from unittest import mock

from cryptography.fernet import Fernet
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.forms.models import model_to_dict
from django.test import TestCase, override_settings
from django.utils.timezone import now
from razorpay.resources.order import Order
from razorpay.resources.payment import Payment

from server.admin import EventAdminForm
from server.core.models import Team, User
from server.duplicates.players.merge import merge_accounts
from server.payment_account.models import PaymentAccount, SecretsUnavailable
from server.schema import UserSchema
from server.subscription.refunds import refund_order
from server.tests.base import ApiBaseTestCase, fake_id, make_account
from server.tests.test_subscription_admin import ADMIN_STORAGES
from server.tests.test_subscription_model import make_player
from server.tournament.models import Event, Tournament
from server.tournament.schema import EventSchema
from server.transaction.models import (
    RazorpayRefund,
    RazorpayTransaction,
    RazorpayTransactionPlayer,
)
from server.utils import today


class TestPaymentAccountSecrets(TestCase):
    def test_secrets_are_encrypted_at_rest(self) -> None:
        account = make_account()
        account.refresh_from_db()
        self.assertNotIn("state-secret", account.key_secret_encrypted)
        self.assertNotIn("state-hook", account.webhook_secret_encrypted)
        self.assertEqual("state-secret", account.key_secret)
        self.assertEqual("state-hook", account.webhook_secret)

    def test_another_key_cannot_read_them(self) -> None:
        account = make_account()
        with override_settings(PAYMENT_ACCOUNT_ENCRYPTION_KEY=Fernet.generate_key().decode()):
            with self.assertRaises(SecretsUnavailable):
                _ = account.key_secret
            self.assertFalse(account.is_ready())

    def test_no_key_cannot_read_them(self) -> None:
        account = make_account()
        with override_settings(PAYMENT_ACCOUNT_ENCRYPTION_KEY=""), self.assertRaises(
            SecretsUnavailable
        ):
            _ = account.key_secret

    def test_a_blank_webhook_secret_stays_blank(self) -> None:
        self.assertEqual("", make_account(webhook_secret="").webhook_secret)

    def test_mode_follows_the_key(self) -> None:
        self.assertTrue(make_account().is_test_mode)
        self.assertFalse(make_account(slug="live", key_id="rzp_live_abc").is_test_mode)

    @override_settings(RAZORPAY_KEY_ID="rzp_live_ours")
    def test_a_live_server_takes_no_orders_on_test_keys(self) -> None:
        self.assertFalse(make_account().is_ready())
        self.assertTrue(make_account(slug="live", key_id="rzp_live_abc").is_ready())

    @override_settings(RAZORPAY_KEY_ID="rzp_test_ours")
    def test_a_test_server_takes_no_orders_on_live_keys(self) -> None:
        self.assertFalse(make_account(slug="live", key_id="rzp_live_abc").is_ready())
        self.assertTrue(make_account().is_ready())
        with override_settings(RAZORPAY_KEY_ID=""):  # no keys configured: a test server
            self.assertTrue(make_account(slug="blank").is_ready())

    def test_only_an_active_account_is_ready(self) -> None:
        self.assertTrue(make_account().is_ready())
        self.assertFalse(make_account(slug="off", is_active=False).is_ready())


TEAM_FEE = 500000
PLAYER_FEE = 100000
STATE_KEYS = ("rzp_test_state0000000001", "state-secret")


def open_event(**fields: Any) -> Event:
    day = today()
    defaults: dict[str, Any] = {
        "title": "KA State Open",
        "start_date": day + datetime.timedelta(days=20),
        "end_date": day + datetime.timedelta(days=22),
        "team_registration_start_date": day - datetime.timedelta(days=1),
        "team_registration_end_date": day + datetime.timedelta(days=10),
        "player_registration_start_date": day - datetime.timedelta(days=1),
        "player_registration_end_date": day + datetime.timedelta(days=10),
        "team_fee": TEAM_FEE,
        "partial_team_fee": 200000,
        "player_fee": PLAYER_FEE,
    }
    return Event.objects.create(**{**defaults, **fields})


def razorpay_order(amount: int) -> dict[str, Any]:
    """What Razorpay's order.create answers, before create_order adds to it."""
    return {
        "id": f"order_{fake_id(14)}",
        "entity": "order",
        "amount": amount,
        "currency": "INR",
        "receipt": "r",
        "status": "created",
        "notes": {},
    }


def signature(secret: str, message: str) -> str:
    return hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()


class RoutedTestCase(ApiBaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.login()
        self.account = make_account()
        self.team = Team.objects.create(name="Payers")
        self.team.admins.add(self.user)
        self.event = open_event(payment_account=self.account)
        self.tournament = Tournament.objects.create(event=self.event)

    def place(self, data: dict[str, Any], amount: int = TEAM_FEE) -> tuple[Any, mock.MagicMock]:
        """Post an order, with Razorpay's order.create answered locally."""
        with mock.patch.object(
            Order, "create", autospec=True, return_value=razorpay_order(amount)
        ) as create:
            response = self.client.post(
                "/api/transactions/razorpay", data=data, content_type="application/json"
            )
        return response, create

    def callback(self, order_id: str, secret: str) -> Any:
        payment_id = f"pay_{fake_id(14)}"
        return self.client.post(
            "/api/transactions/razorpay/callback",
            data={
                "razorpay_order_id": order_id,
                "razorpay_payment_id": payment_id,
                "razorpay_signature": signature(secret, f"{order_id}|{payment_id}"),
            },
            content_type="application/json",
        )


class TestRoutedOrders(RoutedTestCase):
    def test_a_team_fee_is_ordered_on_the_events_account(self) -> None:
        response, create = self.place({"team_id": self.team.id, "event_id": self.event.id})
        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual(STATE_KEYS, create.call_args.args[0].client.auth)
        body = response.json()
        self.assertEqual("rzp_test_state0000000001", body["key"])
        self.assertEqual("Karnataka Ultimate", body["name"])
        transaction = RazorpayTransaction.objects.get(order_id=body["order_id"])
        self.assertEqual(self.account, transaction.account)
        self.assertEqual(str(TEAM_FEE), transaction.notes["base_amount"])
        self.assertEqual("0", transaction.notes["penalty_amount"])

    def test_a_late_team_pays_its_penalty_into_the_states_account_too(self) -> None:
        day = today()
        late = open_event(
            title="Late Open",
            payment_account=self.account,
            team_registration_end_date=day - datetime.timedelta(days=2),
            team_late_penalty_end_date=day + datetime.timedelta(days=5),
            team_late_penalty=150000,
        )
        Tournament.objects.create(event=late)
        total = TEAM_FEE + 2 * 150000
        response, create = self.place({"team_id": self.team.id, "event_id": late.id}, total)
        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual(STATE_KEYS, create.call_args.args[0].client.auth)
        self.assertEqual(total, create.call_args.kwargs["data"]["amount"])
        transaction = RazorpayTransaction.objects.get(order_id=response.json()["order_id"])
        self.assertEqual(total, transaction.amount)
        self.assertEqual(
            {"base_amount": str(TEAM_FEE), "penalty_amount": "300000", "days_late": "2"},
            {k: transaction.notes[k] for k in ("base_amount", "penalty_amount", "days_late")},
        )

    def test_a_team_fee_that_moved_since_the_quote_is_refused_before_an_order(self) -> None:
        data = {"team_id": self.team.id, "event_id": self.event.id}
        response, create = self.place({**data, "expected_amount": TEAM_FEE - 1})
        self.assertEqual(409, response.status_code, response.content)
        self.assertEqual("The team fee is now ₹5,000. Quote it again.", response.json()["message"])
        create.assert_not_called()
        self.assertFalse(RazorpayTransaction.objects.exists())

        response, _ = self.place({**data, "expected_amount": TEAM_FEE})
        self.assertEqual(200, response.status_code, response.content)

    def test_a_player_fee_is_ordered_on_the_events_account(self) -> None:
        self.tournament.teams.add(self.team)
        friend = make_player("friend@example.com")
        data = {"team_id": self.team.id, "event_id": self.event.id, "player_ids": [friend.id]}
        response, create = self.place(data, PLAYER_FEE)
        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual(STATE_KEYS, create.call_args.args[0].client.auth)
        transaction = RazorpayTransaction.objects.get(order_id=response.json()["order_id"])
        self.assertEqual(self.account, transaction.account)

    @override_settings(PAYMENT_ACCOUNT_ENCRYPTION_KEY="")
    def test_our_own_events_stay_on_our_account(self) -> None:
        # With the encryption key gone, too: our own orders never need it.
        ours = open_event(title="Nationals")
        Tournament.objects.create(event=ours)
        response, create = self.place({"team_id": self.team.id, "event_id": ours.id})
        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual(
            (settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
            create.call_args.args[0].client.auth,
        )
        self.assertEqual(settings.APP_NAME, response.json()["name"])
        transaction = RazorpayTransaction.objects.get(order_id=response.json()["order_id"])
        self.assertIsNone(transaction.account)

    def test_an_inactive_account_takes_no_orders(self) -> None:
        self.account.is_active = False
        self.account.save()
        response, create = self.place({"team_id": self.team.id, "event_id": self.event.id})
        self.assertEqual(400, response.status_code)
        self.assertIn("aren't set up yet", response.json()["message"])
        create.assert_not_called()

    def test_an_unreadable_secret_takes_no_orders(self) -> None:
        with override_settings(PAYMENT_ACCOUNT_ENCRYPTION_KEY=Fernet.generate_key().decode()):
            response, create = self.place({"team_id": self.team.id, "event_id": self.event.id})
        self.assertEqual(400, response.status_code)
        create.assert_not_called()
        self.assertFalse(RazorpayTransaction.objects.exists())


class TestRoutedCallback(RoutedTestCase):
    def order_id(self) -> str:
        response, _ = self.place({"team_id": self.team.id, "event_id": self.event.id})
        return str(response.json()["order_id"])

    def test_the_callback_is_checked_with_the_accounts_secret(self) -> None:
        order_id = self.order_id()
        response = self.callback(order_id, "state-secret")
        self.assertEqual(200, response.status_code, response.content)
        transaction = RazorpayTransaction.objects.get(order_id=order_id)
        self.assertEqual(RazorpayTransaction.TransactionStatusChoices.COMPLETED, transaction.status)
        self.assertIn(self.team, self.tournament.teams.all())

    def test_our_secret_does_not_pass_for_a_state_order(self) -> None:
        order_id = self.order_id()
        response = self.callback(order_id, settings.RAZORPAY_KEY_SECRET)
        self.assertEqual(422, response.status_code)
        self.assertEqual("created", RazorpayTransaction.objects.get(order_id=order_id).status)

    def test_a_rotated_encryption_key_leaves_the_order_unpaid(self) -> None:
        order_id = self.order_id()
        with override_settings(PAYMENT_ACCOUNT_ENCRYPTION_KEY=Fernet.generate_key().decode()):
            response = self.callback(order_id, "state-secret")
        self.assertEqual(422, response.status_code)
        self.assertEqual("created", RazorpayTransaction.objects.get(order_id=order_id).status)

    def test_an_unknown_order_is_not_found(self) -> None:
        self.assertEqual(404, self.callback("order_nothere", "state-secret").status_code)


def unpaid_order(
    account: PaymentAccount | None, event: Event, team: Team, user: Any
) -> RazorpayTransaction:
    return RazorpayTransaction.objects.create(
        order_id=f"order_{fake_id(14)}",
        amount=TEAM_FEE,
        currency="INR",
        status="created",
        user=user,
        event=event,
        team=team,
        type=RazorpayTransaction.TransactionTypeChoices.TEAM_REGISTRATION,
        account=account,
    )


@override_settings(RAZORPAY_WEBHOOK_SECRET="our-hook")  # noqa: S106
class TestAccountWebhooks(RoutedTestCase):
    def deliver(self, url: str, order: RazorpayTransaction, secret: str) -> None:
        body = json.dumps(
            {
                "event": "payment.captured",
                "payload": {
                    "payment": {"entity": {"id": f"pay_{fake_id(14)}", "order_id": order.order_id}}
                },
            }
        )
        response = self.client.post(
            url,
            data=body,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=signature(secret, body),
        )
        self.assertEqual(200, response.status_code, response.content)
        order.refresh_from_db()

    def test_a_states_webhook_settles_its_own_order(self) -> None:
        order = unpaid_order(self.account, self.event, self.team, self.user)
        self.deliver("/api/transactions/razorpay/webhook/karnataka", order, "state-hook")
        self.assertEqual("completed", order.status)
        self.assertIn(self.team, self.tournament.teams.all())

    def test_an_inactive_accounts_webhook_still_settles(self) -> None:
        # Deactivated after the tournament: a late capture still counts.
        self.account.is_active = False
        self.account.save()
        order = unpaid_order(self.account, self.event, self.team, self.user)
        self.deliver("/api/transactions/razorpay/webhook/karnataka", order, "state-hook")
        self.assertEqual("completed", order.status)

    def test_a_states_webhook_cannot_settle_our_order(self) -> None:
        order = unpaid_order(None, self.event, self.team, self.user)
        self.deliver("/api/transactions/razorpay/webhook/karnataka", order, "state-hook")
        self.assertEqual("created", order.status)

    def test_our_secret_is_refused_on_a_states_url(self) -> None:
        order = unpaid_order(self.account, self.event, self.team, self.user)
        self.deliver("/api/transactions/razorpay/webhook/karnataka", order, "our-hook")
        self.assertEqual("created", order.status)

    def test_our_url_cannot_settle_a_states_order(self) -> None:
        order = unpaid_order(self.account, self.event, self.team, self.user)
        self.deliver("/api/transactions/razorpay/webhook", order, "our-hook")
        self.assertEqual("created", order.status)

    def test_without_a_webhook_secret_nothing_is_accepted(self) -> None:
        self.account.webhook_secret = ""
        self.account.save()
        order = unpaid_order(self.account, self.event, self.team, self.user)
        self.deliver("/api/transactions/razorpay/webhook/karnataka", order, "")
        self.assertEqual("created", order.status)

    def test_an_unknown_slug_is_refused(self) -> None:
        order = unpaid_order(self.account, self.event, self.team, self.user)
        self.deliver("/api/transactions/razorpay/webhook/nowhere", order, "state-hook")
        self.assertEqual("created", order.status)


SYNC = "server.management.commands.sync_razorpay_transactions"


def captured(order: RazorpayTransaction) -> dict[str, Any]:
    return {"id": f"pay_{fake_id(14)}", "order_id": order.order_id, "status": "captured"}


class TestAccountSync(RoutedTestCase):
    def sync(self, feeds: dict[str | None, Any]) -> str:
        """Run the sync with each account's payment feed answered locally."""

        def payments(since: Any = None, account: PaymentAccount | None = None) -> Any:
            feed = feeds.get(account.slug if account else None, [])
            if isinstance(feed, Exception):
                raise feed
            return feed

        self.errors = StringIO()
        with mock.patch(f"{SYNC}.get_transactions", side_effect=payments), mock.patch(
            f"{SYNC}.get_refunds", return_value=[]
        ):
            call_command(
                "sync_razorpay_transactions", "--no-email", stdout=StringIO(), stderr=self.errors
            )
        return self.errors.getvalue()

    def test_a_state_order_is_settled_from_the_states_feed(self) -> None:
        order = unpaid_order(self.account, self.event, self.team, self.user)
        self.sync({"karnataka": [captured(order)]})
        order.refresh_from_db()
        self.assertEqual("completed", order.status)
        self.assertIn(self.team, self.tournament.teams.all())

    def test_our_feed_does_not_touch_a_state_order(self) -> None:
        order = unpaid_order(self.account, self.event, self.team, self.user)
        self.sync({None: [captured(order)]})
        order.refresh_from_db()
        self.assertEqual("created", order.status)

    def test_one_broken_account_does_not_stop_the_others(self) -> None:
        other = make_account(slug="goa", name="Goa Ultimate")
        order = unpaid_order(other, self.event, self.team, self.user)
        # The worker logs the failure; the other accounts were still synced.
        with self.assertRaisesMessage(CommandError, "Not synced: Karnataka Ultimate"):
            self.sync({"karnataka": RuntimeError("bad key"), "goa": [captured(order)]})
        order.refresh_from_db()
        self.assertEqual("completed", order.status)
        self.assertIn("Karnataka Ultimate was not synced", self.errors.getvalue())

    def test_our_broken_account_does_not_stop_the_states(self) -> None:
        order = unpaid_order(self.account, self.event, self.team, self.user)
        with self.assertRaisesMessage(CommandError, "Not synced: India Ultimate"):
            self.sync({None: RuntimeError("bad key"), "karnataka": [captured(order)]})
        order.refresh_from_db()
        self.assertEqual("completed", order.status)
        self.assertIn("India Ultimate was not synced", self.errors.getvalue())

    def test_an_inactive_account_is_still_synced(self) -> None:
        # Inactive only stops new orders: a payment captured before, or a
        # dashboard refund after, must still reach the Hub.
        self.account.is_active = False
        self.account.save()
        order = unpaid_order(self.account, self.event, self.team, self.user)
        self.sync({"karnataka": [captured(order)]})
        order.refresh_from_db()
        self.assertEqual("completed", order.status)


class TestAccountRefunds(RoutedTestCase):
    def test_a_staff_refund_goes_through_the_orders_account(self) -> None:
        order = unpaid_order(self.account, self.event, self.team, self.user)
        RazorpayTransaction.objects.filter(pk=order.pk).update(
            status="completed", payment_id="pay_state0000000001"
        )
        order.refresh_from_db()
        with mock.patch.object(
            Payment, "refund", autospec=True, return_value={"id": "rfnd_x1", "status": "processed"}
        ) as refund:
            refund_order(order, by=self.user, reason="Team withdrew")
        self.assertEqual(STATE_KEYS, refund.call_args.args[0].client.auth)
        self.assertEqual("pay_state0000000001", refund.call_args.args[1])
        order.refresh_from_db()
        self.assertEqual("refunded", order.status)


ADD = "/admin/server/paymentaccount/add/"


@override_settings(STORAGES=ADMIN_STORAGES)
class TestPaymentAccountAdmin(TestCase):
    def setUp(self) -> None:
        self.staff = User.objects.create_superuser("staff@example.com", "staff@example.com", "pw")
        self.client.force_login(self.staff)

    def form(self, **changes: Any) -> dict[str, Any]:
        return {
            "name": "Karnataka Ultimate",
            "slug": "karnataka",
            "key_id": "rzp_test_state0000000001",
            "is_active": "on",
            "new_key_secret": "",
            "new_webhook_secret": "",
            **changes,
        }

    def test_a_new_account_needs_a_key_secret(self) -> None:
        response = self.client.post(ADD, self.form())
        self.assertEqual(200, response.status_code)
        self.assertContains(response, "Required for a new account.")
        self.assertFalse(PaymentAccount.objects.exists())

    def test_secrets_are_write_only(self) -> None:
        secrets = self.form(new_key_secret="s3cret", new_webhook_secret="h00k")  # noqa: S106
        self.client.post(ADD, secrets)
        account = PaymentAccount.objects.get()
        page = self.client.get(f"/admin/server/paymentaccount/{account.pk}/change/")
        self.assertNotContains(page, "s3cret")
        self.assertNotContains(page, "h00k")
        self.assertNotContains(page, account.key_secret_encrypted)
        self.assertContains(page, "/api/transactions/razorpay/webhook/karnataka")
        self.assertContains(page, "TEST MODE")

    def test_the_mode_warns_when_it_does_not_match_the_server(self) -> None:
        from django.contrib import admin

        from server.admin import PaymentAccountAdmin

        mode = PaymentAccountAdmin(PaymentAccount, admin.site).mode
        test, live = make_account(), make_account(slug="live", key_id="rzp_live_abc")
        with override_settings(RAZORPAY_KEY_ID="rzp_live_ours"):
            self.assertEqual("TEST MODE — does not match this server's live keys", mode(test))
            self.assertEqual("LIVE", mode(live))
        with override_settings(RAZORPAY_KEY_ID="rzp_test_ours"):
            self.assertEqual("LIVE — does not match this server's test keys", mode(live))
            self.assertEqual("TEST MODE", mode(test))

    def test_no_encryption_key_refuses_the_form_without_echoing_the_secret(self) -> None:
        typed = self.form(new_key_secret="typed-secret-xyz")  # noqa: S106
        with override_settings(PAYMENT_ACCOUNT_ENCRYPTION_KEY=""):
            response = self.client.post(ADD, typed)
        self.assertEqual(200, response.status_code)
        self.assertContains(response, "This server can&#x27;t encrypt secrets")
        self.assertNotContains(response, "typed-secret-xyz")
        self.assertFalse(PaymentAccount.objects.exists())

    def test_a_transactions_account_and_notes_are_read_only(self) -> None:
        from django.contrib import admin
        from django.test import RequestFactory

        model_admin = admin.site._registry[RazorpayTransaction]
        order = unpaid_order(
            make_account(), open_event(), Team.objects.create(name="T"), self.staff
        )
        request = RequestFactory().get("/")
        request.user = self.staff  # superuser: has the refund permission
        with_perm = model_admin.get_readonly_fields(request, order)
        self.assertTrue({"account", "notes", "refund_order_link"} <= set(with_perm))
        request.user = User.objects.create_user(
            "p@example.com", "p@example.com", "pw", is_staff=True
        )
        without = model_admin.get_readonly_fields(request, order)
        self.assertTrue({"account", "notes"} <= set(without))
        self.assertNotIn("refund_order_link", without)

    def test_a_blank_secret_keeps_the_old_one(self) -> None:
        account = make_account()
        self.client.post(
            f"/admin/server/paymentaccount/{account.pk}/change/", self.form(name="KUA")
        )
        account.refresh_from_db()
        self.assertEqual("KUA", account.name)
        self.assertEqual("state-secret", account.key_secret)
        self.assertEqual("state-hook", account.webhook_secret)

    def test_a_new_secret_replaces_the_old_one(self) -> None:
        account = make_account()
        self.client.post(
            f"/admin/server/paymentaccount/{account.pk}/change/",
            self.form(new_key_secret="rotated"),  # noqa: S106
        )
        account.refresh_from_db()
        self.assertEqual("rotated", account.key_secret)

    def test_a_new_key_id_needs_its_new_secret(self) -> None:
        account = make_account()
        response = self.client.post(
            f"/admin/server/paymentaccount/{account.pk}/change/",
            self.form(key_id="rzp_test_rotated00000001"),
        )
        self.assertContains(response, "A new key ID needs its new key secret too.")
        account.refresh_from_db()
        self.assertEqual("rzp_test_state0000000001", account.key_id)
        self.assertEqual("state-secret", account.key_secret)

    def test_a_new_key_id_and_secret_are_saved_together(self) -> None:
        account = make_account()
        self.client.post(
            f"/admin/server/paymentaccount/{account.pk}/change/",
            self.form(key_id="rzp_test_rotated00000001", new_key_secret="rotated"),  # noqa: S106
        )
        account.refresh_from_db()
        self.assertEqual("rzp_test_rotated00000001", account.key_id)
        self.assertEqual("rotated", account.key_secret)

    def test_a_key_id_must_look_like_razorpays(self) -> None:
        response = self.client.post(ADD, self.form(key_id="abc", new_key_secret="s"))  # noqa: S106
        self.assertContains(response, "starts with rzp_test_ or rzp_live_")

    def test_test_connection_reports_each_account(self) -> None:
        good = make_account()
        bad = make_account(slug="goa", name="Goa Ultimate", key_id="rzp_test_goa0000000001")

        def answer(resource: Any, data: Any = None) -> dict[str, Any]:
            if resource.client.auth[0] == bad.key_id:
                raise RuntimeError("Authentication failed")
            return {"count": 0, "items": []}

        with mock.patch.object(Order, "all", autospec=True, side_effect=answer):
            response = self.client.post(
                "/admin/server/paymentaccount/",
                {"action": "test_connection", "_selected_action": [good.pk, bad.pk]},
                follow=True,
            )
        self.assertContains(response, "Karnataka Ultimate: connected")
        self.assertContains(response, "Goa Ultimate: Authentication failed")


class TestEventAccountLock(TestCase):
    def test_the_account_is_locked_once_paid(self) -> None:
        account, other = make_account(), make_account(slug="goa")
        event = open_event(payment_account=account)
        user = User.objects.create_user("payer@example.com", "payer@example.com", "pw")
        order = unpaid_order(account, event, Team.objects.create(name="T"), user)
        data = {**model_to_dict(event), "payment_account": other.pk}

        self.assertTrue(EventAdminForm(data=data, instance=event).is_valid())
        RazorpayTransaction.objects.filter(pk=order.pk).update(status="completed")
        form = EventAdminForm(data=data, instance=event)
        self.assertFalse(form.is_valid())
        self.assertIn("payment_account", form.errors)


Kind = RazorpayTransaction.TransactionTypeChoices


class TestStateView(ApiBaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.login()
        self.account = make_account()
        self.account.viewers.add(self.user)
        self.older = open_event(title="KA Open 2025", payment_account=self.account)
        self.latest = open_event(title="KA Open 2026", payment_account=self.account)
        self.team = Team.objects.create(name="Bangalore Ultimate")

    def paid(
        self,
        event: Event,
        amount: int = TEAM_FEE,
        status: str = "completed",
        kind: str = Kind.TEAM_REGISTRATION,
        team: Team | None = None,
        account: PaymentAccount | str | None = "state",
        days_ago: int = 0,
    ) -> RazorpayTransaction:
        order = RazorpayTransaction.objects.create(
            order_id=f"order_{fake_id(14)}",
            payment_id=f"pay_{fake_id(14)}",
            amount=amount,
            currency="INR",
            status=status,
            user=self.user,
            event=event,
            team=team or self.team,
            type=kind,
            account=self.account if account == "state" else cast(PaymentAccount | None, account),
        )
        RazorpayTransaction.objects.filter(pk=order.pk).update(
            payment_date=now() - datetime.timedelta(days=days_ago)
        )
        return order

    def get(self, **params: Any) -> dict[str, Any]:
        response = self.client.get("/api/payment-accounts/karnataka/transactions", params)
        self.assertEqual(200, response.status_code, response.content)
        return dict(response.json())

    def test_a_viewer_sees_only_their_accounts_payments(self) -> None:
        mine = self.paid(self.latest)
        self.paid(self.latest, account=None)
        self.paid(self.latest, account=make_account(slug="goa"))
        body = self.get()
        self.assertEqual([mine.order_id], [row["order_id"] for row in body["results"]])
        self.assertEqual("Bangalore Ultimate", body["results"][0]["team"])
        self.assertEqual("Team fee", body["results"][0]["for"])
        self.assertEqual("John Williamson", body["results"][0]["payer"]["name"])

    def test_abandoned_checkouts_are_not_listed(self) -> None:
        self.paid(self.latest, status="created")
        self.paid(self.latest, status="failed")
        self.assertEqual(0, self.get(status="all")["count"])

    def test_the_latest_tournament_is_the_default(self) -> None:
        self.paid(self.older, days_ago=300)
        self.paid(self.latest, days_ago=1)
        body = self.get()
        self.assertEqual(self.latest.id, body["event"])
        self.assertEqual(["KA Open 2026", "KA Open 2025"], [e["title"] for e in body["events"]])
        self.assertEqual(1, self.get(event=self.older.id)["count"])

    def test_the_status_filter(self) -> None:
        self.paid(self.latest)
        self.paid(self.latest, status="refunded")
        self.assertEqual(1, self.get()["count"])
        self.assertEqual(1, self.get(status="refunded")["count"])
        self.assertEqual(2, self.get(status="all")["count"])

    def test_a_partly_refunded_payment_is_under_refunded_too(self) -> None:
        part = self.paid(self.latest)
        RazorpayRefund.objects.create(
            transaction=part, amount=5000, status=RazorpayRefund.Status.PROCESSED, reason="x"
        )
        failed = self.paid(self.latest)
        RazorpayRefund.objects.create(
            transaction=failed, amount=5000, status=RazorpayRefund.Status.FAILED, reason="x"
        )
        body = self.get(status="refunded")
        self.assertEqual([part.order_id], [row["order_id"] for row in body["results"]])
        self.assertEqual(5000, body["results"][0]["refunded"])
        self.assertEqual(2, self.get()["count"])  # both are still paid

    def test_a_refund_razorpay_accepted_counts_before_it_processes(self) -> None:
        order = self.paid(self.latest)
        RazorpayRefund.objects.create(
            transaction=order, amount=5000, status=RazorpayRefund.Status.PENDING, reason="x"
        )
        body = self.get(status="refunded")
        self.assertEqual(5000, body["results"][0]["refunded"])
        self.assertEqual(5000, body["totals"]["refunded"])

    def test_the_fee_and_late_penalty_are_shown(self) -> None:
        order = self.paid(self.latest, 2800000)
        RazorpayTransaction.objects.filter(pk=order.pk).update(
            notes={"base_amount": "2500000", "penalty_amount": "300000", "days_late": "2"}
        )
        self.paid(self.latest, days_ago=1)  # placed before notes were saved
        rows = self.get()["results"]
        self.assertEqual(
            (2500000, 300000, 2),
            (rows[0]["base_amount"], rows[0]["penalty_amount"], rows[0]["days_late"]),
        )
        self.assertIsNone(rows[1]["base_amount"])
        csv_rows = list(
            csv.reader(
                StringIO(
                    self.client.get(
                        "/api/payment-accounts/karnataka/transactions.csv"
                    ).content.decode()
                )
            )
        )
        header = csv_rows[0]
        self.assertEqual("25000.00", csv_rows[1][header.index("Base fee (INR)")])
        self.assertEqual("3000.00", csv_rows[1][header.index("Late penalty (INR)")])
        self.assertEqual("", csv_rows[2][header.index("Base fee (INR)")])

    def test_the_csv_defuses_formulas_in_user_typed_text(self) -> None:
        self.paid(self.latest, team=Team.objects.create(name='=HYPERLINK("http://x")'))
        response = self.client.get("/api/payment-accounts/karnataka/transactions.csv")
        rows = list(csv.reader(StringIO(response.content.decode())))
        self.assertEqual('\'=HYPERLINK("http://x")', rows[1][rows[0].index("Team")])

    def test_search_by_team_payer_and_payment_id(self) -> None:
        order = self.paid(self.latest)
        self.paid(self.latest, team=Team.objects.create(name="Chennai Ultimate"))
        self.assertEqual(1, self.get(q="bangalore")["count"])
        self.assertEqual(2, self.get(q="williamson")["count"])
        self.assertEqual(1, self.get(q=order.payment_id)["count"])
        self.assertEqual(2, self.get(q="John Williamson")["count"])
        self.assertEqual(2, self.get(q="williamson   john")["count"])
        self.assertEqual(1, self.get(q="bangalore williamson")["count"])
        self.assertEqual(0, self.get(q="john nobody")["count"])

    def test_totals_follow_the_tournament_not_the_filters(self) -> None:
        partial = self.paid(self.latest, 200000, kind=Kind.PARTIAL_TEAM_REGISTRATION)
        self.paid(self.latest, 300000)  # the rest, same team
        refunded = self.paid(self.latest, 100000, status="refunded", kind=Kind.PLAYER_REGISTRATION)
        players = self.paid(self.latest, 200000, kind=Kind.PLAYER_REGISTRATION)
        for address in ("a@example.com", "b@example.com"):
            RazorpayTransactionPlayer.objects.create(
                transaction=players, player=make_player(address)
            )
        RazorpayTransactionPlayer.objects.create(
            transaction=refunded, player=make_player("c@example.com")
        )
        RazorpayRefund.objects.create(
            transaction=refunded, amount=100000, status=RazorpayRefund.Status.PROCESSED, reason="x"
        )
        RazorpayRefund.objects.create(  # accepted, on its way back
            transaction=partial, amount=5000, status=RazorpayRefund.Status.PENDING, reason="x"
        )
        RazorpayRefund.objects.create(  # being asked of Razorpay right now
            transaction=players, amount=3000, status=RazorpayRefund.Status.REQUESTED, reason="x"
        )
        RazorpayRefund.objects.create(  # failed: the money stayed
            transaction=players, amount=7000, status=RazorpayRefund.Status.FAILED, reason="x"
        )
        self.paid(self.older, 999900, days_ago=300)

        totals = self.get(status="refunded", q="zzz")["totals"]
        self.assertEqual(
            {
                "collected": 800000,
                "refunded": 108000,
                "net": 692000,
                "teams_paid": 1,
                "players_paid": 2,
            },
            totals,
        )

    def test_a_player_whose_share_came_back_is_not_counted_paid(self) -> None:
        order = self.paid(self.latest, 200000, kind=Kind.PLAYER_REGISTRATION)
        _stays, leaves, failed = (
            RazorpayTransactionPlayer.objects.create(transaction=order, player=make_player(a))
            for a in ("a@example.com", "b@example.com", "c@example.com")
        )
        RazorpayRefund.objects.create(
            transaction=order, line=leaves, amount=100000, status=RazorpayRefund.Status.PENDING
        )
        RazorpayRefund.objects.create(  # failed: they still paid
            transaction=order, line=failed, amount=100000, status=RazorpayRefund.Status.FAILED
        )
        self.assertEqual(2, self.get()["totals"]["players_paid"])

    def test_pages_of_fifty(self) -> None:
        for _ in range(51):
            self.paid(self.latest)
        self.assertEqual(50, len(self.get()["results"]))
        second = self.get(page=2)
        self.assertEqual(51, second["count"])
        self.assertEqual(1, len(second["results"]))

    def test_the_csv_has_every_matching_row(self) -> None:
        for _ in range(51):
            self.paid(self.latest, 123456)
        response = self.client.get("/api/payment-accounts/karnataka/transactions.csv")
        self.assertEqual(200, response.status_code)
        self.assertIn("attachment", response["Content-Disposition"])
        rows = list(csv.reader(StringIO(response.content.decode())))
        self.assertEqual("Date", rows[0][0])
        self.assertEqual(52, len(rows))
        self.assertIn("1234.56", rows[1])

    def test_outsiders_get_not_found(self) -> None:
        outsider = User.objects.create_user("o@example.com", "o@example.com", "pw")
        self.client.force_login(outsider)
        self.assertEqual([], self.client.get("/api/payment-accounts/").json())
        for url in ("transactions", "transactions.csv"):
            response = self.client.get(f"/api/payment-accounts/karnataka/{url}")
            self.assertEqual(404, response.status_code)

    def test_staff_see_every_account(self) -> None:
        make_account(slug="goa", name="Goa Ultimate")
        staff = User.objects.create_user("s@example.com", "s@example.com", "pw", is_staff=True)
        self.client.force_login(staff)
        slugs = [a["slug"] for a in self.client.get("/api/payment-accounts/").json()]
        self.assertEqual(["goa", "karnataka"], slugs)

    def test_an_inactive_account_stays_visible(self) -> None:
        self.paid(self.latest)
        self.account.is_active = False
        self.account.save()
        self.assertEqual(1, self.get()["count"])

    def test_me_lists_the_accounts_i_can_see(self) -> None:
        me = self.client.get("/api/me").json()
        self.assertEqual(
            [{"slug": "karnataka", "name": "Karnataka Ultimate"}], me["payment_accounts"]
        )

    def test_a_nested_user_does_not_carry_accounts(self) -> None:
        self.assertNotIn("payment_accounts", UserSchema.model_validate(self.user).model_dump())

    def test_an_event_names_its_payee(self) -> None:
        self.assertEqual(
            "Karnataka Ultimate",
            EventSchema.model_validate(self.latest).model_dump()["payment_account_name"],
        )
        self.assertIsNone(
            EventSchema.model_validate(open_event(title="Ours")).model_dump()[
                "payment_account_name"
            ]
        )

    def test_an_event_without_a_payee_costs_no_query(self) -> None:
        event = Event.objects.get(pk=open_event(title="Ours").pk)  # nothing cached
        with self.assertNumQueries(0):
            self.assertIsNone(
                EventSchema.model_validate(event).model_dump()["payment_account_name"]
            )

    def test_a_merge_keeps_the_viewer(self) -> None:
        duplicate = User.objects.create_user("dup@example.com", "dup@example.com", "pw")
        self.account.viewers.set([duplicate])
        merge_accounts(self.user, [duplicate], dry_run=False)
        self.assertEqual([self.user], list(self.account.viewers.all()))
