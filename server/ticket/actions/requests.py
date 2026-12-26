"""Decide a support request, or settle an order the gateway never reported."""

from typing import Any

from server.core.models import User
from server.registration.api import settle_if_paid
from server.season.models import Season
from server.servicerequests import service
from server.servicerequests.models import ServiceRequest, ServiceRequestStatus, ServiceRequestType
from server.ticket.actions.base import (
    Action,
    ActionInvalid,
    Change,
    Check,
    Field,
    FieldKind,
    Preview,
    RunResult,
    register,
)
from server.ticket.actions.runner import ActionRefused
from server.ticket.models import Ticket
from server.transaction.models import RazorpayTransaction

Type = RazorpayTransaction.TransactionTypeChoices


@register
class ApproveSponsorship(Action):
    kind = "approve_sponsorship"
    label = "Approve a sponsorship request"
    verb = "Approve"
    description = "Let the people on a sponsorship request buy the supported membership."
    fields = (Field("service_request", FieldKind.SERVICE_REQUEST, "Request"),)
    permissions = ("server.change_servicerequest",)

    def resolve(self, params: dict[str, Any]) -> ServiceRequest:
        item = (
            ServiceRequest.objects.filter(pk=params["service_request"])
            .select_related("user", "season")
            .first()
        )
        if item is None:
            raise ActionInvalid("That request doesn't exist.")
        return item

    def may_request(self, asker: User, objs: Any) -> str | None:
        if objs.user_id == asker.pk:
            return None
        return "Only the person who made the request can ask for this."

    def preview(self, objs: Any, options: dict[str, bool], ticket: Ticket) -> Preview:
        item = objs
        season = item.season or Season.current()
        names = [p.user.get_full_name() for p in item.service_players.select_related("user")]
        checks = []
        if item.type != ServiceRequestType.REQUEST_SPONSORED_SUBSCRIPTION:
            checks.append(Check("block", "This isn't a sponsorship request."))
        if item.status != ServiceRequestStatus.PENDING:
            checks.append(
                Check("block", f"This request is already {item.get_status_display().lower()}.")
            )
        if season is None:
            checks.append(Check("block", "There is no season to grant. Ask an admin to add one."))
        who = ", ".join(names) or "nobody listed"
        return Preview(
            title=f"Approve the sponsorship request for {who}",
            changes=[
                Change("Request", item.get_status_display().lower(), "approved"),
                Change("Players", "", who),
                Change("Season", "", season.name if season else "none"),
            ],
            money=["No money moves"],
            emails=["The person who asked"],
            checks=[
                *checks,
                Check(
                    "ok",
                    "This lets them buy the supported membership. It does not buy it for them.",
                ),
            ],
            public_summary=f"The sponsorship request for {who} was approved.",
            generic_summary="a sponsorship request was approved.",
        )

    def run(self, objs: Any, options: dict[str, bool], staff: User, ticket: Ticket) -> RunResult:
        try:
            item = service.decide(objs.pk, True, staff)
        except ValueError as e:
            raise ActionRefused(str(e)) from e
        return RunResult(lines=["The sponsorship request was approved."], changed=[item])


@register
class SettlePayment(Action):
    kind = "settle_payment"
    label = "Settle a missed payment"
    verb = "Settle"
    description = "Ask Razorpay about an order and mark it paid if the money was taken."
    fields = (Field("order", FieldKind.ORDER, "Order"),)
    permissions = ("server.change_razorpaytransaction",)

    def resolve(self, params: dict[str, Any]) -> RazorpayTransaction:
        order = RazorpayTransaction.objects.filter(pk=params["order"]).first()
        if order is None:
            raise ActionInvalid("That order doesn't exist.")
        return order

    def may_request(self, asker: User, objs: Any) -> str | None:
        if objs.user_id == asker.pk:
            return None
        return "Only the person who paid can ask for this."

    def preview(self, objs: Any, options: dict[str, bool], ticket: Ticket) -> Preview:
        order = objs
        checks = []
        if order.status in (*RazorpayTransaction.SETTLED, "failed"):
            checks.append(Check("block", f"Order {order.pk} is already {order.status}."))
        if order.type == Type.PLAYER_REGISTRATION:
            checks.append(
                Check(
                    "warn",
                    "Applying it may refund a line for a player already rostered elsewhere.",
                )
            )
        return Preview(
            title=f"Settle order {order.pk}",
            changes=[Change("Order", order.status, "paid")],
            money=[
                "Hub will ask Razorpay. It marks the order paid only if Razorpay captured the payment."
            ],
            emails=[],
            checks=checks,
            public_summary=f"Order {order.pk} was checked with Razorpay and marked paid.",
            generic_summary="an order was checked with Razorpay and marked paid.",
        )

    def run(self, objs: Any, options: dict[str, bool], staff: User, ticket: Ticket) -> RunResult:
        order = RazorpayTransaction.objects.get(pk=objs.pk)
        if order.status in (*RazorpayTransaction.SETTLED, "failed"):
            raise ActionRefused(f"Order {order.pk} is already {order.status}.")
        if not settle_if_paid(order):
            raise ActionRefused(
                "Razorpay shows no captured payment, or couldn't be reached; try again."
            )
        return RunResult(lines=[f"Order {order.pk} was marked paid."], changed=[order])
