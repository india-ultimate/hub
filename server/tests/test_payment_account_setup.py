"""A Razorpay person setting up their own payment account."""

import datetime
import hashlib
import hmac
import json
from typing import Any
from unittest.mock import patch

import razorpay
from django.test import override_settings
from django.utils.timezone import now

from server.core.models import User
from server.payment_account.models import (
    INVITE_DAYS,
    PaymentAccount,
    PaymentAccountCheck,
    PaymentAccountInvite,
    slug_for,
)
from server.payment_account.setup import KeyProblem, check_keys, new_webhook_secret, webhook_url
from server.task.models import Task
from server.tests.base import ApiBaseTestCase, make_account, make_invite
from server.transaction.models import RazorpayTransaction


class TestModels(ApiBaseTestCase):
    def test_promote_moves_pending_and_switches_on(self) -> None:
        account = make_account(is_active=False)
        account.pending_key_id = "rzp_test_new"
        account.pending_key_secret = "new-secret"
        account.pending_webhook_secret = "new-hook"
        account.save()

        self.assertTrue(account.promote())

        account.refresh_from_db()
        self.assertEqual(account.key_id, "rzp_test_new")
        self.assertEqual(account.key_secret, "new-secret")
        self.assertEqual(account.webhook_secret, "new-hook")
        self.assertEqual(account.pending_key_id, "")
        self.assertEqual(account.pending_key_secret_encrypted, "")
        self.assertEqual(account.pending_webhook_secret_encrypted, "")
        self.assertTrue(account.is_active)
        self.assertIsNotNone(account.verified_at)
        self.assertFalse(account.promote())

    def test_promote_keeps_what_was_not_replaced(self) -> None:
        account = make_account(verified_at=now())
        account.pending_key_id = "rzp_test_new"
        account.pending_key_secret = "new-secret"
        account.promote()
        self.assertEqual(("new-secret", "state-hook"), (account.key_secret, account.webhook_secret))

        account.pending_webhook_secret = "new-hook"
        account.promote()
        self.assertEqual(("new-secret", "new-hook"), (account.key_secret, account.webhook_secret))
        self.assertEqual("rzp_test_new", account.key_id)
        self.assertEqual("", account.pending_webhook_secret_encrypted)

    def test_webhook_secrets_lists_current_and_pending(self) -> None:
        account = make_account(webhook_secret="")
        self.assertEqual(account.webhook_secrets(), [])
        account.webhook_secret = "current"
        self.assertEqual(account.webhook_secrets(), ["current"])
        account.pending_webhook_secret = "pending"
        self.assertEqual(account.webhook_secrets(), ["current", "pending"])

    def test_check_keys_prefer_pending(self) -> None:
        account = make_account()
        self.assertEqual(account.check_key_id(), account.key_id)
        self.assertEqual(account.check_key_secret(), "state-secret")
        account.pending_key_id = "rzp_test_new"
        account.pending_key_secret = "new-secret"
        self.assertEqual(account.check_key_id(), "rzp_test_new")
        self.assertEqual(account.check_key_secret(), "new-secret")

    def test_pending_secrets_are_encrypted_at_rest(self) -> None:
        account = make_account()
        account.pending_key_secret = "plain-key"
        account.pending_webhook_secret = "plain-hook"
        account.save()
        account.refresh_from_db()
        self.assertNotIn("plain-key", account.pending_key_secret_encrypted)
        self.assertNotIn("plain-hook", account.pending_webhook_secret_encrypted)
        self.assertEqual(account.pending_key_secret, "plain-key")
        self.assertEqual(account.pending_webhook_secret, "plain-hook")

    def test_slug_for_skips_reserved_and_taken(self) -> None:
        self.assertEqual(slug_for("Setup"), "setup-2")
        self.assertEqual(slug_for("Kerala Ultimate"), "kerala-ultimate")
        PaymentAccount.objects.create(name="Kerala Ultimate", slug="kerala-ultimate", key_id="x")
        self.assertEqual(slug_for("Kerala Ultimate"), "kerala-ultimate-2")

    def test_invite_expiry_and_renew(self) -> None:
        invite = make_invite(self.user)
        self.assertFalse(invite.is_expired)
        self.assertEqual(invite.status, "pending")
        invite.expires_at = now() - datetime.timedelta(seconds=1)
        invite.status = "cancelled"
        self.assertTrue(invite.is_expired)
        old_token = invite.token
        invite.renew()
        self.assertFalse(invite.is_expired)
        self.assertNotEqual(invite.token, old_token)
        self.assertEqual(invite.status, "pending")
        self.assertAlmostEqual(
            invite.expires_at,
            now() + datetime.timedelta(days=INVITE_DAYS),
            delta=datetime.timedelta(minutes=1),
        )


ORDER_ALL = "razorpay.resources.order.Order.all"
GOOD_ID = "rzp_test_abc123"


class TestCheckKeys(ApiBaseTestCase):
    def test_malformed_key_id(self) -> None:
        self.assertEqual(
            check_keys("abc", "s"),
            KeyProblem("key_id", "A Key ID starts with rzp_live_ (or rzp_test_ for testing)."),
        )

    @override_settings(RAZORPAY_KEY_ID="rzp_live_iu")
    def test_test_keys_on_a_live_server(self) -> None:
        problem = check_keys(GOOD_ID, "s") or self.fail("no problem")
        self.assertEqual(problem.field, "key_id")
        self.assertIn("Hub needs Live mode keys", problem.message)

    @override_settings(RAZORPAY_KEY_ID="rzp_test_iu")
    def test_live_keys_on_a_test_server(self) -> None:
        self.assertEqual(
            check_keys("rzp_live_abc", "s"),
            KeyProblem("key_id", "These are live keys. This Hub only takes test keys."),
        )

    @override_settings(RAZORPAY_KEY_ID="rzp_test_iu")
    def test_iu_own_key_id(self) -> None:
        problem = check_keys("rzp_test_iu", "s") or self.fail("no problem")
        self.assertIn("India Ultimate's own Key ID", problem.message)

    def test_key_id_held_by_another_account(self) -> None:
        make_account(key_id=GOOD_ID)
        make_account(slug="goa", key_id="rzp_test_other", pending_key_id="rzp_test_pend")
        for key_id in (GOOD_ID, "rzp_test_pend"):
            problem = check_keys(key_id, "s") or self.fail("no problem")
            self.assertIn("already connected to Hub", problem.message)

    def test_own_account_is_excluded(self) -> None:
        account = make_account(key_id=GOOD_ID)
        with patch(ORDER_ALL):
            self.assertIsNone(check_keys(GOOD_ID, "s", account))

    def test_rejected_secret(self) -> None:
        with patch(ORDER_ALL, side_effect=razorpay.errors.BadRequestError("Authentication failed")):
            self.assertEqual(
                check_keys(GOOD_ID, "s"),
                KeyProblem(
                    "key_secret",
                    "Razorpay didn't accept this Key ID and Key Secret together. "
                    "Check you copied the secret for this Key ID.",
                ),
            )

    def test_passing_keys_return_none(self) -> None:
        with patch(ORDER_ALL, return_value={}) as mocked:
            self.assertIsNone(check_keys(GOOD_ID, "s"))
        mocked.assert_called_once_with({"count": 1})

    def test_razorpay_error_message_never_holds_the_secret(self) -> None:
        with patch(ORDER_ALL, side_effect=Exception("Server unhappy")):
            problem = check_keys(GOOD_ID, "hunter2-secret") or self.fail("no problem")
        self.assertEqual(problem, KeyProblem("key_secret", "Razorpay said: Server unhappy"))
        self.assertNotIn("hunter2-secret", problem.message)

    def test_webhook_secret_and_url(self) -> None:
        self.assertNotEqual(new_webhook_secret(), new_webhook_secret())
        self.assertGreaterEqual(len(new_webhook_secret()), 43)
        account = make_account()
        self.assertTrue(
            webhook_url(account).endswith("/api/transactions/razorpay/webhook/karnataka")
        )


class TestInviteAdmin(ApiBaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.staff = User.objects.create_superuser("staff@example.com", "staff@example.com", "pw")
        self.client.force_login(self.staff)
        self.invitee = User.objects.create_user("ka@example.com", "ka@example.com", "pw")

    def test_adding_an_invite_emails_the_invitee(self) -> None:
        response = self.client.post(
            "/admin/server/paymentaccountinvite/add/",
            {"name": "Kerala Ultimate", "invitee": self.invitee.pk},
        )
        self.assertEqual(302, response.status_code)
        invite = PaymentAccountInvite.objects.get()
        self.assertEqual(self.staff, invite.invited_by)
        task = Task.objects.get(type=Task.TaskType.SEND_EMAIL)
        self.assertEqual(["ka@example.com"], task.data["to"])
        self.assertEqual(
            "Connect Kerala Ultimate's Razorpay account to India Ultimate Hub",
            task.data["subject"],
        )
        link = f"/payments/setup/{invite.token}"
        self.assertIn(link, task.data["body"])
        self.assertIn(link, task.data["html_content"])
        self.assertIn("/guides/razorpay", task.data["body"])

    def act(self, action: str, *invites: PaymentAccountInvite) -> None:
        self.client.post(
            "/admin/server/paymentaccountinvite/",
            {"action": action, "_selected_action": [i.pk for i in invites]},
        )

    def test_resend_changes_the_token_and_extends_expiry(self) -> None:
        invite = make_invite(self.invitee)
        old_token = invite.token
        PaymentAccountInvite.objects.filter(pk=invite.pk).update(
            expires_at=now() - datetime.timedelta(days=1)
        )
        self.act("resend", invite)
        invite.refresh_from_db()
        self.assertNotEqual(old_token, invite.token)
        self.assertFalse(invite.is_expired)
        self.assertEqual(1, Task.objects.filter(type=Task.TaskType.SEND_EMAIL).count())

    def test_cancel_and_resend_skip_used_invites(self) -> None:
        used = make_invite(self.invitee)
        used.status = PaymentAccountInvite.Status.USED
        used.save()
        token = used.token
        self.act("cancel", used)
        self.act("resend", used)
        used.refresh_from_db()
        self.assertEqual(PaymentAccountInvite.Status.USED, used.status)
        self.assertEqual(token, used.token)
        self.assertFalse(Task.objects.filter(type=Task.TaskType.SEND_EMAIL).exists())

    def test_cancel_cancels_a_pending_invite(self) -> None:
        invite = make_invite(self.invitee)
        self.act("cancel", invite)
        invite.refresh_from_db()
        self.assertEqual(PaymentAccountInvite.Status.CANCELLED, invite.status)

    def test_event_dropdown_hides_inactive_accounts_but_keeps_current(self) -> None:
        from server.admin import EventAdminForm
        from server.tournament.models import Event

        def choices(event: Event | None = None) -> set[PaymentAccount]:
            form = EventAdminForm(instance=event)
            return set(form.fields["payment_account"].queryset)  # type: ignore[attr-defined]

        active = make_account(slug="active", name="Active")
        hidden = make_account(slug="hidden", name="Hidden", is_active=False)
        current = make_account(slug="current", name="Current", is_active=False)
        self.assertEqual({active}, choices())
        self.assertEqual({active, current}, choices(Event(payment_account=current)))
        self.assertNotIn(hidden, choices(Event(payment_account=current)))

    def test_ready_email_tells_the_inviter_to_pick_the_account_on_an_event(self) -> None:
        from server.payment_account.emails import send_ready

        send_ready(make_account(name="Kerala Ultimate"), self.staff)
        task = Task.objects.get(type=Task.TaskType.SEND_EMAIL)
        self.assertEqual("Kerala Ultimate's payment account is ready", task.data["subject"])
        self.assertEqual(["staff@example.com"], task.data["to"])
        self.assertIn("Event", task.data["body"])


SETUP = "/api/payment-accounts/setup"
KEYS = {"key_id": "rzp_test_newkey0001", "key_secret": "newsecret"}


class TestSetupApi(ApiBaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.invite = make_invite(self.user)
        self.client.force_login(self.user)

    def post(self, path: str, body: dict[str, str] | None = None) -> Any:
        return self.client.post(f"{SETUP}{path}", body or {}, content_type="application/json")

    def save_keys(self, body: dict[str, str] | None = None) -> Any:
        with patch(ORDER_ALL, return_value={}):
            return self.post(f"/invites/{self.invite.token}/keys", body or KEYS)

    def test_invite_for_someone_else_is_refused(self) -> None:
        other = User.objects.create(username="o@example.com", email="o@example.com")
        self.client.force_login(other)
        self.assertEqual(
            "not_yours", self.client.get(f"{SETUP}/invites/{self.invite.token}").json()["state"]
        )
        self.assertEqual(403, self.save_keys().status_code)
        self.assertFalse(PaymentAccount.objects.exists())
        self.assertEqual(404, self.client.get(f"{SETUP}/invites/nope").status_code)

    def test_keys_are_trimmed(self) -> None:
        response = self.save_keys({"key_id": "  rzp_test_x1\n", "key_secret": " sec \n"})
        self.assertEqual(200, response.status_code, response.content)
        account = PaymentAccount.objects.get()
        self.assertEqual("rzp_test_x1", account.key_id)
        self.assertEqual("sec", account.key_secret)

    def test_keys_create_an_inactive_account_managed_by_the_invitee(self) -> None:
        response = self.save_keys()
        account = PaymentAccount.objects.get()
        self.assertEqual({"slug": "kerala-ultimate"}, response.json())
        self.assertFalse(account.is_active)
        self.assertEqual([self.user], list(account.managers.all()))
        self.assertEqual([self.user], list(account.viewers.all()))
        self.invite.refresh_from_db()
        self.assertEqual((self.invite.status, self.invite.account), ("used", account))
        state = self.client.get(f"{SETUP}/invites/{self.invite.token}").json()
        self.assertEqual(("used", "kerala-ultimate"), (state["state"], state["slug"]))

    def test_expired_or_used_invite_refuses_keys(self) -> None:
        self.invite.expires_at = now() - datetime.timedelta(minutes=1)
        self.invite.save()
        self.assertEqual(409, self.save_keys().status_code)
        self.invite.renew()
        self.assertEqual(200, self.save_keys().status_code)
        self.assertEqual(409, self.save_keys().status_code)
        self.assertEqual(1, PaymentAccount.objects.count())

    def test_key_problem_comes_back_with_its_field(self) -> None:
        response = self.save_keys({"key_id": "abc", "key_secret": "s"})
        self.assertEqual(400, response.status_code)
        self.assertEqual("key_id", response.json()["field"])
        self.assertTrue(response.json()["message"])
        self.assertFalse(PaymentAccount.objects.exists())

    def test_secret_is_returned_once_and_never_in_state(self) -> None:
        self.save_keys()
        response = self.post("/kerala-ultimate/webhook-secret")
        secret = response.json()["secret"]
        self.assertTrue(secret)
        account = PaymentAccount.objects.get()
        self.assertEqual(secret, account.webhook_secret)
        state = self.client.get(f"{SETUP}/kerala-ultimate")
        self.assertEqual(
            {
                "name": "Kerala Ultimate",
                "slug": "kerala-ultimate",
                "is_active": False,
                "verified": False,
                "key_id": "rzp_test_newkey0001",
                "has_pending_keys": False,
                "has_webhook_secret": True,
                "webhook_url": webhook_url(account),
                "events": ["payment.captured", "order.paid"],
                "check": None,
            },
            state.json(),
        )
        self.assertNotIn(secret, state.content.decode())
        self.assertNotIn("newsecret", state.content.decode())

    def test_active_account_gets_pending_keys_and_secret(self) -> None:
        account = make_account(slug="live", name="Live", is_active=True)
        account.managers.add(self.user)
        with patch(ORDER_ALL, return_value={}):
            response = self.post("/live/keys", {"key_id": " rzp_test_fresh01 ", "key_secret": "s2"})
        self.assertEqual({}, response.json())
        secret = self.post("/live/webhook-secret").json()["secret"]
        account.refresh_from_db()
        self.assertEqual(
            ("rzp_test_state0000000001", "state-secret"), (account.key_id, account.key_secret)
        )
        self.assertEqual(
            ("rzp_test_fresh01", "s2"), (account.pending_key_id, account.pending_key_secret)
        )
        self.assertEqual(
            ("state-hook", secret), (account.webhook_secret, account.pending_webhook_secret)
        )
        self.assertTrue(self.client.get(f"{SETUP}/live").json()["has_pending_keys"])

    def test_inactive_account_replaces_keys_and_clears_pending(self) -> None:
        account = make_account(
            slug="off", name="Off", is_active=False, pending_key_id="rzp_test_old"
        )
        account.managers.add(self.user)
        with patch(ORDER_ALL, return_value={}):
            self.post("/off/keys", KEYS)
        account.refresh_from_db()
        self.assertEqual(
            ("rzp_test_newkey0001", "newsecret", ""),
            (account.key_id, account.key_secret, account.pending_key_id),
        )

    def test_non_manager_gets_404(self) -> None:
        account = make_account(slug="theirs")
        account.viewers.add(self.user)
        self.assertEqual(404, self.client.get(f"{SETUP}/theirs").status_code)
        self.assertEqual(404, self.post("/theirs/keys", KEYS).status_code)
        self.assertEqual(404, self.post("/theirs/webhook-secret").status_code)

    def test_staff_can_read_state_of_any_account(self) -> None:
        make_account(slug="theirs")
        self.client.force_login(
            User.objects.create_superuser("s@example.com", "s@example.com", "pw")
        )
        self.assertEqual(200, self.client.get(f"{SETUP}/theirs").status_code)

    def test_anonymous_gets_401(self) -> None:
        self.client.logout()
        self.assertEqual(401, self.client.get(f"{SETUP}/invites/{self.invite.token}").status_code)

    def test_staff_can_write_without_managing(self) -> None:
        make_account(slug="theirs", is_active=False)
        self.client.force_login(
            User.objects.create_superuser("s2@example.com", "s2@example.com", "pw")
        )
        with patch(ORDER_ALL, return_value={}):
            self.assertEqual(200, self.post("/theirs/keys", KEYS).status_code)
        self.assertEqual(200, self.post("/theirs/webhook-secret").status_code)

    def test_plain_viewer_cannot_write(self) -> None:
        account = make_account(slug="theirs")
        account.viewers.add(self.user)
        self.assertEqual(404, self.post("/theirs/keys", KEYS).status_code)
        self.assertEqual(404, self.post("/theirs/webhook-secret").status_code)

    def test_replacing_keys_on_inactive_account_clears_verified(self) -> None:
        account = make_account(slug="off", is_active=False, verified_at=now())
        account.managers.add(self.user)
        with patch(ORDER_ALL, return_value={}):
            self.post("/off/keys", KEYS)
        self.assertFalse(self.client.get(f"{SETUP}/off").json()["verified"])


ORDER_CREATE = "razorpay.resources.order.Order.create"
REFUND = "razorpay.resources.payment.Payment.refund"
FETCH = "razorpay.resources.payment.Payment.fetch"
HOOK = "/api/transactions/razorpay/webhook/kerala"
PAYMENT = "pay_check0000001"


def sign(secret: str, message: str) -> str:
    return hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()


class TestCheck(ApiBaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.staff = User.objects.create_superuser("staff@example.com", "staff@example.com", "pw")
        self.client.force_login(self.user)
        self.account = make_account(slug="kerala", name="Kerala", is_active=False)
        self.account.managers.add(self.user)
        self.invite = PaymentAccountInvite.objects.create(
            name="Kerala",
            invitee=self.user,
            invited_by=self.staff,
            account=self.account,
            status="used",
        )
        self.orders = 0

    def post(self, path: str, body: dict[str, str] | None = None) -> Any:
        return self.client.post(
            f"{SETUP}/kerala{path}", body or {}, content_type="application/json"
        )

    def start(self) -> PaymentAccountCheck:
        self.orders += 1
        with patch(ORDER_CREATE, return_value={"id": f"order_c{self.orders}"}) as create:
            response = self.post("/checks")
        self.assertEqual(200, response.status_code, response.content)
        self.create = create
        return PaymentAccountCheck.objects.get(order_id=f"order_c{self.orders}")

    def pay(self, check: PaymentAccountCheck, payment: str = PAYMENT) -> Any:
        return self.post(
            f"/checks/{check.pk}/callback",
            {
                "razorpay_order_id": check.order_id,
                "razorpay_payment_id": payment,
                "razorpay_signature": sign("state-secret", f"{check.order_id}|{payment}"),
            },
        )

    def hook(
        self,
        check_or_order: PaymentAccountCheck | str,
        signed_with: str = "state-hook",
        event: str = "payment.captured",
        payment: str = PAYMENT,
    ) -> Any:
        order_id = check_or_order if isinstance(check_or_order, str) else check_or_order.order_id
        body = json.dumps(
            {
                "event": event,
                "payload": {"payment": {"entity": {"id": payment, "order_id": order_id}}},
            }
        )
        response = self.client.post(
            HOOK,
            data=body,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=sign(signed_with, body),
        )
        self.assertEqual(200, response.status_code)
        return response

    def age(self, check: PaymentAccountCheck, seconds: int) -> None:
        PaymentAccountCheck.objects.filter(pk=check.pk).update(
            created_at=now() - datetime.timedelta(seconds=seconds)
        )

    def state(self, check: PaymentAccountCheck) -> dict[str, Any]:
        return self.client.get(f"{SETUP}/kerala/checks/{check.pk}").json()

    def test_start_creates_a_one_rupee_order_with_the_check_keys(self) -> None:
        self.account.pending_key_id = "rzp_test_pending00001"
        self.account.pending_key_secret = "pending-secret"
        self.account.save()
        with patch(ORDER_CREATE, return_value={"id": "order_p1"}) as create:
            response = self.post("/checks")
        create.assert_called_once_with(
            {"amount": 100, "currency": "INR", "notes": {"hub_check": "1"}}
        )
        body = response.json()
        self.assertEqual(
            {
                "key": "rzp_test_pending00001",
                "order_id": "order_p1",
                "amount": 100,
                "currency": "INR",
                "name": "India Ultimate Hub",
                "description": "₹1 test, refunded automatically",
            },
            body["order"],
        )
        self.assertEqual("started", body["check"]["status"])

    def test_callback_with_a_bad_signature_is_refused(self) -> None:
        check = self.start()
        response = self.post(
            f"/checks/{check.pk}/callback",
            {
                "razorpay_order_id": check.order_id,
                "razorpay_payment_id": PAYMENT,
                "razorpay_signature": "nope",
            },
        )
        self.assertEqual(422, response.status_code)
        check.refresh_from_db()
        self.assertEqual(("started", ""), (check.status, check.payment_id))

    def test_callback_marks_paid(self) -> None:
        check = self.start()
        self.assertEqual("paid", self.pay(check).json()["status"])
        check.refresh_from_db()
        self.assertEqual(PAYMENT, check.payment_id)

    def test_check_webhook_refunds_and_switches_on(self) -> None:
        check = self.start()
        self.pay(check)
        with patch(REFUND, return_value={"id": "rfnd_1", "status": "processed"}) as refund:
            self.hook(check)
        refund.assert_called_once_with(PAYMENT, {"amount": 100})
        check.refresh_from_db()
        self.account.refresh_from_db()
        self.assertEqual(("refunded", "rfnd_1"), (check.status, check.refund_id))
        self.assertTrue(self.account.is_active)
        self.assertIsNotNone(self.account.verified_at)
        self.assertEqual("refunded", self.state(check)["status"])
        self.assertEqual("refunded", self.client.get(f"{SETUP}/kerala").json()["check"]["status"])

    def test_webhook_before_callback_and_retries_refund_once(self) -> None:
        check = self.start()
        with patch(REFUND, return_value={"id": "rfnd_1", "status": "pending"}) as refund:
            self.hook(check)
            self.hook(check)
        self.assertEqual(1, refund.call_count)
        self.pay(check)
        check.refresh_from_db()
        self.assertEqual("refunded", check.status)

    def test_pending_secret_signs_real_payments_too(self) -> None:
        from server.core.models import Team
        from server.tests.test_payment_accounts import open_event, unpaid_order

        self.account.is_active = True
        self.account.pending_webhook_secret = "pending-hook"
        self.account.save()
        team = Team.objects.create(name="Payers")
        order = unpaid_order(
            self.account, open_event(payment_account=self.account), team, self.user
        )
        self.hook(order.order_id, signed_with="pending-hook")
        order.refresh_from_db()
        self.assertEqual("completed", order.status)

    def test_two_checks_either_can_pass(self) -> None:
        first = self.start()
        second = self.start()
        with patch(REFUND, return_value={"id": "rfnd_2", "status": "processed"}):
            self.hook(second, payment="pay_two")
        second.refresh_from_db()
        first.refresh_from_db()
        self.account.refresh_from_db()
        self.assertEqual(("refunded", "started"), (second.status, first.status))
        self.assertTrue(self.account.is_active)

    def test_bad_signature_is_diagnosed(self) -> None:
        check = self.start()
        self.pay(check)
        self.hook(check, signed_with="wrong")
        self.age(check, 200)
        self.assertEqual("bad_signature", self.state(check)["problem"])

    def test_wrong_events_is_diagnosed(self) -> None:
        check = self.start()
        self.pay(check)
        self.hook(check, event="payment.authorized")
        self.age(check, 200)
        self.assertEqual("wrong_events", self.state(check)["problem"])

    def test_authorized_payment_is_diagnosed_not_captured(self) -> None:
        check = self.start()
        self.pay(check)
        self.age(check, 200)
        with patch(FETCH, return_value={"status": "authorized"}) as fetch:
            self.assertEqual("not_captured", self.state(check)["problem"])
        fetch.assert_called_once_with(PAYMENT)

    def test_silence_is_no_webhook_and_young_or_unpaid_checks_have_no_problem(self) -> None:
        check = self.start()
        self.pay(check)
        self.assertEqual("", self.state(check)["problem"])
        self.age(check, 200)
        with patch(FETCH, return_value={"status": "captured"}):
            self.assertEqual("no_webhook", self.state(check)["problem"])
        unpaid = self.start()
        self.age(unpaid, 200)
        self.assertEqual("", self.state(unpaid)["problem"])

    def test_refund_failure_keeps_account_off_and_can_retry(self) -> None:
        check = self.start()
        self.pay(check)
        with patch(REFUND, side_effect=razorpay.errors.BadRequestError("no balance")):
            self.hook(check)
        check.refresh_from_db()
        self.account.refresh_from_db()
        self.assertEqual(("failed", "refund_failed"), (check.status, check.problem))
        self.assertFalse(self.account.is_active)
        with patch(REFUND, return_value={"id": "rfnd_9", "status": "processed"}):
            response = self.post(f"/checks/{check.pk}/refund")
        self.assertEqual("refunded", response.json()["status"])
        self.account.refresh_from_db()
        self.assertTrue(self.account.is_active)

    def test_a_refund_between_read_and_write_is_not_overwritten(self) -> None:
        from server.payment_account.setup import finish_check

        check = self.start()
        self.pay(check)
        self.age(check, 200)

        def refund_meanwhile(stale: PaymentAccountCheck) -> str:
            PaymentAccountCheck.objects.filter(pk=stale.pk).update(status="webhook")
            finish_check(stale)
            return "no_webhook"

        with patch(REFUND, return_value={"id": "rfnd_1", "status": "processed"}) as refund:
            with patch("server.payment_account.setup._diagnose", side_effect=refund_meanwhile):
                state = self.state(check)
            self.hook(check)
        check.refresh_from_db()
        self.assertEqual(("refunded", "rfnd_1", ""), (check.status, check.refund_id, check.problem))
        self.assertEqual("refunded", state["status"])
        self.assertEqual(1, refund.call_count)

    def test_refund_route_does_nothing_without_a_webhook(self) -> None:
        check = self.start()
        self.pay(check)
        with patch(REFUND) as refund:
            response = self.post(f"/checks/{check.pk}/refund")
        refund.assert_not_called()
        self.assertEqual("paid", response.json()["status"])
        self.account.refresh_from_db()
        self.assertFalse(self.account.is_active)

    def test_webhook_retry_after_refund_failure_retries_once(self) -> None:
        check = self.start()
        with patch(REFUND, side_effect=razorpay.errors.BadRequestError("no balance")):
            self.hook(check)
        with patch(REFUND, return_value={"id": "rfnd_2", "status": "processed"}) as refund:
            self.hook(check)
            self.hook(check)
        self.assertEqual(1, refund.call_count)
        check.refresh_from_db()
        self.assertEqual("refunded", check.status)

    def test_failed_refund_returns_razorpays_message(self) -> None:
        check = self.start()
        with patch(REFUND, side_effect=razorpay.errors.BadRequestError("no balance")):
            self.hook(check)
            response = self.post(f"/checks/{check.pk}/refund")
        self.assertEqual("failed", response.json()["status"])
        self.assertEqual("no balance", response.json()["message"])

    def test_email_failure_does_not_undo_the_refund(self) -> None:
        check = self.start()
        with (
            patch(REFUND, return_value={"id": "rfnd_1", "status": "processed"}),
            patch("server.payment_account.setup.send_ready", side_effect=RuntimeError),
        ):
            self.assertEqual(200, self.hook(check).status_code)
        check.refresh_from_db()
        self.account.refresh_from_db()
        self.assertEqual("refunded", check.status)
        self.assertTrue(self.account.is_active)

    def test_order_failure_is_a_502_with_razorpays_message(self) -> None:
        with patch(ORDER_CREATE, side_effect=razorpay.errors.BadRequestError("keys revoked")):
            response = self.post("/checks")
        self.assertEqual(502, response.status_code)
        self.assertEqual(
            "Razorpay couldn't start the test payment: keys revoked", response.json()["message"]
        )
        self.assertFalse(PaymentAccountCheck.objects.exists())

    def test_callback_for_another_order_is_refused(self) -> None:
        check = self.start()
        response = self.post(
            f"/checks/{check.pk}/callback",
            {
                "razorpay_order_id": "order_other",
                "razorpay_payment_id": PAYMENT,
                "razorpay_signature": sign("state-secret", f"order_other|{PAYMENT}"),
            },
        )
        self.assertEqual(422, response.status_code)

    def test_ready_email_sent_once_to_inviter(self) -> None:
        first = self.start()
        second = self.start()
        with patch(REFUND, return_value={"id": "rfnd_1", "status": "processed"}):
            self.hook(first)
            self.hook(second, payment="pay_two")
        tasks = Task.objects.filter(type=Task.TaskType.SEND_EMAIL)
        self.assertEqual(1, tasks.count())
        self.assertEqual(["staff@example.com"], tasks.get().data["to"])

    def test_check_orders_never_become_transactions(self) -> None:
        check = self.start()
        self.pay(check)
        with patch(REFUND, return_value={"id": "rfnd_1", "status": "processed"}):
            self.hook(check)
        self.assertFalse(RazorpayTransaction.objects.exists())

    def test_no_diagnostic_writes_without_a_check(self) -> None:
        self.hook("order_x", signed_with="wrong")
        self.hook("order_x", event="payment.authorized")
        self.account.refresh_from_db()
        self.assertEqual(
            (None, None), (self.account.last_bad_signature_at, self.account.last_other_event_at)
        )

    def test_only_managers_reach_check_routes(self) -> None:
        check = self.start()
        self.client.force_login(
            User.objects.create(username="x@example.com", email="x@example.com")
        )
        self.assertEqual(404, self.post("/checks").status_code)
        self.assertEqual(404, self.client.get(f"{SETUP}/kerala/checks/{check.pk}").status_code)

    def test_a_webhook_after_the_give_up_still_finishes_the_check(self) -> None:
        check = self.start()
        PaymentAccountCheck.objects.filter(pk=check.pk).update(
            status="paid", problem="no_webhook", payment_id=PAYMENT
        )
        with patch(REFUND, return_value={"id": "rfnd_1", "status": "processed"}):
            self.assertEqual(200, self.hook(check).status_code)
        check.refresh_from_db()
        self.assertEqual(("refunded", ""), (check.status, check.problem))


class TestViewers(ApiBaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.account = make_account("kerala")
        self.manager = User.objects.create(
            username="m@example.com", email="m@example.com", first_name="Mani", last_name="Ger"
        )
        self.guest = User.objects.create(
            username="g@example.com", email="g@example.com", first_name="Gus", last_name="Tav"
        )
        self.account.managers.add(self.manager)
        self.account.viewers.add(self.manager)
        self.url = "/api/payment-accounts/kerala/viewers"
        self.client.force_login(self.manager)

    def test_manager_adds_and_removes_a_viewer(self) -> None:
        added = self.client.post(
            self.url, {"user_id": self.guest.pk}, content_type="application/json"
        )
        self.assertEqual(200, added.status_code)
        listed = self.client.get(self.url).json()
        self.assertEqual(
            [
                {"id": self.manager.pk, "name": "Mani Ger", "is_manager": True},
                {"id": self.guest.pk, "name": "Gus Tav", "is_manager": False},
            ],
            [
                {k: v for k, v in row.items() if k != "username"}
                for row in sorted(listed, key=lambda v: v["name"] != "Mani Ger")
            ],
        )
        self.assertEqual(200, self.client.delete(f"{self.url}/{self.guest.pk}").status_code)
        self.assertEqual([self.manager.pk], [v["id"] for v in self.client.get(self.url).json()])
        summary = self.client.get("/api/payment-accounts/").json()
        self.assertEqual([True], [a["is_manager"] for a in summary])

    def test_viewer_cannot_manage_viewers(self) -> None:
        self.account.viewers.add(self.guest)
        self.client.force_login(self.guest)
        self.assertEqual(404, self.client.get(self.url).status_code)
        self.assertEqual(
            404,
            self.client.post(
                self.url, {"user_id": self.guest.pk}, content_type="application/json"
            ).status_code,
        )
        self.assertEqual(404, self.client.delete(f"{self.url}/{self.manager.pk}").status_code)
        self.assertEqual(
            [False], [a["is_manager"] for a in self.client.get("/api/payment-accounts/").json()]
        )

    def test_manager_cannot_remove_a_manager(self) -> None:
        other = User.objects.create(username="o2@example.com", email="o2@example.com")
        self.account.managers.add(other)
        self.account.viewers.add(other)
        for target in (self.manager, other):
            response = self.client.delete(f"{self.url}/{target.pk}")
            self.assertEqual(400, response.status_code)
        self.assertEqual(2, self.account.viewers.count())

    def test_viewers_with_the_same_name_are_told_apart_by_a_masked_address(self) -> None:
        twins = [
            User.objects.create(username=f"{n}@example.com", first_name="Sam", last_name="Roy")
            for n in ("sam.roy", "samuel.roy")
        ]
        self.account.viewers.add(*twins)
        listed = [v for v in self.client.get(self.url).json() if v["name"] == "Sam Roy"]
        self.assertEqual(2, len({v["username"] for v in listed}))
        self.assertNotIn("sam.roy@", json.dumps(listed))
        self.assertNotIn("samuel.roy@", json.dumps(listed))

    def test_a_manager_who_is_not_a_viewer_still_reaches_the_account(self) -> None:
        self.account.viewers.remove(self.manager)
        self.assertEqual(
            [True], [a["is_manager"] for a in self.client.get("/api/payment-accounts/").json()]
        )
        self.assertEqual(
            200, self.client.get("/api/payment-accounts/kerala/transactions").status_code
        )
        listed = self.client.get(self.url).json()
        self.assertEqual([(self.manager.pk, True)], [(v["id"], v["is_manager"]) for v in listed])

    def test_an_account_is_listed_once_for_a_viewer_who_manages_it(self) -> None:
        self.assertEqual(1, len(self.client.get("/api/payment-accounts/").json()))
        self.assertEqual([self.manager.pk], [v["id"] for v in self.client.get(self.url).json()])
