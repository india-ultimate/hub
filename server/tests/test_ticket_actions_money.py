"""The cards that remove a paid player from a roster or refund a payment."""

import datetime
import json
from typing import Any
from unittest import mock

from django.test import Client, override_settings
from django.urls import reverse
from razorpay.resources.payment import Payment

from server.core.models import Player, User
from server.receipts.money import rupees
from server.registration.models import RosterEntry, RosterSwap
from server.subscription.describe import describe_line_refund, describe_order_refund
from server.tests.test_subscription_admin import ADMIN_STORAGES
from server.tests.test_ticket_actions_framework import grant, shown
from server.tests.test_ticket_actions_roster import RosterCase, named
from server.ticket.actions.base import ActionInvalid
from server.ticket.actions.runner import ActionRefused, prepare
from server.ticket.models import TicketAction, TicketMessage
from server.tournament.models import Event, Registration
from server.transaction.models import (
    RazorpayRefund,
    RazorpayTransaction,
    RazorpayTransactionPlayer,
)
from server.utils import today

PART_FAILED = " Part of the refund didn't go through; the team will follow up."
ACCEPTED = {"id": "rfnd_1", "status": "processed"}


def gateway(**kwargs: Any) -> Any:
    return mock.patch.object(Payment, "refund", autospec=True, **kwargs)


class MoneyCase(RosterCase):
    def setUp(self) -> None:
        super().setUp()
        self.staff = grant(self.staff, "delete_registration", "refund_razorpaytransaction")
        self.reg = self.paid("o@x.com")
        self.her = named(self.reg.player, "Olga", "Old")
        self.paid_order = self.order(self.her, self.team)
        self.line = RazorpayTransactionPlayer.objects.get(transaction=self.paid_order)
        RosterEntry.objects.create(event=self.event, team=self.team, player=self.her)

    def gone(self) -> bool:
        return not (
            Registration.objects.filter(pk=self.reg.pk).exists()
            or RosterEntry.objects.filter(player=self.her).exists()
        )


class TestRemovePlayer(MoneyCase):
    def remove(self) -> TicketAction:
        return self.card("remove_player", registration=self.reg.id)

    def test_remove_and_refund(self) -> None:
        row = self.remove()
        data = shown(row, self.staff)
        self.assertEqual(
            [
                {
                    "label": "Roster",
                    "before": "Olga Old on Home",
                    "after": "removed",
                    "staff_only": False,
                }
            ],
            data["changes"],
        )
        fee = rupees(self.event.player_fee)
        self.assertEqual([f"Refund {fee} from order {self.paid_order.order_id}"], data["money"])
        self.assertEqual(["The event starts in 20 days"], [c["text"] for c in data["checks"]])
        self.assertEqual("ok", data["checks"][0]["level"])
        self.assertTrue(data["irreversible"])
        self.assertTrue(data["can_run"], data["cannot_run_reason"])
        with gateway(return_value=ACCEPTED) as refund:
            row = self.run_card(row)
        refund.assert_called_once()
        self.assertEqual("done", row.status)
        self.assertEqual("", row.last_error)
        self.assertTrue(self.gone())
        made = RazorpayRefund.objects.get()
        self.assertEqual(
            (self.line, self.event.player_fee, self.staff, f"Ticket #{self.ticket.id}"),
            (made.line, made.amount, made.created_by, made.reason),
        )
        self.assertEqual(
            [
                "Olga Old was removed from Home's roster.",
                f"Refunded {fee} for Olga Old from order {self.paid_order.order_id}.",
            ],
            row.result,
        )

    def test_unticking_refund_on_the_card_updates_the_money(self) -> None:
        row = self.remove()
        self.assertNotEqual(["No refund"], shown(row, self.staff)["money"])
        client = Client()
        client.force_login(self.staff)
        response = client.put(
            f"/api/ticket/{self.ticket.id}/actions/{row.id}/options",
            data=json.dumps({"options": {"refund": False}}),
            content_type="application/json",
        )
        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual(["No refund"], response.json()["money"])

    def test_remove_without_refund(self) -> None:
        row = self.remove()
        TicketAction.objects.filter(pk=row.pk).update(options={"refund": False})
        row.refresh_from_db()
        self.assertEqual(["No refund"], shown(row, self.staff)["money"])
        with gateway() as refund:
            row = self.run_card(row)
        refund.assert_not_called()
        self.assertEqual("done", row.status)
        self.assertTrue(self.gone())
        self.assertFalse(RazorpayRefund.objects.exists())

    def test_refund_disabled_for_old_order(self) -> None:
        RazorpayTransactionPlayer.objects.filter(pk=self.line.pk).update(amount=None)
        row = self.remove()
        self.assertFalse(row.options["refund"])
        (option,) = shown(row, self.staff)["options"]
        self.assertEqual(
            "This order is too old to refund one line. Refund it from admin.",
            option["disabled_reason"],
        )
        self.assertEqual(["No refund"], shown(row, self.staff)["money"])
        with gateway() as refund:
            row = self.run_card(row)
        refund.assert_not_called()
        self.assertTrue(self.gone())

    def test_no_payment_disables_refund(self) -> None:
        RazorpayTransaction.objects.filter(pk=self.paid_order.pk).update(status="failed")
        (option,) = shown(self.remove(), self.staff)["options"]
        self.assertEqual("No payment found for this place.", option["disabled_reason"])

    def test_swapped_in_player_finds_original_line(self) -> None:
        new = named(self.player("n@x.com", entry=False), "Nina", "New")
        RosterSwap.objects.create(
            event=self.event, team=self.team, out_player=self.her, in_player=new
        )
        Registration.objects.filter(pk=self.reg.pk).update(player=new)
        User.objects.filter(pk=self.admin.pk).update(first_name="Ann", last_name="Admin")
        row = self.remove()
        # The money goes back to whoever paid for the place, not the player in it now
        fee = rupees(self.event.player_fee)
        self.assertEqual(
            f"Refund {fee} to Ann Admin from order {self.paid_order.order_id}",
            shown(row, self.staff)["money"][0],
        )
        with gateway(return_value=ACCEPTED):
            row = self.run_card(row)
        self.assertEqual(self.line, RazorpayRefund.objects.get().line)
        self.assertFalse(Registration.objects.filter(pk=self.reg.pk).exists())

    def test_refund_failure_after_delete_keeps_record(self) -> None:
        row = self.remove()
        with gateway(side_effect=Exception("gateway said no")):
            row = self.run_card(row)
        self.assertEqual("done", row.status)
        self.assertTrue(self.gone())
        failed = "Refund failed for Olga Old: Razorpay refused the refund: gateway said no"
        self.assertEqual(failed, row.last_error)
        self.assertEqual(["Olga Old was removed from Home's roster.", failed], row.result)
        with self.assertRaisesMessage(ActionRefused, "already run"):
            self.run_card(row)

    def test_an_unexpected_refund_error_says_to_check_razorpay(self) -> None:
        with mock.patch(
            "server.ticket.actions.money.refund_line", side_effect=RuntimeError("timed out")
        ):
            row = self.run_card(self.remove())
        self.assertEqual("done", row.status)
        self.assertTrue(self.gone())
        text = "Refund may not have gone through: check Razorpay before refunding again."
        self.assertEqual(text, row.last_error)
        self.assertEqual(text, row.result[-1])

    def test_refund_option_needs_refund_permission(self) -> None:
        self.staff.user_permissions.remove(
            *self.staff.user_permissions.filter(codename="refund_razorpaytransaction")
        )
        self.staff = grant(self.staff)
        row = self.remove()
        self.assertEqual(
            "Needs the server.refund_razorpaytransaction permission. Ask an admin.",
            shown(row, self.staff)["cannot_run_reason"],
        )
        with self.assertRaisesMessage(ActionRefused, "refund_razorpaytransaction"):
            self.run_card(row)
        self.assertFalse(self.gone())
        row = self.run_card(row, refund=False)
        self.assertEqual("done", row.status)
        self.assertTrue(self.gone())

    def test_started_event_warns(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(
            start_date=today() - datetime.timedelta(days=3)
        )
        data = shown(self.remove(), self.staff)
        self.assertEqual(
            [{"level": "warn", "text": "The event started 3 days ago", "staff_only": False}],
            data["checks"],
        )

    def test_stale_registration_gone_blocks(self) -> None:
        row = self.remove()
        Registration.objects.filter(pk=self.reg.pk).delete()
        self.assertEqual(
            ["That registration doesn't exist."],
            [c["text"] for c in shown(row, self.staff)["checks"]],
        )
        with gateway() as refund, self.assertRaisesMessage(ActionRefused, "doesn't exist"):
            self.run_card(row)
        refund.assert_not_called()

    def test_only_the_teams_admin_may_ask(self) -> None:
        stranger = self.player("s@x.com", entry=False).user
        with self.assertRaisesMessage(ActionInvalid, "Only an admin of Home"):
            prepare(
                self.ticket,
                "remove_player",
                {"registration": self.reg.id},
                source="ai",
                by=None,
                asker=stranger,
            )


class TestRefundPayment(MoneyCase):
    def setUp(self) -> None:
        super().setUp()
        self.other: Player = named(self.paid("t@x.com").player, "Tara", "Two")
        self.other_line = RazorpayTransactionPlayer.objects.create(
            transaction=self.paid_order, player=self.other, amount=self.event.player_fee
        )
        RazorpayTransaction.objects.filter(pk=self.paid_order.pk).update(
            amount=2 * self.event.player_fee
        )
        self.paid_order.refresh_from_db()

    def refund(self, **params: Any) -> TicketAction:
        return self.card("refund_payment", order=self.paid_order.order_id, **params)

    def test_refund_whole_order(self) -> None:
        row = self.refund()
        data = shown(row, self.staff)
        both = rupees(2 * self.event.player_fee)
        self.assertEqual(f"Refund order {self.paid_order.order_id}", data["title"])
        self.assertEqual([f"Refund {both} of order {self.paid_order.order_id}"], data["money"])
        warning = (
            "This is a Player Registration, not a subscription. The money goes back, but what "
            "it paid for stays exactly as it is. Undo that by hand if that is what you intend."
        )
        self.assertEqual([{"level": "warn", "text": warning, "staff_only": True}], data["checks"])
        self.assertTrue(data["can_run"], data["cannot_run_reason"])
        ids = iter(["rfnd_1", "rfnd_2"])
        with gateway(side_effect=lambda *a, **k: {"id": next(ids), "status": "processed"}) as gate:
            row = self.run_card(row)
        self.assertEqual(2, gate.call_count)
        self.assertEqual("done", row.status)
        self.assertEqual(2, RazorpayRefund.objects.count())
        fee = rupees(self.event.player_fee)
        self.assertEqual(
            {
                f"Refunded {fee} for Olga Old from order {self.paid_order.order_id}.",
                f"Refunded {fee} for Tara Two from order {self.paid_order.order_id}.",
            },
            set(row.result),
        )
        self.assertTrue(Registration.objects.filter(pk=self.reg.pk).exists())

    def test_refund_one_line(self) -> None:
        row = self.refund(player=self.other.id)
        data = shown(row, self.staff)
        fee = rupees(self.event.player_fee)
        self.assertEqual(
            f"Refund Tara Two's share of order {self.paid_order.order_id}", data["title"]
        )
        self.assertEqual([f"Refund {fee} of order {self.paid_order.order_id}"], data["money"])
        with gateway(return_value=ACCEPTED):
            row = self.run_card(row)
        self.assertEqual(self.other_line, RazorpayRefund.objects.get().line)
        self.assertEqual(
            [f"Refunded {fee} for Tara Two from order {self.paid_order.order_id}."], row.result
        )

    def test_partial_failure_lists_each_refund(self) -> None:
        answers = iter([ACCEPTED, Exception("gateway said no")])

        def answer(*args: Any, **kwargs: Any) -> Any:
            value = next(answers)
            if isinstance(value, Exception):
                raise value
            return value

        with gateway(side_effect=answer):
            row = self.run_card(self.refund())
        self.assertEqual("done", row.status)
        self.assertEqual(2, len(row.result))
        self.assertIn("Refunded", row.result[0])
        failed = (
            "Refund failed for Olga Old: Razorpay refused the refund: gateway said no. "
            "The rest was not refunded."
        )
        self.assertEqual(failed, row.result[1])
        self.assertEqual(failed, row.last_error)
        self.assertEqual(
            f"Done: Order {self.paid_order.order_id} was refunded.{PART_FAILED}",
            TicketMessage.objects.get(ticket=self.ticket).message,
        )

    def test_failure_with_nothing_moved_can_run_again(self) -> None:
        row = self.refund(player=self.other.id)
        with gateway(side_effect=Exception("gateway said no")), self.assertRaisesMessage(
            ActionRefused, "gateway said no"
        ):
            self.run_card(row)
        row.refresh_from_db()
        self.assertEqual("pending", row.status)

    def test_stale_already_refunded_blocks(self) -> None:
        row = self.refund(player=self.other.id)
        whole = self.refund()
        RazorpayRefund.objects.create(
            transaction=self.paid_order,
            line=self.other_line,
            amount=self.event.player_fee,
            status="processed",
        )
        RazorpayRefund.objects.create(
            transaction=self.paid_order,
            line=self.line,
            amount=self.event.player_fee,
            status="processed",
        )
        self.assertEqual(["This line has already been refunded."], self.checks(row))
        self.assertEqual(["This order has already been refunded."], self.checks(whole))
        with gateway() as gate:
            with self.assertRaisesMessage(ActionRefused, "already been refunded"):
                self.run_card(row)
            with self.assertRaisesMessage(ActionRefused, "already been refunded"):
                self.run_card(whole)
        gate.assert_not_called()

    def test_unpaid_order_blocks(self) -> None:
        RazorpayTransaction.objects.filter(pk=self.paid_order.pk).update(status="created")
        self.assertEqual(["This order was never paid."], self.checks(self.refund()))

    def test_person_not_on_order_is_invalid(self) -> None:
        stranger = self.player("s@x.com", entry=False)
        with self.assertRaisesMessage(ActionInvalid, "isn't on order"):
            self.refund(player=stranger.id)

    def test_payer_or_team_admin_may_ask(self) -> None:
        params = {"order": self.paid_order.order_id}
        prepare(self.ticket, "refund_payment", params, source="ai", by=None, asker=self.admin)
        stranger = self.player("s@x.com", entry=False).user
        with self.assertRaisesMessage(ActionInvalid, "Only the payer"):
            prepare(self.ticket, "refund_payment", params, source="ai", by=None, asker=stranger)

    def test_creator_sees_no_money(self) -> None:
        data = shown(self.refund(), self.admin)
        self.assertIsNone(data["money"])
        self.assertIsNone(data["options"])


@override_settings(STORAGES=ADMIN_STORAGES)
class TestAdminRefundPagesUnchanged(MoneyCase):
    def test_admin_refund_pages_unchanged(self) -> None:
        """The admin pages still read the same: their own tests in
        test_subscription_admin.py cover the text; this checks they share it."""
        warning = (
            "This is a Player Registration, not a subscription. The money goes back, but the "
            "registration stays exactly as it is. Remove it by hand if that is what you intend."
        )
        self.assertEqual(([], [warning]), describe_line_refund(self.line))
        changes, warnings = describe_order_refund(self.paid_order)
        self.assertEqual([], changes)
        self.assertEqual(1, len(warnings))
        self.client.force_login(self.staff)
        response = self.client.get(reverse("admin:refund_line", args=[self.line.pk]))
        self.assertContains(response, "registration stays exactly as it is")
