import datetime
from typing import Any

import requests
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction as db_transaction
from django.utils.timezone import get_current_timezone

from server.payment_account.models import PaymentAccount
from server.receipts.issue import issue_refund_note
from server.subscription.refunds import mark_failed, settle
from server.transaction.client.razorpay import (
    get_refund,
    get_refunds,
    get_transactions,
    mark_transaction_completed,
)
from server.transaction.models import (
    RazorpayRefund,
    RazorpayTransaction,
    RazorpayTransactionPlayer,
)
from server.transaction.utils import apply_transaction

STATUSES = {s.value: s for s in RazorpayTransaction.TransactionStatusChoices}

# Razorpay payment statuses that mean "not captured yet", mapped onto the
# Hub's own PENDING -- neither is a status the Hub records directly.
UNPAID_STATUSES = {"created", "authorized"}

# Razorpay's refund statuses, as the Hub records them.
REFUND_STATUSES = {
    "processed": RazorpayRefund.Status.PROCESSED,
    "failed": RazorpayRefund.Status.FAILED,
    "pending": RazorpayRefund.Status.PENDING,
}


class Command(BaseCommand):
    help = (
        "Import Razorpay transactions and refunds from the last week. Pass --no-email "
        "for a bulk historical resync, so people who paid long ago are not mailed a "
        "confirmation for a subscription they already have."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--no-email",
            action="store_true",
            help="Apply payments and refunds but queue no confirmation, receipt or refund-note emails.",
        )
        parser.add_argument(
            "--since",
            type=str,
            default=None,
            help="Look back to this date (YYYY-MM-DD) instead of one week.",
        )
        parser.add_argument(
            "--pending-refunds",
            action="store_true",
            help="Only ask Razorpay about the refunds still pending, as the 15-minute check does.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        notify = not options["no_email"]
        if options["pending_refunds"]:
            self.check_pending_refunds(notify)
            return
        since = None
        if options["since"] is not None:
            try:
                day = datetime.date.fromisoformat(options["since"])
            except ValueError as error:
                raise CommandError("--since wants a date as YYYY-MM-DD.") from error
            since = datetime.datetime.combine(day, datetime.time.min, tzinfo=get_current_timezone())

        # Every account, active or not: is_active only stops new orders, and a
        # payment captured before, or a dashboard refund after, still lands here.
        accounts: list[PaymentAccount | None] = [None]
        accounts += PaymentAccount.objects.order_by("slug")
        not_synced = []
        for account in accounts:
            name = account.name if account else "India Ultimate"
            self.stdout.write(f"{name}:")
            try:
                self.sync_account(account, since, notify)
            except Exception as error:  # one bad key must not stop the rest
                self.stderr.write(self.style.ERROR(f"{name} was not synced: {error!r}"))
                not_synced.append(name)
        if not_synced:  # an error, so the worker logs it and Sentry sees it
            raise CommandError(f"Not synced: {', '.join(not_synced)}")

    def sync_account(
        self, account: PaymentAccount | None, since: datetime.datetime | None, notify: bool
    ) -> None:
        order_ids_by_status: dict[str, set[str]] = {}
        captured_payment_ids: dict[str, str] = {}
        for payment in get_transactions(since, account=account):
            razorpay_status = payment["status"]
            if razorpay_status == "captured":
                status_value = "completed"
                captured_payment_ids[payment["order_id"]] = payment["id"]
            elif razorpay_status in UNPAID_STATUSES:
                status_value = "pending"
            else:
                status_value = razorpay_status
            order_ids_by_status.setdefault(status_value, set()).add(payment["order_id"])
        # A card that failed before a retry was captured leaves both payments
        # on one order. Any capture means the order is paid, so the failed try
        # must not mark it failed again every night.
        paid = order_ids_by_status.get("completed", set())

        for status_value, order_ids in order_ids_by_status.items():
            status = STATUSES.get(status_value)
            if status is None:
                self.stderr.write(
                    self.style.WARNING(
                        f"Unknown Razorpay status {status_value!r} for {len(order_ids)} "
                        "order(s); skipping them."
                    )
                )
                continue
            qs = (
                RazorpayTransaction.objects.filter(order_id__in=order_ids, account=account).exclude(
                    status=status
                )
                # A refund is the last word on an order: nothing Razorpay
                # reports about its payments moves it again.
                .exclude(status=RazorpayTransaction.TransactionStatusChoices.REFUNDED)
            )

            if status == RazorpayTransaction.TransactionStatusChoices.COMPLETED:
                n = qs.count()
                for transaction in qs:
                    transaction.payment_id = captured_payment_ids[transaction.order_id]
                    mark_transaction_completed(transaction)
                    # A payment Razorpay captured but whose callback never
                    # reached us still has to hand over what it bought.
                    apply_transaction(transaction, notify=notify)
            else:
                # NOTE: Not sure if we need to do any additional actions for
                # other statuses like refunded, for instance. May be we deal
                # with it manually for now. If the transactions are being
                # processed oldest first, may be we can set the subscriptions to
                # inactive based on this status?
                n = qs.exclude(order_id__in=paid).update(status=status)

            self.stdout.write(
                self.style.SUCCESS(f"Updated status of {n} transactions to {status_value}.")
            )

        recorded, failed = self.sync_refunds(since, notify=notify, account=account)
        self.stdout.write(self.style.SUCCESS(f"Recorded {recorded} refunds."))
        if failed:
            self.stderr.write(
                self.style.ERROR(
                    f"{failed} refund(s) could not be synced; the next run retries them."
                )
            )

    def check_pending_refunds(self, notify: bool) -> None:
        """Ask Razorpay about each refund it accepted but has not finished, so one
        processed or failed shows within minutes, not after the nightly sync."""
        pending = (
            RazorpayRefund.objects.filter(status=RazorpayRefund.Status.PENDING)
            .select_related("transaction__account")
            .order_by("pk")
        )
        failed = 0
        for refund in pending:
            if not (refund_id := refund.razorpay_refund_id):  # nothing to ask Razorpay about
                continue
            account = refund.transaction.account
            try:
                entry = get_refund(refund_id, account)
                self._sync_refund(entry, notify, account)
            except (requests.Timeout, requests.ConnectionError) as error:
                # Razorpay out of reach: no alarm every 15 minutes, the nightly sync still raises one
                self.stderr.write(f"Refund {refund_id} was not checked: {error!r}")
            except Exception as error:  # reported here, asked again next run
                failed += 1
                self.stderr.write(
                    self.style.ERROR(f"Refund {refund_id} was not checked: {error!r}")
                )
        if failed:  # an error, so the worker logs it and Sentry sees it
            raise CommandError(f"{failed} pending refund(s) not checked; the next run tries again.")

    def sync_refunds(
        self,
        since: datetime.datetime | None,
        notify: bool = True,
        account: PaymentAccount | None = None,
    ) -> tuple[int, int]:
        """Bring the Hub's record of refunds in line with Razorpay's.

        Returns (recorded, failed). One bad entry must not stop the rest:
        its own transaction has rolled back, so the next sync sees it as it
        was and tries again.
        """
        recorded = failed = 0
        for entry in get_refunds(since, account=account):
            try:
                recorded += self._sync_refund(entry, notify, account)
            except Exception as error:  # reported here, retried by the next sync
                failed += 1
                self.stderr.write(
                    self.style.ERROR(f"Refund {entry['id']} was not synced: {error!r}")
                )
        return recorded, failed

    def _sync_refund(
        self, entry: dict[str, Any], notify: bool, account: PaymentAccount | None = None
    ) -> int:
        """Sync one Razorpay refund entry; 1 if it changed the Hub's record."""
        status = REFUND_STATUSES.get(entry["status"], RazorpayRefund.Status.PENDING)
        existing = RazorpayRefund.objects.filter(razorpay_refund_id=entry["id"]).first()

        if existing is not None:
            if existing.status == status:
                return 0
            # The status change, what follows from it and the note stand or
            # fall together: were the note to fail, the next sync must still
            # see the old status and try again.
            with db_transaction.atomic():
                # Take the order's row first, as refunds.refund_line does:
                # issue_refund_note locks the receipt sequence, so a sync that
                # locked the order second would deadlock against a staff refund.
                RazorpayTransaction.objects.select_for_update().filter(
                    pk=existing.transaction_id
                ).first()
                # Another run may have settled it while this one waited for the row
                existing.refresh_from_db()
                if existing.status == status:
                    return 0
                if status == RazorpayRefund.Status.FAILED:
                    # The Hub gave back what this refund bought as soon as
                    # Razorpay accepted it. None of that happened after all.
                    mark_failed(existing)
                else:
                    existing.status = status
                    existing.save(update_fields=["status"])
                    issue_refund_note(existing, notify=notify)
                    settle(existing.transaction)
            return 1

        if status == RazorpayRefund.Status.FAILED:
            return 0

        # Made in the Razorpay dashboard. Record it and let staff decide;
        # the Hub never changes a subscription for a refund it did not start.
        transaction = RazorpayTransaction.objects.filter(
            payment_id=entry["payment_id"], account=account
        ).first()
        if transaction is None:
            return 0
        with db_transaction.atomic():
            # The order's row first here too, so this sync and a staff refund
            # always take the order and the receipt sequence in the same order.
            RazorpayTransaction.objects.select_for_update().filter(pk=transaction.pk).first()
            refund = RazorpayRefund.objects.create(
                transaction=transaction,
                amount=entry["amount"],
                razorpay_refund_id=entry["id"],
                status=status,
                source=RazorpayRefund.Source.RAZORPAY_DASHBOARD,
                reason="Refunded in the Razorpay dashboard",
            )
            RazorpayTransactionPlayer.objects.filter(transaction=transaction).update(
                needs_review=True,
                review_note="Refunded in the Razorpay dashboard. Check what it paid for.",
            )
            # This is what finally marks the two refunded team registrations
            # the audit found, which Razorpay still reports as captured.
            settle(transaction)
            issue_refund_note(refund, notify=notify)
        return 1
