"""The card that moves a paid membership to the player it was meant for."""

import datetime
from typing import Any

from django.contrib.admin.models import LogEntry
from django.db import transaction

from server.core.models import Player
from server.receipts.issue import issue_receipt
from server.receipts.models import Receipt
from server.receipts.money import rupees
from server.season.models import Season
from server.subscription import purchase
from server.subscription.models import SponsorshipGrant, Subscription, SubscriptionPlan
from server.subscription.refunds import refund_line
from server.tests.base import not_none
from server.tests.test_subscription_model import make_player
from server.tests.test_ticket_actions_framework import grant, shown
from server.tests.test_ticket_actions_money import ACCEPTED, gateway
from server.tests.test_ticket_actions_roster import named
from server.tests.test_ticket_api import HandledTicketTestCase
from server.tests.utils import sent_emails
from server.ticket.actions.base import ACTIONS, ActionInvalid, clean_params
from server.ticket.actions.runner import ActionRefused, prepare, run_action
from server.ticket.agent import run
from server.ticket.models import TicketAction, TicketMessage
from server.transaction.models import (
    RazorpayRefund,
    RazorpayTransaction,
    RazorpayTransactionPlayer,
)
from server.utils import today


class MembershipCase(HandledTicketTestCase):
    """Tickets #299, #461: the creator paid a membership for the wrong account."""

    def setUp(self) -> None:
        super().setUp()
        self.staff = grant(self.staff, "change_subscription", "change_razorpaytransaction")
        self.ticket.is_private = True
        self.ticket.save()
        self.season = Season.objects.get(name="Season 2026-2027")
        self.regular = self.plan("regular")
        self.old = named(make_player("old@x.com"), "Olga", "Old")
        self.new = named(make_player("new@x.com"), "Nina", "New")
        self.order = self.pay(self.old, self.regular, "order_m")
        self.line = RazorpayTransactionPlayer.objects.get(transaction=self.order)

    def plan(self, slug: str) -> SubscriptionPlan:
        return SubscriptionPlan.objects.get(season=self.season, type__slug=slug)

    def pay(
        self, player: Player, plan: SubscriptionPlan, order_id: str, amount: int | None = None
    ) -> RazorpayTransaction:
        amount = plan.amount if amount is None else amount
        order = RazorpayTransaction.objects.create(
            order_id=order_id,
            payment_id=f"pay_{order_id}",
            amount=amount,
            currency="INR",
            user=self.creator,
            season=self.season,
            status="completed",
        )
        RazorpayTransactionPlayer.objects.create(
            transaction=order, player=player, plan=plan, amount=amount
        )
        purchase.fulfil(order, notify=False)
        # Orders here have no receipt; the receipt block has its own test
        Receipt.objects.filter(transaction=order).delete()
        return order

    def params(self, to: Player | None = None) -> dict[str, Any]:
        return {
            "order": self.order.order_id,
            "player": self.old.id,
            "to_player": (to or self.new).id,
        }

    def card(self, to: Player | None = None) -> TicketAction:
        return prepare(
            self.ticket,
            "transfer_membership",
            self.params(to),
            source="staff",
            by=self.staff,
            asker=None,
        )

    def run_card(self, row: TicketAction) -> TicketAction:
        with self.captureOnCommitCallbacks(execute=True):
            return run_action(row.id, self.staff, {})

    def blocks(self, row: TicketAction) -> list[str]:
        return [c["text"] for c in shown(row, self.staff)["checks"] if c["level"] == "block"]

    def held(self, player: Player) -> Subscription:
        return Subscription.objects.get(player=player, season=self.season)


class TestMove(MembershipCase):
    def test_preview(self) -> None:
        data = shown(self.card(), self.staff)
        self.assertEqual("Move Olga Old's Season 2026-2027 membership to Nina New", data["title"])
        tier = self.regular.type.name
        self.assertEqual(
            [
                ("Olga Old's membership", tier, "None"),
                ("Nina New's membership", "None", tier),
                ("Person paid for on order_m", "Olga Old", "Nina New"),
            ],
            [(c["label"], c["before"], c["after"]) for c in data["changes"]],
        )
        self.assertEqual(
            [
                f"No money moves. The {rupees(self.regular.amount)} paid on order_m now counts for Nina New."
            ],
            data["money"],
        )
        self.assertEqual(
            [
                "Olga Old (the player it moves from)",
                "Nina New (the new member, with their membership details)",
            ],
            data["emails"],
        )
        self.assertEqual([], self.blocks(self.card()))
        self.assertTrue(data["can_run"], data["cannot_run_reason"])

    def test_run_moves_the_membership(self) -> None:
        before = self.held(self.old)
        row = self.run_card(self.card())

        self.assertEqual("done", row.status, row.last_error)
        self.assertEqual(
            ["Olga Old's Season 2026-2027 membership was moved to Nina New."], row.result
        )
        old = self.held(self.old)
        self.assertEqual(before.pk, old.pk)
        self.assertFalse(old.is_active)
        self.assertIsNotNone(old.refunded_at)
        self.assertEqual(0, old.amount_paid)
        new = self.held(self.new)
        self.assertEqual(
            (True, None, self.regular, self.regular.amount),
            (new.is_active, new.refunded_at, new.plan, new.amount_paid),
        )
        self.assertEqual(
            (self.season.start_date, self.season.end_date), (new.start_date, new.end_date)
        )
        self.assertFalse(new.waiver_valid)
        self.line.refresh_from_db()
        self.assertEqual((self.new, new), (self.line.player, self.line.subscription))
        self.new.refresh_from_db()
        self.assertTrue(self.new.iu_id)
        self.assertFalse(RazorpayRefund.objects.exists())
        self.order.refresh_from_db()
        self.assertEqual("completed", self.order.status)
        logged = {(e.object_id, e.change_message) for e in LogEntry.objects.all()}
        title = f"Ticket #{self.ticket.id}: Move Olga Old's Season 2026-2027 membership to Nina New"
        self.assertEqual(
            {(str(old.pk), title), (str(new.pk), title), (self.order.order_id, title)}, logged
        )
        self.assertEqual(
            "Done: Olga Old's Season 2026-2027 membership was moved to Nina New.",
            TicketMessage.objects.get(ticket=self.ticket).message,
        )
        to = {(m.subject, m.to[0]) for m in sent_emails()}
        moved = "An India Ultimate membership was moved"
        self.assertIn(("Your India Ultimate subscription", "new@x.com"), to)
        self.assertIn((moved, "old@x.com"), to)
        # The payer asked on the ticket, so the ticket message tells them
        self.assertNotIn((moved, "creator@example.com"), to)
        theirs = next(m for m in sent_emails() if m.to == ["new@x.com"]).body
        self.assertIn("India Ultimate moved a paid membership to you", theirs)
        self.assertNotIn("Thank you for your payment", theirs)
        told = next(m for m in sent_emails() if m.to == ["old@x.com"]).body
        self.assertIn("raise a help ticket", told)
        self.assertNotIn(f"Ticket #{self.ticket.id}", told)

    def test_payer_who_is_not_the_creator_is_told(self) -> None:
        other = make_player("payer@x.com").user
        RazorpayTransaction.objects.filter(pk=self.order.pk).update(user=other)
        data = shown(self.card(), self.staff)
        self.assertIn("Unnamed account (the payer)", data["emails"])
        self.run_card(self.card())
        self.assertIn(["payer@x.com"], [m.to for m in sent_emails()])

    def test_a_row_the_new_player_already_has_is_reused(self) -> None:
        left = Subscription.objects.create(
            player=self.new,
            season=self.season,
            start_date=self.season.start_date,
            end_date=self.season.end_date,
            waiver_valid=True,
        )
        row = self.run_card(self.card())
        self.assertEqual("done", row.status, row.last_error)
        new = self.held(self.new)
        self.assertEqual((left.pk, True, True), (new.pk, new.is_active, new.waiver_valid))

    def test_a_receipt_stays_and_staff_are_warned(self) -> None:
        with transaction.atomic():
            receipt = not_none(issue_receipt(self.order, notify=False))
        row = self.card()
        warning = {
            "level": "warn",
            "text": f"Receipt {receipt.number} still names Olga Old. Receipts can't be "
            "changed; the payer, amount and order on it stay correct.",
            "staff_only": True,
        }
        data = shown(row, self.staff)
        self.assertIn(warning, data["checks"])
        self.assertEqual([], self.blocks(row))
        self.assertNotIn(warning, shown(row, self.creator)["checks"])
        row = self.run_card(row)
        self.assertEqual("done", row.status, row.last_error)
        self.assertTrue(self.held(self.new).is_active)
        receipt.refresh_from_db()
        self.assertIn("Olga Old", str(receipt.lines))

    def test_a_card_runs_once(self) -> None:
        first, second = self.card(), self.card()
        self.run_card(first)
        with self.assertRaisesMessage(ActionRefused, "This card has already run."):
            self.run_card(first)
        # A second card for the same move: Olga is no longer on the order
        self.assertEqual(["That person isn't on order_m."], self.blocks(second))
        with self.assertRaisesMessage(ActionRefused, "isn't on order_m"):
            self.run_card(second)
        self.assertEqual(1, Subscription.objects.filter(player=self.new).count())


class TestAfterTheMove(MembershipCase):
    def test_a_later_refund_takes_it_back_from_the_new_player(self) -> None:
        self.run_card(self.card())
        line = RazorpayTransactionPlayer.objects.get(transaction=self.order)
        with gateway(return_value=ACCEPTED):
            refund_line(line, self.staff, "Ticket")
        refund = RazorpayRefund.objects.get()
        self.assertEqual((line, self.regular.amount), (refund.line, refund.amount))
        new, old = self.held(self.new), self.held(self.old)
        self.assertEqual((False, 0), (new.is_active, new.amount_paid))
        self.assertIsNotNone(new.refunded_at)
        self.assertFalse(old.is_active)

    def test_only_the_chosen_line_moves(self) -> None:
        tara = named(make_player("t@x.com"), "Tara", "Two")
        other = RazorpayTransactionPlayer.objects.create(
            transaction=self.order, player=tara, plan=self.regular, amount=self.regular.amount
        )
        RazorpayTransaction.objects.filter(pk=self.order.pk).update(amount=2 * self.regular.amount)
        purchase.fulfil(self.order, notify=False)
        Receipt.objects.filter(transaction=self.order).delete()
        theirs = self.held(tara)
        row = self.run_card(self.card())
        self.assertEqual("done", row.status, row.last_error)
        other.refresh_from_db()
        self.assertEqual((tara, theirs), (other.player, other.subscription))
        theirs.refresh_from_db()
        self.assertEqual((True, None), (theirs.is_active, theirs.refunded_at))
        self.assertEqual(
            {self.new, tara},
            {line.player for line in self.order.razorpaytransactionplayer_set.all()},
        )


class TestBlocks(MembershipCase):
    def test_unpaid_order(self) -> None:
        RazorpayTransaction.objects.filter(pk=self.order.pk).update(status="created")
        self.assertEqual(["This order was never paid."], self.blocks(self.card()))
        RazorpayTransaction.objects.filter(pk=self.order.pk).update(status="refunded")
        self.assertEqual(["This order has been refunded."], self.blocks(self.card()))

    def test_refunded_line(self) -> None:
        RazorpayRefund.objects.create(
            transaction=self.order, line=self.line, amount=self.regular.amount, status="processed"
        )
        self.assertIn("This line has already been refunded.", self.blocks(self.card()))

    def test_not_a_membership(self) -> None:
        RazorpayTransaction.objects.filter(pk=self.order.pk).update(type="player-reg")
        self.assertEqual(["This order didn't pay for a membership."], self.blocks(self.card()))

    def test_payment_never_applied(self) -> None:
        RazorpayTransactionPlayer.objects.filter(pk=self.line.pk).update(subscription=None)
        self.assertEqual(
            ["This payment was never applied to a membership. Move it by hand."],
            self.blocks(self.card()),
        )

    def test_new_player_already_holds_one(self) -> None:
        community = self.plan("community")
        self.pay(self.new, community, "order_n")
        self.assertEqual(
            [f"Nina New already holds {community.type.name} for Season 2026-2027."],
            self.blocks(self.card()),
        )

    def test_tier_needing_approval(self) -> None:
        discounted = self.plan("discounted")
        self.old = named(make_player("d@x.com"), "Dev", "Disc")
        SponsorshipGrant.objects.create(player=self.old, season=self.season)
        self.order = self.pay(self.old, discounted, "order_d")
        self.assertEqual(
            [f"{discounted.type.name} needs approval, and Nina New has none for Season 2026-2027."],
            self.blocks(self.card()),
        )

    def test_later_payment_on_the_membership(self) -> None:
        community = self.plan("community")
        self.line.plan = community
        self.line.amount = community.amount
        self.line.save()
        Subscription.objects.filter(player=self.old).update(
            plan=community, amount_paid=community.amount
        )
        upgrade = self.pay(
            self.old, self.regular, "order_u", self.regular.amount - community.amount
        )
        self.assertEqual(
            self.held(self.old),
            RazorpayTransactionPlayer.objects.get(transaction=upgrade).subscription,
        )
        self.assertEqual(
            ["A later payment on this membership has not been refunded. Move it by hand."],
            self.blocks(self.card()),
        )
        # The upgrade on its own doesn't pay for the whole tier
        self.order = upgrade
        self.assertEqual(
            ["This payment is only part of the membership. Move it by hand."],
            self.blocks(self.card()),
        )

    def test_new_player_already_on_the_order(self) -> None:
        RazorpayTransactionPlayer.objects.create(
            transaction=self.order, player=self.new, plan=self.regular, amount=0
        )
        self.assertIn("Nina New is already on order_m.", self.blocks(self.card()))

    def test_run_rechecks(self) -> None:
        row = self.card()
        self.pay(self.new, self.plan("community"), "order_n")
        with self.assertRaisesMessage(ActionRefused, "already holds"):
            self.run_card(row)
        self.assertEqual("pending", TicketAction.objects.get(pk=row.pk).status)
        self.assertTrue(self.held(self.old).is_active)

    def test_same_player_is_invalid(self) -> None:
        with self.assertRaisesMessage(ActionInvalid, "Pick someone else"):
            self.card(self.old)


class TestWho(MembershipCase):
    def test_creator_sees_no_money_or_emails(self) -> None:
        data = shown(self.card(), self.creator)
        self.assertIsNone(data["money"])
        self.assertIsNone(data["emails"])
        self.assertEqual([], data["checks"])

    def test_staff_need_the_permissions(self) -> None:
        bare = grant(self.handler)
        data = shown(self.card(), bare)
        self.assertFalse(data["can_run"])
        self.assertEqual("Only staff can run this.", data["cannot_run_reason"])
        self.staff.user_permissions.clear()
        data = shown(self.card(), self.staff.__class__.objects.get(pk=self.staff.pk))
        self.assertEqual(
            'Ask an admin for the "Can change subscription" permission to run this.',
            data["cannot_run_reason"],
        )

    def test_only_the_payer_may_ask(self) -> None:
        params = self.params()
        prepare(
            self.ticket, "transfer_membership", params, source="ai", by=None, asker=self.creator
        )
        with self.assertRaisesMessage(ActionInvalid, "Only the payer"):
            prepare(
                self.ticket,
                "transfer_membership",
                params,
                source="ai",
                by=None,
                asker=self.outsider,
            )

    def test_agent_refuses_minors(self) -> None:
        action = ACTIONS["transfer_membership"]

        def objs() -> Any:
            return action.resolve(clean_params(action, self.params()))

        self.assertFalse(run._reaches_minor(objs()))
        for minor in (self.new, self.old):
            with self.subTest(minor.user.first_name):
                minor.date_of_birth = datetime.date(today().year - 12, 1, 1)
                minor.save()
                self.assertTrue(run._reaches_minor(objs()))
                minor.date_of_birth = datetime.date(2000, 1, 1)
                minor.save()
