"""The cards that remove a paid player from a roster or refund a payment."""

import datetime
import json
from typing import Any
from unittest import mock

from django.contrib.admin.models import LogEntry
from django.contrib.contenttypes.models import ContentType
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone
from razorpay.resources.payment import Payment

from server.core.models import Player, Team, User
from server.receipts.models import Receipt
from server.receipts.money import rupees
from server.registration.models import RosterEntry, RosterMove, RosterSwap
from server.series.models import Series
from server.subscription.describe import describe_line_refund, describe_order_refund
from server.tests.base import create_event
from server.tests.test_subscription_admin import ADMIN_STORAGES
from server.tests.test_ticket_actions_framework import grant, shown
from server.tests.test_ticket_actions_roster import RosterCase, named
from server.ticket.actions.base import ACTIONS, ActionInvalid
from server.ticket.actions.roster import CHANGED
from server.ticket.actions.runner import ActionRefused, prepare, set_options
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
# Razorpay gives each refund its own id
REFUNDS = [{"id": f"rfnd_{n}", "status": "processed"} for n in range(1, 4)]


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
        self.assertEqual([f"Refund {fee} from {self.paid_order.order_id}"], data["money"])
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
                f"Refunded {fee} for Olga Old from {self.paid_order.order_id}.",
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
            f"Refund {fee} to Ann Admin from {self.paid_order.order_id}",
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
            'Ask an admin for the "Can refund payments" permission to run this.',
            shown(row, self.staff)["cannot_run_reason"],
        )
        with self.assertRaisesMessage(ActionRefused, "Can refund payments"):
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


class TestRemovePlayers(MoneyCase):
    def setUp(self) -> None:
        super().setUp()
        self.regs = [self.reg]
        self.orders = [self.paid_order]
        for email, first, last in [("t@x.com", "Tara", "Two"), ("u@x.com", "Uma", "Usha")]:
            reg = self.paid(email)
            named(reg.player, first, last)
            self.orders.append(self.order(reg.player, self.team))
            RosterEntry.objects.create(event=self.event, team=self.team, player=reg.player)
            self.regs.append(reg)
        self.fee = rupees(self.event.player_fee)

    def remove(self, regs: list[Registration] | None = None) -> TicketAction:
        return self.card("remove_players", registrations=[r.id for r in regs or self.regs])

    def left(self) -> list[Registration]:
        return list(Registration.objects.filter(pk__in=[r.pk for r in self.regs]))

    def limit(self, n: int | None) -> None:
        if n is None:
            Event.objects.filter(pk=self.event.pk).update(series=None)
        else:
            Event.objects.filter(pk=self.event.pk).update(series=self.series)
            Series.objects.filter(pk=self.series.pk).update(event_max_players_total=n)

    def test_remove_three_and_refund_each(self) -> None:
        row = self.remove()
        data = shown(row, self.staff)
        self.assertEqual(
            f"Remove 3 players from Home's roster for {self.event.title}", data["title"]
        )
        self.assertEqual(
            [
                ("Roster", f"{name} on Home", "removed")
                for name in ["Olga Old", "Tara Two", "Uma Usha"]
            ],
            [(c["label"], c["before"], c["after"]) for c in data["changes"]],
        )
        self.assertEqual(
            [
                *[f"Refund {self.fee} from {order.order_id}" for order in self.orders],
                f"Total refund {rupees(3 * self.event.player_fee)}",
            ],
            data["money"],
        )
        self.assertEqual(
            [
                ("ok", "The event starts in 20 days"),
                ("ok", "Roster 3 → 0, within the limit of 3"),
            ],
            [(c["level"], c["text"]) for c in data["checks"]],
        )
        self.assertTrue(data["irreversible"])
        self.assertTrue(data["can_run"], data["cannot_run_reason"])
        with gateway(side_effect=REFUNDS) as refund:
            row = self.run_card(row)
        self.assertEqual(3, refund.call_count)
        self.assertEqual(("done", ""), (row.status, row.last_error))
        self.assertEqual([], self.left())
        self.assertFalse(RosterEntry.objects.filter(event=self.event, team=self.team).exists())
        self.assertEqual(
            {(order.pk, self.event.player_fee) for order in self.orders},
            set(RazorpayRefund.objects.values_list("transaction", "amount")),
        )
        self.assertEqual(
            [
                "Olga Old was removed from Home's roster.",
                "Tara Two was removed from Home's roster.",
                "Uma Usha was removed from Home's roster.",
                *[
                    f"Refunded {self.fee} for {name} from {order.order_id}."
                    for name, order in zip(
                        ["Olga Old", "Tara Two", "Uma Usha"], self.orders, strict=True
                    )
                ],
            ],
            row.result,
        )
        for reg in self.regs:
            self.assertTrue(
                LogEntry.objects.filter(
                    content_type=ContentType.objects.get_for_model(Player),
                    object_id=str(reg.player_id),
                ).exists()
            )
        self.assertEqual(
            "Done: 3 players were removed from Home's roster.",
            TicketMessage.objects.get(ticket=self.ticket).message,
        )

    def test_without_refund(self) -> None:
        row = self.remove()
        row = set_options(row, {"refund": False})
        self.assertEqual(["No refund"], shown(row, self.staff)["money"])
        with gateway() as refund:
            row = self.run_card(row)
        refund.assert_not_called()
        self.assertEqual("done", row.status)
        self.assertEqual([], self.left())
        self.assertFalse(RazorpayRefund.objects.exists())

    def test_an_old_order_warns_and_the_others_are_refunded(self) -> None:
        RazorpayTransactionPlayer.objects.filter(pk=self.line.pk).update(amount=None)
        row = self.remove()
        data = shown(row, self.staff)
        self.assertTrue(row.options["refund"])
        self.assertEqual(
            [f"Refund {self.fee} from {order.order_id}" for order in self.orders[1:]]
            + [f"Total refund {rupees(2 * self.event.player_fee)}"],
            data["money"],
        )
        self.assertIn(
            "No refund for Olga Old: This order is too old to refund one line. "
            "Refund it from admin.",
            self.checks(row, "warn"),
        )
        with gateway(side_effect=REFUNDS) as refund:
            row = self.run_card(row)
        self.assertEqual(2, refund.call_count)
        self.assertEqual([], self.left())
        self.assertEqual(
            {order.pk for order in self.orders[1:]},
            set(RazorpayRefund.objects.values_list("transaction", flat=True)),
        )

    def test_a_failed_refund_stops_the_rest(self) -> None:
        row = self.remove()
        with gateway(side_effect=[ACCEPTED, Exception("gateway said no")]) as refund:
            row = self.run_card(row)
        self.assertEqual(2, refund.call_count)
        self.assertEqual("done", row.status)
        self.assertEqual([], self.left())
        failed = (
            "Refund failed for Tara Two: Razorpay refused the refund: gateway said no. "
            "The rest was not refunded."
        )
        self.assertEqual(failed, row.last_error)
        self.assertEqual(
            [
                f"Refunded {self.fee} for Olga Old from {self.orders[0].order_id}.",
                failed,
                # The players are gone, so this is the only record of who is still owed
                (
                    f"Not refunded: Tara Two, {self.fee} from {self.orders[1].order_id}. "
                    "The refund failed."
                ),
                (
                    f"Not refunded: Uma Usha, {self.fee} from {self.orders[2].order_id}. "
                    "An earlier refund failed."
                ),
            ],
            row.result[3:],
        )
        self.assertFalse(RazorpayRefund.objects.filter(transaction=self.orders[2]).exists())

    def test_the_first_refund_failing_says_the_rest_was_not_refunded(self) -> None:
        with gateway(side_effect=Exception("gateway said no")) as refund:
            row = self.run_card(self.remove())
        refund.assert_called_once()
        self.assertTrue(row.last_error.endswith("The rest was not refunded."), row.last_error)

    def test_an_unexpected_refund_error_names_whom_to_check(self) -> None:
        with mock.patch(
            "server.ticket.actions.money.refund_line", side_effect=RuntimeError("timed out")
        ):
            row = self.run_card(self.remove())
        self.assertEqual(
            [
                (
                    "Refund may not have gone through: check Razorpay before refunding again. "
                    "The rest was not refunded."
                ),
                f"Check Razorpay: Olga Old, {self.fee} from {self.orders[0].order_id}.",
                (
                    f"Not refunded: Tara Two, {self.fee} from {self.orders[1].order_id}. "
                    "An earlier refund failed."
                ),
                (
                    f"Not refunded: Uma Usha, {self.fee} from {self.orders[2].order_id}. "
                    "An earlier refund failed."
                ),
            ],
            row.result[3:],
        )

    def test_a_payment_that_cannot_be_refunded_at_the_run_is_named(self) -> None:
        row = self.remove()
        RazorpayTransactionPlayer.objects.filter(pk=self.line.pk).update(amount=None)
        with gateway(side_effect=REFUNDS):
            row = self.run_card(row)
        self.assertEqual(("done", ""), (row.status, row.last_error))
        self.assertIn(
            f"Not refunded: Olga Old, from {self.paid_order.order_id}. This order is too old "
            "to refund one line. Refund it from admin.",
            row.result,
        )

    def test_two_places_paid_by_one_payment_are_refunded_once(self) -> None:
        # Nina took Olga's place, then Olga came back: both trace to Olga's payment
        nina = named(self.player("n@x.com", entry=False), "Nina", "New")
        RosterSwap.objects.create(
            event=self.event, team=self.team, out_player=self.her, in_player=nina
        )
        hers = Registration.objects.create(event=self.event, team=self.team, player=nina)
        row = self.remove([self.reg, hers])
        data = shown(row, self.staff)
        self.assertEqual([f"Refund {self.fee} from {self.paid_order.order_id}"], data["money"])
        self.assertIn(
            "Nina New's place was paid by the same payment as Olga Old's; refunded once",
            self.checks(row, "warn"),
        )
        with gateway(side_effect=REFUNDS) as refund:
            row = self.run_card(row)
        refund.assert_called_once()
        self.assertEqual(("done", ""), (row.status, row.last_error))
        self.assertEqual(self.line, RazorpayRefund.objects.get().line)

    def test_a_player_who_paid_again_after_a_swap_gets_both_refunds(self) -> None:
        # Nina took Olga's place, then Olga came back and paid a second time: Nina's
        # place traces back to Olga's first payment, so Olga's second is the other one
        nina = named(self.player("n@x.com", entry=False), "Nina", "New")
        RosterSwap.objects.create(
            event=self.event, team=self.team, out_player=self.her, in_player=nina
        )
        hers = Registration.objects.create(event=self.event, team=self.team, player=nina)
        again = self.order(self.her, self.team, n=2)
        row = self.remove([self.reg, hers])
        data = shown(row, self.staff)
        self.assertEqual(
            {self.paid_order.order_id, again.order_id},
            {line.rsplit(" ", 1)[1] for line in data["money"] if line.startswith("Refund ")},
        )
        self.assertFalse([c for c in self.checks(row, "warn") if "refunded once" in c])
        with gateway(side_effect=REFUNDS) as refund:
            row = self.run_card(row)
        self.assertEqual(2, refund.call_count)
        self.assertEqual(("done", ""), (row.status, row.last_error))
        self.assertEqual(
            {self.paid_order.pk, again.pk},
            set(RazorpayRefund.objects.values_list("transaction", flat=True)),
        )

    def test_a_payer_who_stays_keeps_her_payment(self) -> None:
        # Olga's place went to Nina, then to Pam; Olga came back and paid again. Both
        # places removed trace to Olga's first payment, and her second keeps her own place
        nina = named(self.player("n@x.com", entry=False), "Nina", "New")
        pam = named(self.player("p@x.com", entry=False), "Pam", "Pal")
        for out, into in [(self.her, nina), (nina, pam)]:
            RosterSwap.objects.create(
                event=self.event, team=self.team, out_player=out, in_player=into
            )
        removed = [
            Registration.objects.create(event=self.event, team=self.team, player=player)
            for player in (nina, pam)
        ]
        again = self.order(self.her, self.team, n=2)
        row = self.remove(removed)
        self.assertIn(
            "Pam Pal's place was paid by the same payment as Nina New's; refunded once",
            self.checks(row, "warn"),
        )
        with gateway(side_effect=REFUNDS) as refund:
            row = self.run_card(row)
        refund.assert_called_once()
        self.assertEqual(self.line, RazorpayRefund.objects.get().line)
        self.assertFalse(RazorpayRefund.objects.filter(transaction=again).exists())

    def test_a_spare_payment_is_looked_for_on_this_team(self) -> None:
        # Olga moved from Home to Rivals with her payment, and Nina took her place
        # there. Another Home payment of Olga's is not a payment for a Rivals place
        rival = Team.objects.create(name="Rivals")
        RosterMove.objects.create(
            event=self.event,
            player=self.her,
            from_team=self.team,
            to_team=rival,
            line=self.line,
        )
        Registration.objects.filter(pk=self.reg.pk).update(team=rival)
        nina = named(self.player("n@x.com", entry=False), "Nina", "New")
        RosterSwap.objects.create(event=self.event, team=rival, out_player=self.her, in_player=nina)
        hers = Registration.objects.create(event=self.event, team=rival, player=nina)
        home = self.order(self.her, self.team, n=2)
        row = self.remove([self.reg, hers])
        with gateway(side_effect=REFUNDS) as refund:
            row = self.run_card(row)
        refund.assert_called_once()
        self.assertEqual(self.line, RazorpayRefund.objects.get().line)
        self.assertFalse(RazorpayRefund.objects.filter(transaction=home).exists())

    def test_a_refund_saved_before_an_error_is_not_also_flagged(self) -> None:
        def saved_then_broke(line: RazorpayTransactionPlayer, *args: Any) -> None:
            RazorpayRefund.objects.create(
                transaction=line.transaction,
                line=line,
                amount=line.amount or 0,
                status=RazorpayRefund.Status.PROCESSED,
            )
            raise RuntimeError("the refund note failed")

        with mock.patch("server.ticket.actions.money.refund_line", side_effect=saved_then_broke):
            row = self.run_card(self.remove())
        self.assertIn(
            f"Refunded {self.fee} for Olga Old from {self.orders[0].order_id}.", row.result
        )
        self.assertFalse([line for line in row.result if line.startswith("Check Razorpay")])
        self.assertIn(
            f"Not refunded: Tara Two, {self.fee} from {self.orders[1].order_id}. "
            "An earlier refund failed.",
            row.result,
        )

    def test_one_order_paying_for_several_players(self) -> None:
        """Nationals: an admin pays for the whole roster in one order."""
        tara, uma = self.regs[1].player, self.regs[2].player
        RazorpayTransactionPlayer.objects.filter(transaction__in=self.orders[1:]).update(
            transaction=self.paid_order
        )
        RazorpayTransaction.objects.filter(pk=self.paid_order.pk).update(
            amount=3 * self.event.player_fee
        )
        Receipt.objects.create(
            kind=Receipt.Kind.RECEIPT,
            transaction=self.paid_order,
            number="IU/1",
            financial_year="2026-27",
            sequence=1,
            issued_at=timezone.now(),
            payer_name="Kiran",
            lines=[],
            total=3 * self.event.player_fee,
            order_id=self.paid_order.order_id,
        )
        row = self.remove()
        data = shown(row, self.staff)
        self.assertEqual(1, len(data["emails"]), data["emails"])
        with gateway(side_effect=REFUNDS) as refund:
            row = self.run_card(row)
        self.assertEqual(3, refund.call_count)
        made = RazorpayRefund.objects.filter(transaction=self.paid_order)
        self.assertEqual(
            {self.her.pk, tara.pk, uma.pk}, set(made.values_list("line__player", flat=True))
        )
        self.assertLessEqual(sum(r.amount for r in made), 3 * self.event.player_fee)

    def test_a_registration_moved_after_preparing_removes_no_one(self) -> None:
        row = self.remove()
        rival = Team.objects.create(name="Rivals")
        action = ACTIONS["remove_players"]
        objs = action.resolve(row.params)
        Registration.objects.filter(pk=self.regs[1].pk).update(team=rival)
        with gateway() as refund, self.assertRaisesMessage(ActionRefused, "one team's roster"):
            self.run_card(row)
        # Under the run's lock too, for a move that lands after the card was checked
        with self.assertRaisesMessage(ActionRefused, CHANGED):
            action.run(objs, {"refund": True}, self.staff, self.ticket)
        refund.assert_not_called()
        self.assertEqual(3, len(self.left()))

    def test_a_swapped_in_player_refunds_whoever_paid(self) -> None:
        new = named(self.player("n@x.com", entry=False), "Nina", "New")
        RosterSwap.objects.create(
            event=self.event, team=self.team, out_player=self.her, in_player=new
        )
        Registration.objects.filter(pk=self.reg.pk).update(player=new)
        User.objects.filter(pk=self.admin.pk).update(first_name="Ann", last_name="Admin")
        row = self.remove()
        self.assertEqual(
            f"Refund {self.fee} to Ann Admin from {self.paid_order.order_id}",
            shown(row, self.staff)["money"][0],
        )
        with gateway(side_effect=REFUNDS):
            row = self.run_card(row)
        self.assertIn(self.line, [r.line for r in RazorpayRefund.objects.all()])
        self.assertEqual([], self.left())

    def test_players_on_two_teams_or_events_are_refused(self) -> None:
        rival = Team.objects.create(name="Rivals")
        other = Registration.objects.create(
            event=self.event, team=rival, player=self.player("r@x.com", entry=False)
        )
        later = create_event("Later Open")
        elsewhere = Registration.objects.create(
            event=later, team=self.team, player=self.player("e@x.com", entry=False)
        )
        for odd in [other, elsewhere]:
            with self.subTest(odd=odd), self.assertRaisesMessage(
                ActionInvalid, "All the players must be on one team's roster for one event."
            ):
                self.remove([self.reg, odd])

    def test_a_missing_registration_is_refused(self) -> None:
        with self.assertRaisesMessage(ActionInvalid, "Registration 999999 doesn't exist."):
            self.card("remove_players", registrations=[self.reg.id, 999999])

    def test_only_the_teams_admin_may_ask(self) -> None:
        stranger = self.player("s@x.com", entry=False).user
        params = {"registrations": [r.id for r in self.regs]}
        with self.assertRaisesMessage(ActionInvalid, "Only an admin of Home"):
            prepare(self.ticket, "remove_players", params, source="ai", by=None, asker=stranger)
        row = prepare(self.ticket, "remove_players", params, source="ai", by=None, asker=self.admin)
        self.assertEqual(sorted(r.id for r in self.regs), row.params["registrations"])

    def test_a_registration_deleted_after_preparing_removes_no_one(self) -> None:
        row = self.remove()
        self.regs[1].delete()
        self.assertIn("Registration", " ".join(self.checks(row)))
        with gateway() as refund, self.assertRaisesMessage(ActionRefused, "doesn't exist"):
            self.run_card(row)
        refund.assert_not_called()
        self.assertEqual([self.regs[0].pk, self.regs[2].pk], [r.pk for r in self.left()])

    def test_a_registration_gone_under_the_lock_removes_no_one(self) -> None:
        row = self.remove()
        action = ACTIONS["remove_players"]
        objs = action.resolve(row.params)
        self.regs[2].delete()
        with self.assertRaisesMessage(ActionRefused, "doesn't exist"):
            action.run(objs, {"refund": True}, self.staff, self.ticket)
        self.assertEqual([self.regs[0].pk, self.regs[1].pk], [r.pk for r in self.left()])

    def test_roster_check_against_the_limit(self) -> None:
        for email in ["v@x.com", "w@x.com"]:
            self.paid(email)
        self.paid("x@x.com", is_playing=False)
        for limit, regs, check in [
            (3, self.regs[:2], ("ok", "Roster 5 → 3, within the limit of 3")),
            (3, self.regs[:1], ("warn", "Roster 5 → 4, still over the limit of 3")),
            (None, self.regs[:1], ("ok", "Roster 5 → 4")),
        ]:
            with self.subTest(limit=limit, n=len(regs)):
                self.limit(limit)
                data = shown(self.remove(regs), self.staff)
                self.assertEqual(check, (data["checks"][1]["level"], data["checks"][1]["text"]))

    def test_roster_check_against_a_matching_limit(self) -> None:
        Player.objects.filter(registration__in=self.regs).update(match_up="F")
        Event.objects.filter(pk=self.event.pk).update(series=None, max_roster_female=1)
        data = shown(self.remove(self.regs[:1]), self.staff)
        self.assertIn(
            ("warn", "2 female-matching players left, still over the limit of 1"),
            [(c["level"], c["text"]) for c in data["checks"]],
        )
        data = shown(self.remove(self.regs[:2]), self.staff)
        self.assertNotIn("warn", [c["level"] for c in data["checks"]])

    def test_a_non_player_removed_does_not_lower_the_count(self) -> None:
        Registration.objects.filter(pk=self.regs[2].pk).update(is_playing=False)
        data = shown(self.remove(), self.staff)
        self.assertEqual("Roster 2 → 0, within the limit of 3", data["checks"][1]["text"])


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
        self.assertEqual(f"Refund {self.paid_order.order_id}", data["title"])
        self.assertEqual([f"Refund {both} of {self.paid_order.order_id}"], data["money"])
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
                f"Refunded {fee} for Olga Old from {self.paid_order.order_id}.",
                f"Refunded {fee} for Tara Two from {self.paid_order.order_id}.",
            },
            set(row.result),
        )
        self.assertTrue(Registration.objects.filter(pk=self.reg.pk).exists())

    def test_refund_one_line(self) -> None:
        row = self.refund(player=self.other.id)
        data = shown(row, self.staff)
        fee = rupees(self.event.player_fee)
        self.assertEqual(f"Refund Tara Two's share of {self.paid_order.order_id}", data["title"])
        self.assertEqual([f"Refund {fee} of {self.paid_order.order_id}"], data["money"])
        with gateway(return_value=ACCEPTED):
            row = self.run_card(row)
        self.assertEqual(self.other_line, RazorpayRefund.objects.get().line)
        self.assertEqual(
            [f"Refunded {fee} for Tara Two from {self.paid_order.order_id}."], row.result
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
            f"Done: {self.paid_order.order_id} was refunded.{PART_FAILED}",
            TicketMessage.objects.get(ticket=self.ticket).message,
        )

    def test_failure_with_nothing_moved_can_run_again(self) -> None:
        row = self.refund(player=self.other.id)
        with (
            gateway(side_effect=Exception("gateway said no")),
            self.assertRaisesMessage(ActionRefused, "gateway said no"),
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
        with self.assertRaisesMessage(ActionInvalid, "isn't on"):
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
