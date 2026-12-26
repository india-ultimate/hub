"""Remove a paid player from a roster, or refund a payment. Money always moves
last, after the data change has committed, so a refund that went out is never
rolled back and one that fails never undoes the change."""

import logging
from collections.abc import Callable
from typing import Any

from django.db import transaction as db_transaction

from server.core.models import Player, User
from server.receipts.models import Receipt
from server.receipts.money import rupees
from server.registration.models import RosterEntry
from server.subscription.describe import describe_line_refund, describe_order_refund
from server.subscription.refunds import (
    STANDING,
    RefundRefused,
    refund_line,
    refund_order,
    refunded_total,
)
from server.ticket.actions.base import (
    Action,
    ActionInvalid,
    Change,
    Check,
    Field,
    FieldKind,
    Option,
    Preview,
    RunResult,
    register,
)
from server.ticket.actions.roster import _lock, _registration, payment_line
from server.ticket.actions.runner import ActionRefused
from server.ticket.models import Ticket
from server.tournament.models import Registration
from server.transaction.models import (
    RazorpayRefund,
    RazorpayTransaction,
    RazorpayTransactionPlayer,
)
from server.utils import today

logger = logging.getLogger(__name__)

REFUND_PERMISSIONS = ("server.refund_razorpaytransaction",)
Status = RazorpayTransaction.TransactionStatusChoices


def _days(n: int) -> str:
    return f"{n} day{'' if n == 1 else 's'}"


def _refund_emails(transaction: RazorpayTransaction) -> list[str]:
    # issue_refund_note emails the payer a note only against a receipt
    if Receipt.objects.filter(transaction=transaction, kind=Receipt.Kind.RECEIPT).exists():
        return ["The payer, with a refund note"]
    return []


def _send(
    send: Callable[[], list[RazorpayRefund]], transaction: RazorpayTransaction
) -> tuple[list[RazorpayRefund], Exception | None]:
    """The refunds `send` made, a failed one included, and what stopped it.
    refund_order goes line by line, so money may have moved for some lines
    before a later one failed."""
    made = RazorpayRefund.objects.filter(transaction=transaction)
    before = set(made.values_list("pk", flat=True))
    try:
        return send(), None
    except Exception as e:  # the data change has committed: report, never raise
        if not isinstance(e, RefundRefused):
            logger.exception("A ticket refund on order %s failed", transaction.pk)
        return list(made.exclude(pk__in=before).select_related("line__player__user")), e


def _whose(refund: RazorpayRefund) -> str:
    return f" for {refund.line.player.user.get_full_name()}" if refund.line else ""


def _went_back(refunds: list[RazorpayRefund]) -> list[RazorpayRefund]:
    return [refund for refund in refunds if refund.status in STANDING]


def _lines(refunds: list[RazorpayRefund], failure: Exception | None) -> tuple[list[str], str]:
    """A line per refund made, then the failure, and the failure alone."""
    lines = [
        f"Refunded {rupees(refund.amount)}{_whose(refund)} from order {refund.transaction_id}."
        for refund in _went_back(refunds)
    ]
    if failure is None:
        return lines, ""
    if isinstance(failure, RefundRefused):
        failed = next((r for r in refunds if r.status not in STANDING), None)
        error = f"Refund failed{_whose(failed) if failed else ''}: {failure}"
    else:
        # It may have reached Razorpay before it broke, so refunding again may pay twice
        error = "Refund may not have gone through: check Razorpay before refunding again."
    if lines:
        error = f"{error.rstrip('.')}. The rest was not refunded."
    return [*lines, error], error


def _refund_stop(line: RazorpayTransactionPlayer | None) -> str:
    if line is None:
        return "No payment found for this place."
    if not line.amount:
        return "This order is too old to refund one line. Refund it from admin."
    return ""


@register
class RemovePlayer(Action):
    kind = "remove_player"
    label = "Remove a paid player from a roster"
    verb = "Remove"
    description = "Take a paid player off a team's roster for an event, refunding what they paid."
    fields = (Field("registration", FieldKind.REGISTRATION, "Registration"),)
    options = (Option("refund", "Refund the payment", True),)
    permissions = ("server.delete_registration",)
    option_permissions = {"refund": REFUND_PERMISSIONS}
    irreversible = True

    def resolve(self, params: dict[str, Any]) -> Registration:
        return _registration(params["registration"])

    def may_request(self, asker: User, objs: Any) -> str | None:
        team = objs.team
        if team.admins.filter(pk=asker.pk).exists():
            return None
        return f"Only an admin of {team.name} can ask for this."

    def preview(self, objs: Any, options: dict[str, bool], ticket: Ticket) -> Preview:
        reg = objs
        name, team = reg.player.user.get_full_name(), reg.team.name
        line = payment_line(reg)
        stop = _refund_stop(line)
        money, emails = ["No refund"], []
        if line is not None and options.get("refund") and not stop:
            changes, _ = describe_line_refund(line)  # its warning is that the place stays
            # A place passed on by a swap: the money goes back to whoever paid for it
            to = (
                f" to {line.transaction.user.get_full_name() or 'the payer'}"
                if line.player_id != reg.player_id
                else ""
            )
            money = [
                f"Refund {rupees(line.amount or 0)}{to} from order {line.transaction_id}",
                *changes,
            ]
            emails = _refund_emails(line.transaction)
        days = (reg.event.start_date - today()).days
        if days > 0:
            check = Check("ok", f"The event starts in {_days(days)}")
        elif days == 0:
            check = Check("warn", "The event starts today")
        else:
            check = Check("warn", f"The event started {_days(-days)} ago")
        return Preview(
            title=f"Remove {name} from {team}'s roster for {reg.event.title}",
            changes=[Change("Roster", f"{name} on {team}", "removed")],
            money=money,
            emails=emails,
            checks=[check],
            public_summary=f"{name} was removed from {team}'s roster.",
            generic_summary=f"a player was removed from {team}'s roster.",
            disabled_options={"refund": stop} if stop else {},
        )

    def run(self, objs: Any, options: dict[str, bool], staff: User, ticket: Ticket) -> RunResult:
        reg = objs
        with db_transaction.atomic():
            reg = _lock(reg, reg.team)
            line = payment_line(reg) if options.get("refund") else None
            if options.get("refund") and (stop := _refund_stop(line)):
                raise ActionRefused(stop)
            player: Player = reg.player
            RosterEntry.objects.filter(event=reg.event, team=reg.team, player=player).delete()
            reg.delete()
        lines = [f"{player.user.get_full_name()} was removed from {reg.team.name}'s roster."]
        error = ""
        if line is not None:
            reason = f"Ticket #{ticket.id}"
            refunds, failure = _send(lambda: [refund_line(line, staff, reason)], line.transaction)
            more, error = _lines(refunds, failure)
            lines += more
        # The registration is gone, so its history goes on the player
        return RunResult(lines=lines, changed=[player], error=error)


@register
class RefundPayment(Action):
    kind = "refund_payment"
    label = "Refund a payment"
    verb = "Refund"
    description = "Refund what is left of an order, or one person's share of it."
    fields = (
        Field("order", FieldKind.ORDER, "Order"),
        Field("player", FieldKind.PLAYER, "Only this person's share", required=False),
    )
    permissions = REFUND_PERMISSIONS
    irreversible = True

    def resolve(
        self, params: dict[str, Any]
    ) -> tuple[RazorpayTransaction, RazorpayTransactionPlayer | None]:
        order = (
            RazorpayTransaction.objects.filter(pk=params["order"]).select_related("team").first()
        )
        if order is None:
            raise ActionInvalid("That order doesn't exist.")
        if "player" not in params:
            return order, None
        line = (
            RazorpayTransactionPlayer.objects.filter(transaction=order, player_id=params["player"])
            .select_related("player__user", "subscription__season", "transaction")
            .first()
        )
        if line is None:
            raise ActionInvalid(f"That person isn't on order {order.pk}.")
        return order, line

    def may_request(self, asker: User, objs: Any) -> str | None:
        order = objs[0]
        if order.user_id == asker.pk or (
            order.team is not None and order.team.admins.filter(pk=asker.pk).exists()
        ):
            return None
        return "Only the payer or an admin of the team that paid can ask for this."

    def preview(self, objs: Any, options: dict[str, bool], ticket: Ticket) -> Preview:
        order, line = objs
        refunded = refunded_total(order)
        if line is not None:
            amount = line.amount or 0
            changes, warnings = describe_line_refund(line)
            name = line.player.user.get_full_name()
            title = f"Refund {name}'s share of order {order.pk}"
            summary = f"{name}'s share of order {order.pk} was refunded."
        else:
            amount = order.amount - refunded
            changes, warnings = describe_order_refund(order)
            title = f"Refund order {order.pk}"
            summary = f"Order {order.pk} was refunded."
        block = ""
        if (
            line is not None
            and RazorpayRefund.objects.filter(line=line, status__in=STANDING).exists()
        ):
            block = "This line has already been refunded."
        elif order.status == Status.REFUNDED or refunded >= order.amount:
            block = "This order has already been refunded."
        elif order.status != Status.COMPLETED:
            block = "This order was never paid."
        elif not amount:
            block = "This line has no amount of its own. Refund the whole order instead."
        # About the order's bookkeeping: for staff, not the asker
        checks = [Check("warn", text, staff_only=True) for text in warnings]
        if block:
            checks.insert(0, Check("block", block))
        return Preview(
            title=title,
            changes=[],
            money=[f"Refund {rupees(amount)} of order {order.pk}", *changes],
            emails=_refund_emails(order),
            checks=checks,
            public_summary=summary,
            generic_summary="a payment was refunded.",
        )

    def run(self, objs: Any, options: dict[str, bool], staff: User, ticket: Ticket) -> RunResult:
        order, line = objs
        reason = f"Ticket #{ticket.id}"
        refunds, failure = _send(
            (
                (lambda: [refund_line(line, staff, reason)])
                if line is not None
                else (lambda: refund_order(order, staff, reason))
            ),
            order,
        )
        lines, error = _lines(refunds, failure)
        if isinstance(failure, RefundRefused) and not _went_back(refunds):
            # Refused before any money moved, so the card can run again
            raise ActionRefused(error)
        return RunResult(lines=lines, changed=[order], error=error)
