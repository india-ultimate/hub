"""The cards that withdraw a team from a tournament or change a team's admins."""

import datetime
from typing import Any
from unittest import mock

from server.core.models import Player, Team, User
from server.receipts.money import rupees
from server.registration.models import RosterEntry, RosterMove
from server.tests.test_ticket_actions_framework import grant, shown
from server.tests.test_ticket_actions_money import ACCEPTED, PART_FAILED, gateway
from server.tests.test_ticket_actions_roster import RosterCase, named
from server.tests.utils import sent_emails
from server.ticket.actions.base import ActionInvalid
from server.ticket.actions.runner import ActionRefused, prepare
from server.ticket.actions.teams import WithdrawTeam
from server.ticket.models import Ticket, TicketAction, TicketMessage
from server.tournament.models import Event, Registration, Tournament
from server.transaction.models import (
    RazorpayRefund,
    RazorpayTransaction,
    RazorpayTransactionPlayer,
)
from server.utils import today

TEAM_FEE = 500000


def person(email: str, first: str, last: str) -> User:
    return User.objects.create_user(email, email, "pw", first_name=first, last_name=last)


def refunds_ok(*args: Any, **kwargs: Any) -> dict[str, str]:
    return {"id": f"rfnd_{RazorpayRefund.objects.count()}", "status": "processed"}


def told(about: str) -> list[list[str]]:
    """Who got an email whose subject mentions `about`: not the done message."""
    return [m.to for m in sent_emails() if about in m.subject]


class TeamsCase(RosterCase):
    def setUp(self) -> None:
        super().setUp()
        self.staff = grant(
            self.staff,
            "change_tournament",
            "delete_registration",
            "refund_razorpaytransaction",
            "change_team",
        )
        self.ann = named(
            Player.objects.create(user=self.admin, date_of_birth="2000-01-01"), "Ann", "Admin"
        )
        self.admin = self.ann.user


class TestWithdrawTeam(TeamsCase):
    def setUp(self) -> None:
        super().setUp()
        self.reg = self.paid("o@x.com")
        self.her = named(self.reg.player, "Olga", "Old")
        self.player_order = self.order(self.her, self.team)
        self.unpaid = self.player("u@x.com")  # a roster entry nobody paid for yet
        self.team_order = RazorpayTransaction.objects.create(
            order_id="order_team",
            payment_id="pay_team",
            amount=TEAM_FEE,
            currency="INR",
            status="completed",
            user=self.admin,
            event=self.event,
            team=self.team,
            type="team-reg",
        )
        self.co = person("co@x.com", "Cara", "Co")
        self.team.admins.add(self.co)

    def withdraw(self) -> TicketAction:
        return self.card("withdraw_team", event=self.event.id, team=self.team.id)

    def registered(self) -> bool:
        return Tournament.objects.filter(pk=self.tournament.pk, teams=self.team).exists()

    def emptied(self) -> bool:
        return not (
            Registration.objects.filter(event=self.event, team=self.team).exists()
            or RosterEntry.objects.filter(event=self.event, team=self.team).exists()
        )

    def test_withdraw_removes_and_refunds_team_fee(self) -> None:
        row = self.withdraw()
        data = shown(row, self.staff)
        self.assertEqual(f"Withdraw Home from {self.event.title}", data["title"])
        self.assertEqual(
            [
                ("Teams", "registered", "withdrawn"),
                ("Players", "1 registration", "removed"),
                ("Unpaid roster lines", "1", "removed"),
            ],
            [(c["label"], c["before"], c["after"]) for c in data["changes"]],
        )
        self.assertEqual([f"Refund {rupees(TEAM_FEE)} team fee from order_team"], data["money"])
        self.assertEqual(["Cara Co (team admin)"], data["emails"])
        self.assertEqual([], data["checks"])
        self.assertEqual(
            {"refund_team_fee": True, "refund_player_fees": False},
            {o["key"]: o["value"] for o in data["options"]},
        )
        self.assertTrue(data["irreversible"])
        self.assertTrue(data["can_run"], data["cannot_run_reason"])
        with gateway(return_value=ACCEPTED) as refund:
            row = self.run_card(row)
        refund.assert_called_once()
        self.assertEqual("done", row.status)
        self.assertEqual("", row.last_error)
        self.assertFalse(self.registered())
        self.assertTrue(self.emptied())
        made = RazorpayRefund.objects.get()
        self.assertEqual(
            (self.team_order, None, TEAM_FEE, f"Ticket #{self.ticket.id}"),
            (made.transaction, made.line, made.amount, made.reason),
        )
        self.assertEqual(
            [
                f"Home was withdrawn from {self.event.title}.",
                "1 registration and 1 unpaid roster line were removed.",
                f"Refunded {rupees(TEAM_FEE)} from order_team.",
            ],
            row.result,
        )
        # The other admin hears of it; the asker has the ticket
        self.assertEqual([["co@x.com"]], told("withdrawn"))

    def test_withdraw_player_fees_option(self) -> None:
        row = self.withdraw()
        fee = rupees(self.event.player_fee)
        with gateway(side_effect=refunds_ok) as refund:
            row = self.run_card(row, refund_player_fees=True)
        self.assertEqual(2, refund.call_count)
        self.assertEqual("done", row.status)
        self.assertEqual(
            {self.team_order.pk: None, self.player_order.pk: self.her},
            {
                r.transaction_id: (r.line.player if r.line else None)
                for r in RazorpayRefund.objects.all()
            },
        )
        self.assertIn(f"Refunded {fee} for Olga Old from {self.player_order.order_id}.", row.result)

    def test_player_fees_preview_lists_each_order(self) -> None:
        row = self.withdraw()
        TicketAction.objects.filter(pk=row.pk).update(
            options={"refund_team_fee": False, "refund_player_fees": True}
        )
        row.refresh_from_db()
        fee, order = rupees(self.event.player_fee), self.player_order.order_id
        self.assertEqual(
            [f"Refund {fee} player fees from {order}"], shown(row, self.staff)["money"]
        )

    def test_player_fees_disabled_when_a_payer_plays_elsewhere(self) -> None:
        rival = Team.objects.create(name="Rivals")
        self.tournament.teams.add(rival)
        moved = named(self.player("m@x.com", entry=False), "Mo", "Moved")
        # Paid for in the same order as Olga
        moved_line = RazorpayTransactionPlayer.objects.create(
            transaction=self.player_order, player=moved, amount=self.event.player_fee
        )
        RazorpayTransaction.objects.filter(pk=self.player_order.pk).update(
            amount=2 * self.event.player_fee
        )
        Registration.objects.create(event=self.event, team=rival, player=moved)
        RosterMove.objects.create(
            event=self.event, player=moved, from_team=self.team, to_team=rival
        )
        row = self.withdraw()
        option = {o["key"]: o for o in shown(row, self.staff)["options"]}["refund_player_fees"]
        self.assertEqual(
            "Some players paid for here now play on another team. Refund the others one by one.",
            option["disabled_reason"],
        )
        with self.assertRaisesMessage(ActionRefused, "now play on another team"):
            self.run_card(row, refund_player_fees=True)
        self.assertTrue(self.registered())
        # Once their payment is given back, refunding the rest can't touch them
        RazorpayRefund.objects.create(
            transaction=self.player_order,
            line=moved_line,
            amount=self.event.player_fee,
            status="processed",
        )
        option = {o["key"]: o for o in shown(row, self.staff)["options"]}["refund_player_fees"]
        self.assertEqual("", option["disabled_reason"])

    def test_withdraw_partial_team(self) -> None:
        self.tournament.teams.remove(self.team)
        self.tournament.partial_teams.add(self.team)
        RazorpayTransaction.objects.filter(pk=self.team_order.pk).update(type="partial-team-reg")
        row = self.withdraw()
        self.assertEqual(
            ("Teams", "partially registered", "withdrawn"),
            tuple(shown(row, self.staff)["changes"][0].values())[:3],
        )
        with gateway(return_value=ACCEPTED):
            row = self.run_card(row)
        self.assertEqual("done", row.status)
        self.assertFalse(
            Tournament.objects.filter(pk=self.tournament.pk, partial_teams=self.team).exists()
        )
        self.assertEqual(self.team_order, RazorpayRefund.objects.get().transaction)

    def test_free_team_has_no_refund(self) -> None:
        RazorpayTransaction.objects.filter(pk=self.team_order.pk).delete()
        row = self.withdraw()
        self.assertFalse(row.options["refund_team_fee"])
        data = shown(row, self.staff)
        self.assertEqual(["No refund"], data["money"])
        self.assertEqual(
            "No team fee to refund.",
            {o["key"]: o for o in data["options"]}["refund_team_fee"]["disabled_reason"],
        )
        with gateway() as refund:
            row = self.run_card(row)
        refund.assert_not_called()
        self.assertFalse(self.registered())

    def test_refund_failure_keeps_the_withdrawal(self) -> None:
        with gateway(side_effect=Exception("gateway said no")):
            row = self.run_card(self.withdraw())
        self.assertEqual("done", row.status)
        self.assertFalse(self.registered())
        self.assertTrue(self.emptied())
        failed = "Refund failed: Razorpay refused the refund: gateway said no"
        self.assertEqual(failed, row.last_error)
        self.assertEqual(failed, row.result[-1])
        self.assertEqual(
            f"Done: Home was withdrawn from {self.event.title}.{PART_FAILED}",
            TicketMessage.objects.get(ticket=self.ticket).message,
        )
        # The admins hear what actually happened to the money
        (body,) = [m.body for m in sent_emails() if "withdrawn" in m.subject]
        self.assertIn("The team fee refund didn't go through yet; staff will follow up.", body)
        self.assertNotIn("goes back", body)

    def test_a_failed_email_keeps_the_withdrawal(self) -> None:
        with (
            mock.patch("server.ticket.actions.teams.tell", side_effect=RuntimeError("smtp")),
            gateway(return_value=ACCEPTED),
        ):
            row = self.run_card(self.withdraw())
        self.assertEqual("done", row.status)

    def test_withdraw_blocks_live_tournament(self) -> None:
        for status, word in ((Tournament.Status.LIVE, "live"), ("COM", "completed")):
            Tournament.objects.filter(pk=self.tournament.pk).update(status=status)
            row = self.withdraw()
            self.assertEqual([f"{self.event.title} is {word}."], self.checks(row))
            with gateway() as refund, self.assertRaisesMessage(ActionRefused, f"is {word}"):
                self.run_card(row)
            refund.assert_not_called()
            self.assertTrue(self.registered())
            self.assertFalse(self.emptied())

    def test_player_fees_rechecked_under_the_lock(self) -> None:
        rival = Team.objects.create(name="Rivals")
        self.tournament.teams.add(rival)
        run = WithdrawTeam.run

        def moved_meanwhile(action: Any, *args: Any) -> Any:
            # Olga is moved to another team after the preview passed
            Registration.objects.filter(pk=self.reg.pk).update(team=rival)
            return run(action, *args)

        row = self.withdraw()
        with (
            mock.patch.object(WithdrawTeam, "run", autospec=True, side_effect=moved_meanwhile),
            gateway() as refund,
            self.assertRaisesMessage(ActionRefused, "now play on another team"),
        ):
            self.run_card(row, refund_player_fees=True)
        refund.assert_not_called()
        self.assertTrue(self.registered())
        self.assertTrue(RosterEntry.objects.filter(player=self.unpaid).exists())

    def test_player_fees_warn_about_players_moved_in(self) -> None:
        rival = Team.objects.create(name="Rivals")
        mover = named(self.player("mi@x.com", entry=False), "Mia", "In")
        self.order(mover, rival)
        Registration.objects.create(event=self.event, team=self.team, player=mover)
        RosterMove.objects.create(
            event=self.event, player=mover, from_team=rival, to_team=self.team
        )
        warning = "Some players here were paid for on another team. Refund them one by one."
        row = self.withdraw()
        self.assertNotIn(warning, self.checks(row, "warn"))
        TicketAction.objects.filter(pk=row.pk).update(
            options={"refund_team_fee": True, "refund_player_fees": True}
        )
        row.refresh_from_db()
        self.assertEqual([warning], self.checks(row, "warn"))
        with gateway(side_effect=refunds_ok):
            row = self.run_card(row)
        self.assertIn(
            "Mia In moved in from another team, so their fee wasn't refunded here.", row.result
        )
        (body,) = [m.body for m in sent_emails() if "withdrawn" in m.subject]
        self.assertIn(
            "The player fees go back to whoever paid them, except for players who moved in "
            "from another team.",
            body,
        )

    def test_email_matches_the_refunds_chosen(self) -> None:
        with gateway(return_value=ACCEPTED):
            self.run_card(self.withdraw(), refund_team_fee=False)
        (body,) = [m.body for m in sent_emails() if "withdrawn" in m.subject]
        self.assertIn("No fees were refunded.", body)
        self.assertNotIn("goes back", body)

    def test_email_names_the_team_fee_refund(self) -> None:
        with gateway(return_value=ACCEPTED):
            self.run_card(self.withdraw())
        (body,) = [m.body for m in sent_emails() if "withdrawn" in m.subject]
        self.assertIn("The team fee goes back to whoever paid it.", body)

    def test_no_admin_email_when_the_asker_is_the_only_admin(self) -> None:
        self.team.admins.remove(self.co)
        self.assertEqual([], shown(self.withdraw(), self.staff)["emails"])

    def test_open_checkout_blocks(self) -> None:
        self.held(self.unpaid, minutes_ago=5)
        self.assertEqual(
            ["A payment for Home's players is in progress. Try again in 20 minutes."],
            self.checks(self.withdraw()),
        )

    def test_withdraw_needs_both_permissions(self) -> None:
        clerk = User.objects.create_user("clerk@x.com", "clerk@x.com", "pw", is_staff=True)
        row = self.withdraw()
        for codename, missing in (
            ("change_tournament", "server.delete_registration"),
            ("delete_registration", "server.refund_razorpaytransaction"),
        ):
            clerk = grant(clerk, codename)
            self.assertEqual(
                f"Needs the {missing} permission. Ask an admin.",
                shown(row, clerk)["cannot_run_reason"],
            )
        self.staff = clerk
        with self.assertRaisesMessage(ActionRefused, "refund_razorpaytransaction"):
            self.run_card(row)
        self.assertTrue(self.registered())
        row = self.run_card(row, refund_team_fee=False)
        self.assertEqual("done", row.status)
        self.assertFalse(RazorpayRefund.objects.exists())

    def test_stale_team_already_withdrawn_blocks(self) -> None:
        row = self.withdraw()
        self.tournament.teams.remove(self.team)
        self.assertEqual([f"Home isn't registered for {self.event.title}."], self.checks(row))
        with gateway() as refund, self.assertRaisesMessage(ActionRefused, "isn't registered"):
            self.run_card(row)
        refund.assert_not_called()

    def test_only_the_teams_admin_may_ask(self) -> None:
        params = {"event": self.event.id, "team": self.team.id}
        prepare(self.ticket, "withdraw_team", params, source="ai", by=None, asker=self.admin)
        stranger = person("s@x.com", "Sid", "Stranger")
        with self.assertRaisesMessage(ActionInvalid, "Only an admin of Home"):
            prepare(self.ticket, "withdraw_team", params, source="ai", by=None, asker=stranger)

    def free_and_empty(self) -> None:
        """A free tournament still taking teams, and nobody on Home's roster."""
        self.event.team_fee = 0
        self.event.team_registration_start_date = today() - datetime.timedelta(days=1)
        self.event.team_registration_end_date = today() + datetime.timedelta(days=1)
        self.event.team_late_penalty_end_date = None
        self.event.save()
        Registration.objects.filter(event=self.event, team=self.team).delete()
        RosterEntry.objects.filter(event=self.event, team=self.team).delete()

    def test_agent_sends_an_admin_to_withdraw_a_free_team(self) -> None:
        self.free_and_empty()
        params = {"event": self.event.id, "team": self.team.id}
        with self.assertRaises(ActionInvalid) as refused:
            prepare(self.ticket, "withdraw_team", params, source="ai", by=None, asker=self.admin)
        how = (
            f'Open {self.event.title}, choose "Register your team" and press "Withdraw team" '
            "next to Home."
        )
        self.assertIn(f"The asker can do this themselves: {how}", str(refused.exception))
        self.assertIn("#tournament-registration", str(refused.exception))
        warn = [c for c in shown(self.withdraw(), self.staff)["checks"] if c["level"] == "warn"]
        self.assertEqual([f"They can do this themselves: {how}"], [c["text"] for c in warn])
        self.assertTrue(warn[0]["staff_only"])

    def test_no_self_withdrawal_with_a_roster_a_fee_or_registration_closed(self) -> None:
        params = {"event": self.event.id, "team": self.team.id}
        for undo in (
            lambda: RosterEntry.objects.create(event=self.event, team=self.team, player=self.her),
            lambda: Event.objects.filter(pk=self.event.pk).update(team_fee=TEAM_FEE),
            lambda: Event.objects.filter(pk=self.event.pk).update(
                team_registration_end_date=today() - datetime.timedelta(days=1)
            ),
        ):
            with self.subTest():
                self.free_and_empty()
                undo()
                self.tournament.refresh_from_db()
                TicketAction.objects.all().delete()
                prepare(
                    self.ticket, "withdraw_team", params, source="ai", by=None, asker=self.admin
                )

    def test_event_without_tournament_is_invalid(self) -> None:
        Tournament.objects.filter(pk=self.tournament.pk).delete()
        with self.assertRaisesMessage(ActionInvalid, "has no tournament"):
            self.withdraw()


class TestTeamAdmins(TeamsCase):
    def setUp(self) -> None:
        super().setUp()
        self.nina = named(self.player("n@x.com", entry=False), "Nina", "New")
        self.cara = named(self.player("co@x.com", entry=False), "Cara", "Co")

    def admins(self, **params: Any) -> TicketAction:
        return self.card("team_admins", team=self.team.id, **params)

    def test_admins_add(self) -> None:
        row = self.admins(add=self.nina.id)
        data = shown(row, self.staff)
        self.assertEqual("Make Nina New an admin of Home", data["title"])
        self.assertEqual(
            [
                {
                    "label": "Admins",
                    "before": "Ann Admin",
                    "after": "Ann Admin, Nina New",
                    "staff_only": False,
                }
            ],
            data["changes"],
        )
        self.assertEqual(["No money moves."], data["money"])
        self.assertEqual(["Nina New (made admin)"], data["emails"])
        # The asker, an admin, could add her themselves
        how = (
            'Open Home\'s page and press "Edit details". Under "Select the admins", add the new '
            'admin, then press "Update".'
        )
        warn = {"level": "warn", "text": f"They can do this themselves: {how}", "staff_only": True}
        self.assertEqual([warn], data["checks"])
        self.assertEqual([], shown(row, self.admin)["checks"])
        self.assertTrue(data["can_run"], data["cannot_run_reason"])
        row = self.run_card(row)
        self.assertEqual("done", row.status)
        self.assertEqual(["Nina New is now an admin of Home."], row.result)
        self.assertTrue(self.team.admins.filter(pk=self.nina.user_id).exists())
        self.assertEqual([["n@x.com"]], told("admin of Home"))

    def test_a_failed_email_keeps_the_admin_change(self) -> None:
        with mock.patch("server.ticket.actions.teams.tell", side_effect=RuntimeError("smtp")):
            row = self.run_card(self.admins(add=self.nina.id))
        self.assertEqual("done", row.status)

    def test_admins_remove(self) -> None:
        self.team.admins.add(self.cara.user)
        row = self.admins(remove=self.cara.id)
        self.assertEqual(
            ("Ann Admin, Cara Co", "Ann Admin"),
            (
                shown(row, self.staff)["changes"][0]["before"],
                shown(row, self.staff)["changes"][0]["after"],
            ),
        )
        row = self.run_card(row)
        self.assertEqual(["Cara Co is no longer an admin of Home."], row.result)
        self.assertFalse(self.team.admins.filter(pk=self.cara.user_id).exists())
        self.assertEqual([["co@x.com"]], told("admin of Home"))

    def test_admins_swap_in_one_card(self) -> None:
        row = self.admins(add=self.nina.id, remove=self.ann.id)
        data = shown(row, self.staff)
        self.assertEqual(
            "Make Nina New an admin of Home and remove Ann Admin as an admin of Home", data["title"]
        )
        self.assertEqual("Nina New", data["changes"][0]["after"])
        row = self.run_card(row)
        self.assertEqual([self.nina.user_id], list(self.team.admins.values_list("pk", flat=True)))
        # The asker is told on the ticket, not by email
        self.assertEqual([["n@x.com"]], told("admin of Home"))

    def test_admins_cannot_leave_none(self) -> None:
        row = self.admins(remove=self.ann.id)
        self.assertEqual(["This would leave Home with no admin."], self.checks(row))
        with self.assertRaisesMessage(ActionRefused, "no admin"):
            self.run_card(row)
        self.assertTrue(self.team.admins.filter(pk=self.admin.pk).exists())

    def test_admins_blocks_no_op(self) -> None:
        self.assertEqual(
            ["Ann Admin is already an admin of Home."],
            self.checks(self.admins(add=self.ann.id)),
        )
        self.assertEqual(
            ["Nina New isn't an admin of Home."], self.checks(self.admins(remove=self.nina.id))
        )

    def test_admins_needs_someone(self) -> None:
        with self.assertRaisesMessage(ActionInvalid, "Pick someone to make admin or remove"):
            self.admins()

    def test_admins_warns_when_asker_not_admin(self) -> None:
        warning = "The asker is not an admin of this team. Check with a current admin first."
        self.assertNotIn(warning, self.checks(self.admins(add=self.nina.id), "warn"))
        self.ticket = Ticket.objects.create(
            title="Make me admin", description="Please", created_by=self.nina.user, is_private=True
        )
        row = self.admins(add=self.nina.id)
        self.assertEqual(
            [{"level": "warn", "text": warning, "staff_only": True}],
            shown(row, self.staff)["checks"],
        )
        self.assertEqual([], shown(row, self.nina.user)["checks"])

    def test_self_add_cannot_also_remove_an_admin(self) -> None:
        params = {"team": self.team.id, "add": self.nina.id, "remove": self.ann.id}
        with self.assertRaisesMessage(ActionInvalid, "Only an admin of Home"):
            prepare(self.ticket, "team_admins", params, source="ai", by=None, asker=self.nina.user)

    def test_admins_asker_admin_or_the_player_added(self) -> None:
        params = {"team": self.team.id, "add": self.nina.id}
        with self.assertRaises(ActionInvalid) as refused:
            prepare(self.ticket, "team_admins", params, source="ai", by=None, asker=self.admin)
        self.assertIn("The asker can do this themselves: Open Home's page", str(refused.exception))
        self.assertIn("#team-admins", str(refused.exception))
        prepare(self.ticket, "team_admins", params, source="ai", by=None, asker=self.nina.user)
        with self.assertRaisesMessage(ActionInvalid, "Only an admin of Home"):
            prepare(self.ticket, "team_admins", params, source="ai", by=None, asker=self.cara.user)

    def test_the_steps_name_no_one(self) -> None:
        # The model is told to repeat them, and a third party's name must not reach it
        self.team.admins.add(self.cara.user)
        params = {"team": self.team.id, "add": self.nina.id, "remove": self.cara.id}
        with self.assertRaises(ActionInvalid) as refused:
            prepare(self.ticket, "team_admins", params, source="ai", by=None, asker=self.admin)
        text = str(refused.exception)
        self.assertIn("add the new admin and remove the admin leaving", text)
        for name in ("Nina", "New", "Cara", "Ann"):
            self.assertNotIn(name, text)

    def test_an_admin_cannot_remove_themselves(self) -> None:
        # Hub's team form refuses it, so the agent may prepare it
        self.team.admins.add(self.cara.user)
        params = {"team": self.team.id, "remove": self.ann.id}
        prepare(self.ticket, "team_admins", params, source="ai", by=None, asker=self.admin)
        self.assertEqual([], self.checks(self.admins(remove=self.ann.id), "warn"))
        params = {"team": self.team.id, "remove": self.cara.id}
        with self.assertRaisesMessage(ActionInvalid, "remove the admin leaving, then press"):
            prepare(self.ticket, "team_admins", params, source="ai", by=None, asker=self.admin)

    def test_admins_needs_change_team(self) -> None:
        clerk = grant(
            User.objects.create_user("clerk@x.com", "clerk@x.com", "pw", is_staff=True),
            "change_registration",
        )
        self.assertEqual(
            "Needs the server.change_team permission. Ask an admin.",
            shown(self.admins(add=self.nina.id), clerk)["cannot_run_reason"],
        )

    def test_stale_admin_already_added_blocks(self) -> None:
        row = self.admins(add=self.nina.id)
        self.team.admins.add(self.nina.user)
        self.assertEqual(["Nina New is already an admin of Home."], self.checks(row))
        with self.assertRaisesMessage(ActionRefused, "already an admin"):
            self.run_card(row)
