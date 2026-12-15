"""A Razorpay person setting up their own payment account."""

import datetime

from django.utils.timezone import now

from server.payment_account.models import INVITE_DAYS, PaymentAccount, slug_for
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
