"""The cards that give a paid place to another player, or move a paid player to another team."""

import datetime
import json
from typing import Any
from unittest import mock

from django.contrib.admin.models import LogEntry
from django.contrib.contenttypes.models import ContentType
from django.test import Client
from razorpay.resources.order import Order
from razorpay.resources.payment import Payment

from server.core.models import Player, Team, User
from server.registration.models import RosterMove, RosterSwap
from server.registration.state import build_context, status_payload
from server.series.models import Role, SeriesRegistration
from server.tests.base import not_none
from server.tests.test_registration_ops_swap import OpsSwapCase
from server.tests.test_ticket_actions_framework import grant, shown
from server.tests.utils import sent_emails
from server.ticket.actions.base import ACTIONS, ActionInvalid
from server.ticket.actions.roster import CHANGED, payment_line
from server.ticket.actions.runner import ActionRefused, prepare, run_action
from server.ticket.models import Ticket, TicketAction, TicketAIReply, TicketMessage
from server.tournament.models import Registration
from server.transaction.models import (
    RazorpayRefund,
    RazorpayTransaction,
    RazorpayTransactionPlayer,
)
from server.transaction.utils import kept_line, update_transaction_player_registrations
from server.utils import today


def named(player: Player, first: str, last: str) -> Player:
    User.objects.filter(pk=player.user_id).update(first_name=first, last_name=last)
    player.user.refresh_from_db()
    return player


class RosterCase(OpsSwapCase):
    def setUp(self) -> None:
        super().setUp()
        self.staff = grant(self.ops, "change_registration")
        self.ticket = Ticket.objects.create(
            title="Wrong team",
            description="Please move her",
            created_by=self.admin,
            is_private=True,
        )

    def card(self, kind: str, **params: Any) -> TicketAction:
        return prepare(self.ticket, kind, params, source="staff", by=self.staff, asker=None)

    def run_card(self, row: TicketAction, **options: bool) -> TicketAction:
        with self.captureOnCommitCallbacks(execute=True):
            return run_action(row.id, self.staff, options)

    def checks(self, row: TicketAction, level: str = "block") -> list[str]:
        return [c["text"] for c in shown(row, self.staff)["checks"] if c["level"] == level]

    def order(self, player: Player, team: Team, n: int = 1) -> RazorpayTransaction:
        """A completed order that paid for `player` on `team`."""
        order = RazorpayTransaction.objects.create(
            order_id=f"order_paid_{player.pk}_{n}",
            payment_id=f"pay_{player.pk}_{n}",
            amount=self.event.player_fee,
            currency="INR",
            status="completed",
            user=self.admin,
            event=self.event,
            team=team,
            type="player-reg",
        )
        RazorpayTransactionPlayer.objects.create(
            transaction=order, player=player, amount=self.event.player_fee
        )
        return order


class TestSwapPlace(RosterCase):
    def setUp(self) -> None:
        super().setUp()
        self.reg = self.paid("o@x.com")
        self.old = named(self.reg.player, "Olga", "Old")
        self.new = named(self.player("n@x.com", entry=False), "Nina", "New")

    def swap(self) -> TicketAction:
        return self.card("swap_place", registration=self.reg.id, player=self.new.id)

    def test_swap_runs_ops_swap(self) -> None:
        row = self.swap()
        data = shown(row, self.staff)
        self.assertEqual(
            [{"label": "Place", "before": "Olga Old", "after": "Nina New", "staff_only": False}],
            data["changes"],
        )
        self.assertEqual(["No money moves."], data["money"])
        self.assertEqual(["Olga Old (the player swapped out)"], data["emails"])
        self.assertTrue(data["can_run"], data["cannot_run_reason"])
        row = self.run_card(row)
        self.assertEqual("done", row.status)
        self.reg.refresh_from_db()
        self.assertEqual(self.new, self.reg.player)
        swap = RosterSwap.objects.get()
        self.assertEqual(
            (self.old, self.new, self.staff), (swap.out_player, swap.in_player, swap.by)
        )
        self.assertIn(["o@x.com"], [m.to for m in sent_emails()])
        self.assertEqual(
            "Done: Nina New took Olga Old's place on Home.",
            TicketMessage.objects.get(ticket=self.ticket).message,
        )

    def test_swap_blocked_when_player_elsewhere(self) -> None:
        rival = Team.objects.create(name="Rivals & Co")
        Registration.objects.create(event=self.event, team=rival, player=self.new)
        row = self.swap()
        data = shown(row, self.staff)
        (block,) = [c for c in data["checks"] if c["level"] == "block"]
        self.assertTrue(block["staff_only"])
        self.assertIn("Nina New is already registered for this event on Rivals & Co", block["text"])
        self.assertNotIn("<a", block["text"])
        # The asker sees no staff-only check
        self.assertEqual([], shown(row, self.admin)["checks"])
        with self.assertRaisesMessage(ActionRefused, "already registered"):
            self.run_card(row)
        self.assertFalse(RosterSwap.objects.exists())

    def test_swap_soft_reason_needs_swap_anyway(self) -> None:
        self.event.non_player_fee = 30000
        self.event.save()
        Registration.objects.filter(pk=self.reg.pk).update(is_playing=False)
        row = self.swap()
        text = "Can't take a non-player's place: the player fee is higher. Tick Swap anyway to override."
        self.assertEqual([text], self.checks(row))
        with self.assertRaisesMessage(ActionRefused, "Tick Swap anyway"):
            self.run_card(row)
        self.assertFalse(RosterSwap.objects.exists())
        TicketAction.objects.filter(pk=row.pk).update(options={"swap_anyway": True})
        row.refresh_from_db()
        self.assertEqual([], self.checks(row))
        reason = "Can't take a non-player's place: the player fee is higher"
        self.assertEqual([reason], self.checks(row, "warn"))
        self.assertEqual("done", self.run_card(row, swap_anyway=True).status)
        self.assertEqual(1, RosterSwap.objects.count())

    def test_swap_lost_payment_refuses(self) -> None:
        self.held(self.new, minutes_ago=30)
        captured = {"items": [{"id": "pay_earlier", "status": "captured"}]}
        row = self.swap()
        with (
            mock.patch.object(Order, "fetch", autospec=True, return_value={"status": "paid"}),
            mock.patch.object(Order, "payments", autospec=True, return_value=captured),
            self.assertRaisesMessage(ActionRefused, "Their earlier payment went through"),
        ):
            self.run_card(row)
        row.refresh_from_db()
        self.assertEqual("pending", row.status)
        self.assertFalse(RosterSwap.objects.exists())
        self.reg.refresh_from_db()
        self.assertEqual(self.old, self.reg.player)

    def test_a_swap_since_the_check_is_seen_under_the_lock(self) -> None:
        # A move or swap that saved the registration between the check and the lock
        action = ACTIONS["swap_place"]
        objs = action.resolve({"registration": self.reg.id, "player": self.new.id})
        other = self.player("x@x.com", entry=False)
        Registration.objects.filter(pk=self.reg.pk).update(player=other)
        with self.assertRaisesMessage(ActionRefused, CHANGED):
            action.run(objs, {}, self.staff, self.ticket)
        self.reg.refresh_from_db()
        self.assertEqual(other, self.reg.player)
        self.assertFalse(RosterSwap.objects.exists())

    def test_asker_must_admin_the_team(self) -> None:
        outsider = User.objects.create_user("out@x.com", "out@x.com", "pw")
        params = {"registration": self.reg.id, "player": self.new.id}
        with self.assertRaisesMessage(ActionInvalid, "Only an admin of Home can ask for this."):
            prepare(self.ticket, "swap_place", params, source="ai", by=None, asker=outsider)
        # Rostering has closed, so the admin can't swap themselves
        prepare(self.ticket, "swap_place", params, source="ai", by=None, asker=self.admin)

    def open_rostering(self) -> None:
        self.event.player_registration_end_date = today() + datetime.timedelta(days=2)
        self.event.save()

    @property
    def how(self) -> str:
        return (
            f"On Home's registration page for {self.event.title}, add the incoming player with "
            '"+ Add people" if they aren\'t listed yet, then press "Swap a player" and swap out '
            "the player leaving for them."
        )

    def test_agent_sends_an_admin_to_swap_while_rostering_is_open(self) -> None:
        self.open_rostering()
        params = {"registration": self.reg.id, "player": self.new.id}
        with self.assertRaises(ActionInvalid) as refused:
            prepare(self.ticket, "swap_place", params, source="ai", by=None, asker=self.admin)
        text = str(refused.exception)
        self.assertIn(self.how, text)
        self.assertIn("#rosters-and-deadlines", text)
        self.assertFalse(TicketAction.objects.exists())

    def test_staff_swap_card_warns_while_the_admin_could_swap(self) -> None:
        self.open_rostering()
        row = self.swap()
        warn = {
            "level": "warn",
            "text": f"They can do this themselves: {self.how}",
            "staff_only": True,
        }
        self.assertEqual([warn], shown(row, self.staff)["checks"])
        self.assertEqual([], shown(row, self.admin)["checks"])
        self.assertTrue(shown(row, self.staff)["can_run"])

    def test_no_self_swap_in_a_free_tournament(self) -> None:
        # Hub rosters a player straight away when the place costs nothing, so the
        # swap dialog, which offers only unpaid rows, can't take them
        self.open_rostering()
        self.event.player_fee = 0
        self.event.non_player_fee = 0
        self.event.save()
        self.assertEqual([], self.checks(self.swap(), "warn"))
        params = {"registration": self.reg.id, "player": self.new.id}
        prepare(self.ticket, "swap_place", params, source="ai", by=None, asker=self.admin)

    def test_no_swap_warning_when_hubs_swap_would_refuse(self) -> None:
        self.open_rostering()
        self.event.non_player_fee = 30000
        self.event.save()
        Registration.objects.filter(pk=self.reg.pk).update(is_playing=False)
        self.assertEqual([], self.checks(self.swap(), "warn"))


class MoveCase(RosterCase):
    """Hub ticket #457: a paid player on Sloppier belongs on Sloppy Discs."""

    def setUp(self) -> None:
        super().setUp()
        Team.objects.filter(pk=self.team.pk).update(name="Sloppier")
        self.team.refresh_from_db()
        self.target = Team.objects.create(name="Sloppy Discs")
        self.target.admins.add(self.admin)
        self.tournament.teams.add(self.target)
        self.series.teams.add(self.target)
        self.reg = self.paid("her@x.com")
        self.her = named(self.reg.player, "Hema", "Rao")
        self.paid_order = self.order(self.her, self.team)

    def move(self, team: Team | None = None) -> TicketAction:
        target = team or self.target
        return self.card("move_player", registration=self.reg.id, team=target.id)

    def on_target_series(self) -> None:
        SeriesRegistration.objects.create(
            series=self.series, team=self.target, player=self.her, role=Role.CAPTAIN
        )


class TestMovePlayer(MoveCase):
    def test_move_457(self) -> None:
        self.event.series = None
        self.event.save()
        SeriesRegistration.objects.filter(player=self.her).delete()
        self.ticket.created_by = User.objects.create_user("cap@x.com", "cap@x.com", "pw")
        self.ticket.save()
        row = self.move()
        data = shown(row, self.staff)
        self.assertEqual(
            [{"label": "Team", "before": "Sloppier", "after": "Sloppy Discs", "staff_only": False}],
            data["changes"],
        )
        self.assertEqual(
            [f"No money moves. The payment stays with {self.paid_order.order_id}."],
            data["money"],
        )
        self.assertEqual(["Hema Rao (the player)"], data["emails"])
        self.assertTrue(data["can_run"], data["cannot_run_reason"])
        row = self.run_card(row)
        self.assertEqual("done", row.status)
        # Previewed now, the title would read "from Sloppy Discs to Sloppy Discs"
        self.assertEqual("Move a paid player to another team", shown(row, self.staff)["title"])
        self.reg.refresh_from_db()
        self.assertEqual(self.target, self.reg.team)
        self.paid_order.refresh_from_db()
        self.assertEqual(
            ("completed", self.team.id), (self.paid_order.status, self.paid_order.team_id)
        )
        self.assertFalse(RazorpayRefund.objects.exists())
        move = RosterMove.objects.get()
        self.assertEqual(
            (self.event, self.her, self.team, self.target, self.staff),
            (move.event, move.player, move.from_team, move.to_team, move.by),
        )
        self.assertEqual([self.target], list(self.her.teams.all()))
        (told,) = [m for m in sent_emails() if m.subject.startswith("You're now on")]
        self.assertEqual(["her@x.com"], told.to)
        self.assertIn("from Sloppier to Sloppy Discs for KA State Open", told.body)
        self.assertTrue(
            LogEntry.objects.filter(
                content_type=ContentType.objects.get_for_model(Registration),
                object_id=str(self.reg.pk),
            ).exists()
        )
        self.assertEqual(
            "Done: Hema Rao was moved from Sloppier to Sloppy Discs.",
            TicketMessage.objects.get(ticket=self.ticket).message,
        )

    def test_a_failed_email_keeps_the_move(self) -> None:
        self.on_target_series()
        self.ticket.created_by = self.ops
        self.ticket.save()
        with mock.patch("server.ticket.actions.roster.tell", side_effect=RuntimeError("smtp")):
            row = self.run_card(self.move())
        self.assertEqual("done", row.status)

    def test_public_ticket_names_no_one(self) -> None:
        self.on_target_series()
        self.ticket.is_private = False
        self.ticket.save()
        self.run_card(self.move())
        self.assertEqual(
            "Done: a player was moved from Sloppier to Sloppy Discs.",
            TicketMessage.objects.get(ticket=self.ticket).message,
        )

    def test_series_move_takes_the_target_role(self) -> None:
        self.on_target_series()
        self.ticket.created_by = self.her.user  # she asked herself, so no email to her
        self.ticket.save()
        self.run_card(self.move())
        self.reg.refresh_from_db()
        target_row = SeriesRegistration.objects.get(team=self.target, player=self.her)
        self.assertEqual(
            (Role.CAPTAIN, True, target_row),
            (self.reg.role, self.reg.is_playing, self.reg.series_registration),
        )
        # Still on Sloppier's series roster, so that link stays
        self.assertEqual({self.team, self.target}, set(self.her.teams.all()))
        self.assertFalse([m for m in sent_emails() if m.subject.startswith("You're now on")])

    def test_move_blocks_unpaid(self) -> None:
        self.on_target_series()
        self.paid_order.delete()
        row = self.move()
        self.assertEqual(["No payment found for this place."], self.checks(row))
        with self.assertRaisesMessage(ActionRefused, "No payment found"):
            self.run_card(row)
        self.reg.refresh_from_db()
        self.assertEqual(self.team, self.reg.team)

    def test_move_blocks_target_not_registered(self) -> None:
        self.on_target_series()
        self.tournament.teams.remove(self.target)
        row = self.move()
        self.assertEqual(["Sloppy Discs isn't registered for KA State Open."], self.checks(row))
        with self.assertRaises(ActionRefused):
            self.run_card(row)
        self.assertFalse(RosterMove.objects.exists())

    def test_move_blocks_same_team(self) -> None:
        row = self.move(self.team)
        self.assertIn("Hema Rao is already on Sloppier.", self.checks(row))

    def test_move_series_needs_series_roster(self) -> None:
        row = self.move()
        self.assertEqual(["Hema Rao isn't on Sloppy Discs's series roster."], self.checks(row))
        with self.assertRaises(ActionRefused):
            self.run_card(row)
        self.assertFalse(RosterMove.objects.exists())

    def test_asker_must_admin_both_teams(self) -> None:
        self.on_target_series()
        self.target.admins.remove(self.admin)
        params = {"registration": self.reg.id, "team": self.target.id}
        with self.assertRaisesMessage(
            ActionInvalid, "Only an admin of both teams can ask for this."
        ):
            prepare(self.ticket, "move_player", params, source="ai", by=None, asker=self.admin)

    def test_reapplying_order_after_move_does_not_refund(self) -> None:
        self.on_target_series()
        self.run_card(self.move())
        with mock.patch.object(Payment, "refund", autospec=True) as refund:
            update_transaction_player_registrations(self.paid_order)
        refund.assert_not_called()
        line = RazorpayTransactionPlayer.objects.get(transaction=self.paid_order)
        self.assertFalse(line.needs_review)
        self.assertEqual(
            [self.target.id],
            list(Registration.objects.filter(player=self.her).values_list("team", flat=True)),
        )

    def test_paid_on_after_move(self) -> None:
        self.on_target_series()
        self.run_card(self.move())
        payload = status_payload(build_context(self.event, self.target, self.admin), "/")
        (row,) = [r for r in payload["roster"]["entries"] if r["player"]["id"] == self.her.id]
        self.assertEqual(today().isoformat(), row["paid_on"])

    def test_stale_registration_deleted(self) -> None:
        self.on_target_series()
        move = self.move()
        swap = self.card(
            "swap_place", registration=self.reg.id, player=self.player("n@x.com", entry=False).id
        )
        Registration.objects.filter(pk=self.reg.pk).delete()
        for row in (move, swap):
            self.assertEqual(["That registration doesn't exist."], self.checks(row))
            with self.assertRaisesMessage(ActionRefused, "That registration doesn't exist."):
                self.run_card(row)
            row.refresh_from_db()
            self.assertEqual("pending", row.status)

    def test_stale_already_moved(self) -> None:
        self.on_target_series()
        row = self.move()
        Registration.objects.filter(pk=self.reg.pk).update(team=self.target)
        self.assertIn("Hema Rao is already on Sloppy Discs.", self.checks(row))
        with self.assertRaises(ActionRefused):
            self.run_card(row)
        self.assertFalse(RosterMove.objects.exists())

    def test_a_move_since_the_check_is_seen_under_the_lock(self) -> None:
        self.on_target_series()
        third = Team.objects.create(name="Sloppiest")
        self.tournament.teams.add(third)
        action = ACTIONS["move_player"]
        objs = action.resolve({"registration": self.reg.id, "team": self.target.id})
        Registration.objects.filter(pk=self.reg.pk).update(team=third)
        with self.assertRaisesMessage(ActionRefused, CHANGED):
            action.run(objs, {}, self.staff, self.ticket)
        self.reg.refresh_from_db()
        self.assertEqual(third, self.reg.team)
        self.assertFalse(RosterMove.objects.exists())

    def test_move_blocks_ultimate_central_rosters(self) -> None:
        self.on_target_series()
        self.tournament.use_uc_registrations = True
        self.tournament.save()
        row = self.move()
        self.assertEqual(
            ["This tournament's rosters come from Ultimate Central."], self.checks(row)
        )
        with self.assertRaises(ActionRefused):
            self.run_card(row)
        self.assertFalse(RosterMove.objects.exists())

    def test_move_over_the_targets_limits_needs_the_option(self) -> None:
        self.on_target_series()
        for email in ("f1@x.com", "f2@x.com"):
            p = self.player(email, entry=False, on_series=False)
            Registration.objects.create(event=self.event, team=self.target, player=p)
        row = self.move()
        text = (
            "You can only roster 2 female players. Tick Move even though it breaks the "
            "team's player limits to override."
        )
        self.assertEqual([text], self.checks(row))
        with self.assertRaisesMessage(ActionRefused, "You can only roster 2 female players"):
            self.run_card(row)
        self.assertFalse(RosterMove.objects.exists())
        TicketAction.objects.filter(pk=row.pk).update(options={"over_limit_ok": True})
        row.refresh_from_db()
        self.assertEqual([], self.checks(row))
        self.assertEqual(["You can only roster 2 female players"], self.checks(row, "warn"))
        self.assertEqual("done", self.run_card(row, over_limit_ok=True).status)
        self.assertEqual(1, RosterMove.objects.count())

    def put_options(self, row: TicketAction, user: User, options: dict[str, Any]) -> Any:
        client = Client()
        client.force_login(user)
        return client.put(
            f"/api/ticket/{self.ticket.id}/actions/{row.id}/options",
            data=json.dumps({"options": options}),
            content_type="application/json",
        )

    def test_staff_tick_an_override_on_the_card(self) -> None:
        self.on_target_series()
        for email in ("f1@x.com", "f2@x.com"):
            p = self.player(email, entry=False, on_series=False)
            Registration.objects.create(event=self.event, team=self.target, player=p)
        row = self.move()
        self.assertFalse(shown(row, self.staff)["can_run"])
        self.assertEqual(
            403, self.put_options(row, self.admin, {"over_limit_ok": True}).status_code
        )
        response = self.put_options(row, self.staff, {"over_limit_ok": True})
        self.assertEqual(200, response.status_code, response.content)
        data = response.json()
        self.assertEqual([], [c for c in data["checks"] if c["level"] == "block"])
        self.assertEqual([True], [o["value"] for o in data["options"]])
        self.assertTrue(data["can_run"], data["cannot_run_reason"])
        self.assertEqual("done", self.run_card(row).status)
        self.assertEqual(
            "Only a card that hasn't run can be changed.",
            self.put_options(row, self.staff, {"over_limit_ok": False}).json()["message"],
        )

    def test_an_unknown_option_is_refused(self) -> None:
        response = self.put_options(self.move(), self.staff, {"refund": True})
        self.assertEqual(
            (400, "That option doesn't exist."), (response.status_code, response.json()["message"])
        )

    def test_a_card_shows_its_details_to_handlers_only(self) -> None:
        row = self.move()
        data = shown(row, self.staff)
        self.assertEqual({"registration": self.reg.id, "team": self.target.id}, data["params"])
        self.assertEqual(
            {"registration": "Hema Rao on Sloppier, KA State Open", "team": "Sloppy Discs"},
            data["labels"],
        )
        creator = shown(row, self.admin)
        self.assertEqual((None, None), (creator["params"], creator["labels"]))

    def test_replaying_a_real_second_payment_after_a_move_refunds_it(self) -> None:
        self.on_target_series()
        second = self.order(self.her, self.team, n=2)
        self.run_card(self.move())
        with mock.patch.object(
            Payment, "refund", autospec=True, return_value={"id": "rfnd_1", "status": "processed"}
        ) as refund:
            update_transaction_player_registrations(second)
        refund.assert_called_once()
        self.assertEqual(
            f"Already paid for in order {self.paid_order.order_id}.",
            RazorpayRefund.objects.get(line__transaction=second).reason,
        )
        with mock.patch.object(Payment, "refund", autospec=True) as refund:
            update_transaction_player_registrations(self.paid_order)
        refund.assert_not_called()
        self.assertEqual(
            [self.target.id],
            list(Registration.objects.filter(player=self.her).values_list("team", flat=True)),
        )


class TestPaymentLine(MoveCase):
    def test_a_failed_refund_leaves_the_line_standing(self) -> None:
        line = RazorpayTransactionPlayer.objects.get(transaction=self.paid_order)
        RazorpayRefund.objects.create(
            transaction=self.paid_order, line=line, amount=line.amount or 0, status="failed"
        )
        self.assertEqual(line, payment_line(self.reg))

    def test_the_earliest_payer_keeps_the_place(self) -> None:
        later = self.order(self.her, self.team, n=2)
        RazorpayTransaction.objects.filter(pk=self.paid_order.pk).update(
            payment_date=later.payment_date + datetime.timedelta(minutes=1)
        )
        self.assertEqual(later, not_none(payment_line(self.reg)).transaction)
        RazorpayTransaction.objects.filter(pk=self.paid_order.pk).update(
            payment_date=later.payment_date - datetime.timedelta(minutes=1)
        )
        self.assertEqual(self.paid_order, not_none(payment_line(self.reg)).transaction)


class TestKeptPayment(MoveCase):
    def setUp(self) -> None:
        super().setUp()
        self.on_target_series()
        self.paid_line = RazorpayTransactionPlayer.objects.get(transaction=self.paid_order)

    def replay(self, order: RazorpayTransaction) -> mock.MagicMock:
        with mock.patch.object(
            Payment, "refund", autospec=True, return_value={"id": "rfnd_x", "status": "processed"}
        ) as refund:
            update_transaction_player_registrations(order)
        return refund

    def test_a_late_payment_from_an_older_order_is_refunded(self) -> None:
        # An older checkout's hold expired unpaid; a newer order paid and rostered her
        older = self.order(self.her, self.team, n=2)
        RazorpayTransaction.objects.filter(pk=older.pk).update(
            status="created",
            payment_date=self.paid_order.payment_date - datetime.timedelta(hours=1),
        )
        row = self.run_card(self.move())
        self.assertEqual(self.paid_line, RosterMove.objects.get().line)
        # Its payment lands late, after the move
        RazorpayTransaction.objects.filter(pk=older.pk).update(status="completed")
        older.refresh_from_db()
        self.replay(older).assert_called_once()
        self.assertEqual(
            f"Already paid for in order {self.paid_order.order_id}.",
            RazorpayRefund.objects.get(line__transaction=older).reason,
        )
        self.replay(self.paid_order).assert_not_called()
        self.reg.refresh_from_db()
        self.assertEqual(self.paid_line, payment_line(self.reg))
        TicketAction.objects.filter(pk=row.pk).update(status="pending")
        row.refresh_from_db()
        self.assertIn(
            f"The payment stays with {self.paid_order.order_id}.",
            shown(row, self.staff)["money"][0],
        )

    def test_a_move_without_a_stored_line_keeps_the_earliest(self) -> None:
        second = self.order(self.her, self.team, n=2)
        self.run_card(self.move())
        RosterMove.objects.update(line=None)
        self.replay(second).assert_called_once()
        self.assertEqual(
            f"Already paid for in order {self.paid_order.order_id}.",
            RazorpayRefund.objects.get(line__transaction=second).reason,
        )
        self.replay(self.paid_order).assert_not_called()
        self.reg.refresh_from_db()
        self.assertEqual(self.paid_line, payment_line(self.reg))

    def unpaid_order(self, team: Team, n: int) -> RazorpayTransaction:
        """An order for her on `team` whose hold expired before Razorpay captured it."""
        order = self.order(self.her, team, n=n)
        RazorpayTransaction.objects.filter(pk=order.pk).update(status="created")
        return order

    def captured(self, order: RazorpayTransaction) -> RazorpayTransaction:
        RazorpayTransaction.objects.filter(pk=order.pk).update(status="completed")
        order.refresh_from_db()
        return order

    def test_a_late_payment_on_a_team_in_the_middle_of_two_moves_is_refunded(self) -> None:
        third = Team.objects.create(name="Sloppiest")
        third.admins.add(self.admin)
        self.tournament.teams.add(third)
        self.series.teams.add(third)
        SeriesRegistration.objects.create(series=self.series, team=third, player=self.her)
        middle = self.unpaid_order(self.target, n=2)
        self.run_card(self.move())
        self.run_card(self.card("move_player", registration=self.reg.id, team=third.id))
        # The second move carries the first payment, made on the team two moves back
        self.assertEqual(self.paid_line, RosterMove.objects.filter(to_team=third).get().line)
        self.replay(self.captured(middle)).assert_called_once()
        self.assertEqual(
            f"Already paid for in order {self.paid_order.order_id}.",
            RazorpayRefund.objects.get(line__transaction=middle).reason,
        )

    def test_a_refunded_stored_line_falls_back_to_one_still_standing(self) -> None:
        second = self.order(self.her, self.team, n=2)
        self.run_card(self.move())
        RazorpayRefund.objects.create(
            transaction=self.paid_order, line=self.paid_line, amount=1, status="processed"
        )
        second_line = RazorpayTransactionPlayer.objects.get(transaction=second)
        self.assertEqual(second_line, kept_line(RosterMove.objects.get()))
        self.replay(second).assert_not_called()

    def test_a_late_payment_after_a_dashboard_refund_keeps_her_place(self) -> None:
        late = self.unpaid_order(self.target, n=2)
        self.run_card(self.move())
        # Refunded in full in the Razorpay dashboard: the nightly sync records it
        # against no line, flags the lines and marks the order refunded
        RazorpayRefund.objects.create(
            transaction=self.paid_order,
            amount=self.paid_order.amount,
            status="processed",
            source=RazorpayRefund.Source.RAZORPAY_DASHBOARD,
        )
        RazorpayTransactionPlayer.objects.filter(transaction=self.paid_order).update(
            needs_review=True
        )
        RazorpayTransaction.objects.filter(pk=self.paid_order.pk).update(status="refunded")
        self.replay(self.captured(late)).assert_not_called()
        self.assertFalse(RazorpayRefund.objects.filter(line__transaction=late).exists())
        self.assertEqual(
            [self.target.id],
            list(Registration.objects.filter(player=self.her).values_list("team", flat=True)),
        )

    def test_a_late_payment_on_the_team_she_moved_to_is_refunded(self) -> None:
        late = self.unpaid_order(self.target, n=2)
        self.run_card(self.move())
        self.replay(self.captured(late)).assert_called_once()
        self.assertEqual(
            f"Already paid for in order {self.paid_order.order_id}.",
            RazorpayRefund.objects.get(line__transaction=late).reason,
        )


class TestChangeRole(RosterCase):
    def setUp(self) -> None:
        super().setUp()
        self.reg = self.paid("c@x.com")
        named(self.reg.player, "Chitra", "Cap")

    def change(self, role: str = Role.CAPTAIN) -> TicketAction:
        return self.card("change_role", registration=self.reg.id, role=role)

    def off_series(self) -> None:
        self.event.series = None
        self.event.save()

    def test_change_role_runs(self) -> None:
        row = self.change()
        data = shown(row, self.staff)
        self.assertEqual("Make Chitra Cap Captain on Home", data["title"])
        self.assertEqual(
            [{"label": "Role", "before": "Player", "after": "Captain", "staff_only": False}],
            data["changes"],
        )
        self.assertEqual(["No money moves."], data["money"])
        self.assertEqual([], data["emails"])
        self.assertTrue(data["can_run"], data["cannot_run_reason"])
        creator = shown(row, self.admin)
        self.assertEqual((data["changes"], None), (creator["changes"], creator["money"]))
        row = self.run_card(row)
        self.assertEqual("done", row.status)
        self.reg.refresh_from_db()
        self.assertEqual((Role.CAPTAIN, True), (self.reg.role, self.reg.is_playing))
        self.assertTrue(
            LogEntry.objects.filter(
                content_type=ContentType.objects.get_for_model(Registration),
                object_id=str(self.reg.pk),
            ).exists()
        )
        self.assertEqual(
            "Done: Chitra Cap is now Captain on Home.",
            TicketMessage.objects.get(ticket=self.ticket).message,
        )
        # Only the asker hears, of the message on their ticket
        self.assertEqual([["admin@x.com"]], [m.to for m in sent_emails()])

    def test_a_staff_role_keeps_a_paid_player_playing(self) -> None:
        # Only the role changes: a paid player made coach keeps the place they paid for
        self.off_series()
        row = self.change(Role.COACH)
        self.assertEqual(
            [{"label": "Role", "before": "Player", "after": "Coach", "staff_only": False}],
            shown(row, self.staff)["changes"],
        )
        self.run_card(row)
        self.reg.refresh_from_db()
        self.assertEqual((Role.COACH, True), (self.reg.role, self.reg.is_playing))

    def test_blocked_by_the_rule_team_admins_meet(self) -> None:
        # Their series role makes them play, and a playing place here has a fee to pay
        Registration.objects.filter(pk=self.reg.pk).update(is_playing=False)
        row = self.change()
        text = "This tournament has a player fee — add players from the team's registration page."
        self.assertEqual([text], self.checks(row))
        # The asker sees the change, but checks are for handlers
        creator = shown(row, self.admin)
        self.assertEqual(([], None), (creator["checks"], creator["emails"]))
        with self.assertRaisesMessage(ActionRefused, "player fee"):
            self.run_card(row)
        self.reg.refresh_from_db()
        self.assertEqual((Role.DEFAULT, False), (self.reg.role, self.reg.is_playing))

    def test_already_in_that_role(self) -> None:
        Registration.objects.filter(pk=self.reg.pk).update(role=Role.CAPTAIN)
        self.assertEqual(["Chitra Cap is already Captain."], self.checks(self.change()))

    def test_role_set_since_the_card_was_made(self) -> None:
        row = self.change()
        Registration.objects.filter(pk=self.reg.pk).update(role=Role.CAPTAIN)
        with self.assertRaisesMessage(ActionRefused, "Chitra Cap is already Captain."):
            self.run_card(row)

    def test_registration_gone(self) -> None:
        row = self.change()
        Registration.objects.filter(pk=self.reg.pk).delete()
        with self.assertRaisesMessage(ActionRefused, "That registration doesn't exist."):
            self.run_card(row)

    def test_needs_change_registration(self) -> None:
        self.staff.user_permissions.clear()
        self.staff = grant(self.staff)
        row = self.change()
        self.assertEqual(
            'Ask an admin for the "Can change registration" permission to run this.',
            shown(row, self.staff)["cannot_run_reason"],
        )
        with self.assertRaisesMessage(ActionRefused, "Can change registration"):
            self.run_card(row)
        self.reg.refresh_from_db()
        self.assertEqual(Role.DEFAULT, self.reg.role)

    def test_asker_must_admin_the_team(self) -> None:
        outsider = User.objects.create_user("out@x.com", "out@x.com", "pw")
        params = {"registration": self.reg.id, "role": Role.CAPTAIN}
        with self.assertRaisesMessage(ActionInvalid, "Only an admin of Home can ask for this."):
            prepare(self.ticket, "change_role", params, source="ai", by=None, asker=outsider)

    def test_agent_sends_an_admin_to_the_roster_page(self) -> None:
        # An admin can always change a role themselves, so the agent replies with the steps
        params = {"registration": self.reg.id, "role": Role.CAPTAIN}
        with self.assertRaises(ActionInvalid) as refused:
            prepare(self.ticket, "change_role", params, source="ai", by=None, asker=self.admin)
        text = str(refused.exception)
        self.assertIn(f"The asker can do this themselves: {self.how}", text)
        self.assertIn("reply with these steps", text)
        self.assertIn("#spirit-captain", text)
        self.assertFalse(TicketAction.objects.exists())

    def ai_change(self) -> TicketAction:
        params = {"registration": self.reg.id, "role": Role.CAPTAIN}
        return prepare(self.ticket, "change_role", params, source="ai", by=None, asker=self.admin)

    def test_agent_prepares_it_once_the_asker_says_the_steps_failed(self) -> None:
        with self.assertRaisesMessage(ActionInvalid, "themselves"):  # no reply yet
            self.ai_change()
        self.steps_reply()
        with self.assertRaisesMessage(ActionInvalid, "themselves"):  # not written back yet
            self.ai_change()
        # Someone else writing after the reply isn't the asker saying it failed
        TicketMessage.objects.create(ticket=self.ticket, sender=self.staff, message="Try it")
        with self.assertRaisesMessage(ActionInvalid, "themselves"):
            self.ai_change()
        TicketMessage.objects.create(ticket=self.ticket, sender=self.admin, message="It fails")
        self.assertEqual("change_role", self.ai_change().kind)
        # Staff still see that the page should take it
        self.assertIn("They can do this themselves", str(shown(self.change(), self.staff)))

    def steps_reply(self, section: str = "spirit-captain", mode: str = "live") -> None:
        sources = [{"id": section, "label": "Guide", "kind": "general", "url": "/", "public": True}]
        TicketAIReply.objects.create(
            ticket=self.ticket, private_text="Steps", mode=mode, sources=sources
        )

    def test_a_reply_without_the_steps_does_not_count(self) -> None:
        # A general answer, then any message, says nothing about these steps failing
        self.steps_reply("membership-fees")
        TicketMessage.objects.create(ticket=self.ticket, sender=self.admin, message="Thanks")
        with self.assertRaisesMessage(ActionInvalid, "themselves"):
            self.ai_change()

    def test_the_steps_name_the_role_as_the_page_does(self) -> None:
        # The role dropdown labels a plain player "None"
        Registration.objects.filter(pk=self.reg.pk).update(role=Role.CAPTAIN)
        self.off_series()
        params = {"registration": self.reg.id, "role": Role.DEFAULT}
        with self.assertRaisesMessage(ActionInvalid, 'choose None under "Role"'):
            prepare(self.ticket, "change_role", params, source="ai", by=None, asker=self.admin)

    def test_a_thank_you_after_solved_steps_does_not_count(self) -> None:
        self.steps_reply()
        TicketAIReply.objects.filter(ticket=self.ticket).update(choice=TicketAIReply.Choice.SOLVED)
        TicketMessage.objects.create(ticket=self.ticket, sender=self.admin, message="Thanks")
        with self.assertRaisesMessage(ActionInvalid, "themselves"):
            self.ai_change()

    def test_a_shadow_reply_was_never_seen_by_the_asker(self) -> None:
        self.steps_reply(mode="shadow")
        TicketMessage.objects.create(ticket=self.ticket, sender=self.admin, message="Help")
        with self.assertRaisesMessage(ActionInvalid, "themselves"):
            self.ai_change()

    def test_no_card_once_the_steps_worked(self) -> None:
        self.steps_reply()
        Registration.objects.filter(pk=self.reg.pk).update(role=Role.CAPTAIN)
        TicketMessage.objects.create(ticket=self.ticket, sender=self.admin, message="It worked")
        with self.assertRaisesMessage(ActionInvalid, "Chitra Cap is already Captain."):
            self.ai_change()
        self.assertFalse(TicketAction.objects.exists())

    @property
    def how(self) -> str:
        return (
            f'Open {self.event.title} and choose Home. On the "Roster" tab, press the pencil '
            'beside the player, choose Captain under "Role" and press "Edit registration".'
        )

    def test_staff_card_tells_staff_the_admin_can_do_it(self) -> None:
        row = self.change()
        self.assertEqual(
            [
                {
                    "level": "warn",
                    "text": f"They can do this themselves: {self.how}",
                    "staff_only": True,
                }
            ],
            shown(row, self.staff)["checks"],
        )
        self.assertTrue(shown(row, self.staff)["can_run"])
        self.assertEqual([], shown(row, self.admin)["checks"])
        self.assertEqual("done", self.run_card(row).status)

    def test_no_self_serve_warning_when_the_admin_could_not(self) -> None:
        Registration.objects.filter(pk=self.reg.pk).update(is_playing=False)
        self.assertEqual([], self.checks(self.change(), "warn"))
        self.ticket.created_by = User.objects.create_user("p@x.com", "p@x.com", "pw")
        self.ticket.save()
        Registration.objects.filter(pk=self.reg.pk).update(is_playing=True)
        self.assertEqual([], self.checks(self.change(), "warn"))
