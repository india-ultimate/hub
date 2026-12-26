"""The cards that approve a sponsorship request and settle a missed payment."""

from unittest import mock

from django.core import mail

from server.core.models import Player, User
from server.season.models import Season
from server.servicerequests.models import (
    ServiceRequest,
    ServiceRequestStatus,
    ServiceRequestType,
)
from server.subscription.sponsorship import has_grant
from server.tests.test_ticket_actions_framework import grant, shown
from server.tests.test_ticket_api import HandledTicketTestCase
from server.ticket.actions.runner import ActionRefused, prepare, run_action
from server.ticket.models import TicketAction
from server.transaction.models import RazorpayTransaction


class RequestsCase(HandledTicketTestCase):
    def card(self, kind: str, **params: object) -> TicketAction:
        return prepare(self.ticket, kind, params, source="staff", by=self.staff, asker=None)

    def blocks(self, row: TicketAction) -> list[str]:
        return [c["text"] for c in shown(row, self.staff)["checks"] if c["level"] == "block"]


class TestApproveSponsorship(RequestsCase):
    def setUp(self) -> None:
        super().setUp()
        self.staff = grant(self.staff, "change_servicerequest")
        self.season = Season.objects.get(name="Season 2025-2026")
        self.player = Player.objects.create(
            user=self.creator,
            date_of_birth="1990-01-01",
            gender="M",
            match_up="M",
            city="Pune",
        )
        self.item = ServiceRequest.objects.create(
            user=self.creator,
            type=ServiceRequestType.REQUEST_SPONSORED_SUBSCRIPTION,
            message="Please sponsor",
            season=self.season,
        )
        self.item.service_players.add(self.player)

    def approve(self) -> TicketAction:
        return self.card("approve_sponsorship", service_request=self.item.pk)

    def test_approve_grants_and_emails(self) -> None:
        User.objects.filter(pk=self.creator.pk).update(first_name="Cy", last_name="Asker")
        row = self.approve()
        data = shown(row, self.staff)
        self.assertEqual(["Cy Asker (who asked)"], data["emails"])
        self.assertEqual(self.season.name, data["changes"][2]["after"])
        self.assertIn("It does not buy it for them.", [c["text"] for c in data["checks"]][-1])
        self.assertTrue(data["can_run"], data["cannot_run_reason"])
        with self.captureOnCommitCallbacks(execute=True):
            row = run_action(row.id, self.staff, {})
        self.assertEqual("done", row.status)
        self.item.refresh_from_db()
        self.assertEqual(ServiceRequestStatus.APPROVED, self.item.status)
        self.assertTrue(has_grant(self.player, self.season))
        self.assertTrue([m for m in mail.outbox if self.creator.email in m.to])

    def test_approve_stale_already_decided_blocks(self) -> None:
        row = self.approve()
        ServiceRequest.objects.filter(pk=self.item.pk).update(status=ServiceRequestStatus.REJECTED)
        self.assertEqual(["This request is already rejected."], self.blocks(row))
        with self.assertRaisesMessage(ActionRefused, "already rejected"):
            run_action(row.id, self.staff, {})
        self.assertFalse(has_grant(self.player, self.season))

    def test_approve_wrong_type_blocks(self) -> None:
        ServiceRequest.objects.filter(pk=self.item.pk).update(
            type=ServiceRequestType.REQUEST_ACCOUNT_MERGE
        )
        self.assertEqual(["This isn't a sponsorship request."], self.blocks(self.approve()))

    def test_mcp_decide_still_works(self) -> None:
        from server.servicerequests import service

        service.decide(self.item.pk, True, self.staff)
        self.assertTrue(has_grant(self.player, self.season))
        with self.assertRaisesMessage(ValueError, "Someone else decided"):
            service.decide(self.item.pk, False, self.staff)


class TestSettlePayment(RequestsCase):
    def setUp(self) -> None:
        super().setUp()
        self.staff = grant(self.staff, "change_razorpaytransaction")
        self.order = RazorpayTransaction.objects.create(
            order_id="order_missed",
            amount=50000,
            currency="INR",
            status="created",
            user=self.creator,
            type="annual-subscription",
        )

    def settle(self) -> TicketAction:
        return self.card("settle_payment", order=self.order.pk)

    def test_settle_marks_paid_when_captured(self) -> None:
        row = self.settle()
        data = shown(row, self.staff)
        self.assertTrue(data["can_run"], data["cannot_run_reason"])
        with mock.patch(
            "server.ticket.actions.requests.settle_if_paid", return_value=True
        ) as settle:
            row = run_action(row.id, self.staff, {})
        self.assertEqual("done", row.status)
        settle.assert_called_once()
        self.assertEqual("order_missed", settle.call_args.args[0].pk)

    def test_settle_refuses_when_not_captured(self) -> None:
        row = self.settle()
        with (
            mock.patch("server.ticket.actions.requests.settle_if_paid", return_value=False),
            self.assertRaisesMessage(
                ActionRefused,
                "Razorpay shows no captured payment, or couldn't be reached; try again.",
            ),
        ):
            run_action(row.id, self.staff, {})
        row.refresh_from_db()
        self.assertEqual("pending", row.status)

    def test_settle_blocks_settled_order(self) -> None:
        row = self.settle()
        RazorpayTransaction.objects.filter(pk=self.order.pk).update(status="completed")
        self.assertEqual(["order_missed is already completed."], self.blocks(row))
        with (
            mock.patch("server.ticket.actions.requests.settle_if_paid") as settle,
            self.assertRaisesMessage(ActionRefused, "already completed"),
        ):
            run_action(row.id, self.staff, {})
        settle.assert_not_called()

    def test_player_order_warns(self) -> None:
        RazorpayTransaction.objects.filter(pk=self.order.pk).update(type="player-reg")
        (warn,) = [c for c in shown(self.settle(), self.staff)["checks"] if c["level"] == "warn"]
        self.assertIn("may refund a line", warn["text"])

    def test_preview_makes_no_network_call(self) -> None:
        with mock.patch("server.registration.api.client_for", side_effect=AssertionError) as c:
            shown(self.settle(), self.staff)
        c.assert_not_called()
