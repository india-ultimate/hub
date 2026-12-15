"""A Razorpay person setting up their own payment account."""

import datetime
from unittest.mock import patch

import razorpay
from django.test import override_settings
from django.utils.timezone import now

from server.core.models import User
from server.payment_account.models import (
    INVITE_DAYS,
    PaymentAccount,
    PaymentAccountInvite,
    slug_for,
)
from server.payment_account.setup import KeyProblem, check_keys, new_webhook_secret, webhook_url
from server.task.models import Task
from server.tests.base import ApiBaseTestCase, make_account, make_invite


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
