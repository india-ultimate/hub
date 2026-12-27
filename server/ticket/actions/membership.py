"""Move a paid membership to the player it was meant for. No money moves.

The order's line itself moves to the new player, so a line's player is always
the person whose membership it paid for: a later refund of that line takes the
membership back from the right person, and the payer's order list says who
it now pays for. The membership it leaves is put back as a refund of the line
would leave it.
"""

from typing import Any

from django.db import transaction as db_transaction
from django.db.models import Q

from server.core.models import Player, User
from server.receipts.models import Receipt
from server.receipts.money import rupees
from server.subscription.emails import queue_confirmation
from server.subscription.models import Subscription
from server.subscription.numbers import assign_number
from server.subscription.purchase import _activate
from server.subscription.refunds import STANDING, _undo, unrefunded
from server.subscription.sponsorship import has_grant
from server.ticket.actions.base import (
    Action,
    ActionInvalid,
    Change,
    Check,
    Field,
    FieldKind,
    Preview,
    RunResult,
    recipient,
    register,
)
from server.ticket.actions.runner import ActionRefused, tell
from server.ticket.models import Ticket
from server.transaction.models import (
    RazorpayRefund,
    RazorpayTransaction,
    RazorpayTransactionPlayer,
)

Status = RazorpayTransaction.TransactionStatusChoices
Objs = tuple[RazorpayTransaction, RazorpayTransactionPlayer, Player]


def _name(player: Player) -> str:
    return player.user.get_full_name() or "Unnamed account"


def _stops(order: RazorpayTransaction, line: RazorpayTransactionPlayer, to: Player) -> list[str]:
    """Why this membership can't move now, if it can't."""
    if order.status == Status.REFUNDED:
        return ["This order has been refunded."]
    if order.status != Status.COMPLETED:
        return ["This order was never paid."]
    if order.type != RazorpayTransaction.TransactionTypeChoices.ANNUAL_SUBSCRIPTION:
        return ["This order didn't pay for a membership."]
    if RazorpayRefund.objects.filter(line=line, status__in=STANDING).exists():
        return ["This line has already been refunded."]
    held, plan = line.subscription, line.plan
    if held is None or plan is None or held.player_id != line.player_id:
        return ["This payment was never applied to a membership. Move it by hand."]
    stops = []
    others = unrefunded(RazorpayTransactionPlayer.objects.filter(subscription=held)).exclude(
        pk=line.pk
    )
    if others.filter(transaction__payment_date__gt=order.payment_date).exists():
        stops.append("A later payment on this membership has not been refunded. Move it by hand.")
    elif (
        others.exists()
        or not held.is_active
        or held.refunded_at is not None
        or held.plan_id != plan.pk
        or line.amount != plan.amount
        or held.amount_paid != line.amount
    ):
        stops.append("This payment is only part of the membership. Move it by hand.")
    if RazorpayTransactionPlayer.objects.filter(transaction=order, player=to).exists():
        stops.append(f"{_name(to)} is already on {order.pk}.")
    theirs = (
        Subscription.objects.for_season(plan.season)
        .filter(player=to, is_active=True)
        .select_related("plan__type")
        .first()
    )
    if theirs is not None:
        tier = theirs.plan.type.name if theirs.plan is not None else "a membership"
        stops.append(f"{_name(to)} already holds {tier} for {plan.season.name}.")
    if plan.type.requires_grant and not has_grant(to, plan.season):
        stops.append(
            f"{plan.type.name} needs approval, and {_name(to)} has none for {plan.season.name}."
        )
    return stops


def _told(
    order: RazorpayTransaction, line: RazorpayTransactionPlayer, to: Player, ticket: Ticket
) -> list[tuple[User, str]]:
    """(user, role) for each person told by plain email: the ticket's creator reads
    the ticket message instead, and the new member gets their confirmation."""
    told: dict[int, tuple[User, str]] = {}
    for user, role in ((line.player.user, "the player it moves from"), (order.user, "the payer")):
        if user.pk not in (ticket.created_by_id, to.user_id) and user.pk not in told:
            told[user.pk] = (user, role)
    return list(told.values())


@register
class TransferMembership(Action):
    kind = "transfer_membership"
    label = "Move a paid membership to another player"
    verb = "Move"
    description = (
        "Give the membership one person's share of an order paid for to the player it was "
        "meant for. No money moves."
    )
    fields = (
        Field("order", FieldKind.ORDER, "Order"),
        Field("player", FieldKind.PLAYER, "Paid for"),
        Field("to_player", FieldKind.PLAYER, "Move to"),
    )
    permissions = ("server.change_subscription", "server.change_razorpaytransaction")

    def resolve(self, params: dict[str, Any]) -> Objs:
        order = (
            RazorpayTransaction.objects.filter(pk=params["order"]).select_related("user").first()
        )
        if order is None:
            raise ActionInvalid("That order doesn't exist.")
        line = (
            RazorpayTransactionPlayer.objects.filter(transaction=order, player_id=params["player"])
            .select_related("player__user", "plan__season", "plan__type", "subscription")
            .first()
        )
        if line is None:
            raise ActionInvalid(f"That person isn't on {order.pk}.")
        to = Player.objects.filter(pk=params["to_player"]).select_related("user").first()
        if to is None:
            raise ActionInvalid("That player doesn't exist.")
        if to.pk == line.player_id:
            raise ActionInvalid("Pick someone else to move the membership to.")
        return order, line, to

    def may_request(self, asker: User, objs: Any) -> str | None:
        if objs[0].user_id == asker.pk:
            return None
        return "Only the payer of this order can ask for this."

    def preview(self, objs: Any, options: dict[str, bool], ticket: Ticket) -> Preview:
        order, line, to = objs
        old, new = _name(line.player), _name(to)
        season = line.plan.season.name if line.plan is not None else "this season's"
        tier = line.plan.type.name if line.plan is not None else "Membership"
        checks = [Check("block", text) for text in _stops(order, line, to)]
        receipts = Receipt.objects.filter(transaction=order, kind=Receipt.Kind.RECEIPT)
        checks += [
            Check(
                "warn",
                f"Receipt {receipt.number} still names {old}. Receipts can't be changed; "
                "the payer, amount and order on it stay correct.",
                staff_only=True,
            )
            for receipt in receipts
        ]
        checks.append(
            Check(
                "warn",
                f"{old} stops counting as a member for {season}. {new} needs this season's "
                "waiver and code of conduct before they can be rostered.",
            )
        )
        return Preview(
            title=f"Move {old}'s {season} membership to {new}",
            changes=[
                Change(f"{old}'s membership", tier, "None"),
                Change(f"{new}'s membership", "None", tier),
                Change(f"Person paid for on {order.pk}", old, new),
            ],
            money=[
                (
                    f"No money moves. The {rupees(line.amount or 0)} paid on {order.pk} now "
                    f"counts for {new}."
                )
            ],
            emails=[
                *(recipient(user, role) for user, role in _told(order, line, to, ticket)),
                recipient(to.user, "the new member, with their membership details"),
            ],
            checks=checks,
            public_summary=f"{old}'s {season} membership was moved to {new}.",
            generic_summary="a paid membership was moved to another player.",
        )

    def run(self, objs: Any, options: dict[str, bool], staff: User, ticket: Ticket) -> RunResult:
        order, line, to = objs
        with db_transaction.atomic():
            # refund_line's lock, so a refund and a move of one line queue up
            RazorpayTransaction.objects.select_for_update().filter(pk=order.pk).first()
            order.refresh_from_db()
            line = (
                RazorpayTransactionPlayer.objects.select_for_update()
                .filter(pk=line.pk, player=line.player_id)
                .select_related("player__user", "plan__season", "plan__type", "subscription")
                .first()
            )
            if line is None:
                raise ActionRefused(f"That person isn't on {order.pk}.")
            if line.plan is not None:
                # Both memberships, so a capture or another move can't change them under us
                mine = Q(pk=line.subscription_id) | Q(player=to, season=line.plan.season_id)
                list(Subscription.objects.select_for_update().filter(mine).order_by("pk"))
                line.refresh_from_db(fields=["subscription"])
            if stops := _stops(order, line, to):
                raise ActionRefused(" ".join(stops))
            assert line.plan is not None and line.subscription is not None  # noqa: S101 - _stops
            season, old, left = line.plan.season, _name(line.player), line.subscription
            told = [user for user, _ in _told(order, line, to, ticket)]
            _undo(left, line)
            held = Subscription.objects.filter(player=to, season=season).first() or Subscription(
                player=to, season=season
            )
            _activate(held, line.plan, line.amount or 0)
            line.player, line.subscription = to, held
            line.save(update_fields=["player", "subscription"])
            assign_number(to, season)
            summary = f"{old}'s {season.name} membership was moved to {_name(to)}."
            db_transaction.on_commit(lambda: queue_confirmation(held, moved=True), robust=True)
            db_transaction.on_commit(
                lambda: tell(
                    told,
                    "An India Ultimate membership was moved",
                    f"Hi,\n\nHub moved the {season.name} membership paid for on order "
                    f"{order.pk}: {summary} No money moved.\n\n"
                    "If this looks wrong, raise a help ticket on Hub.\n",
                ),
                robust=True,
            )
        return RunResult(lines=[summary], changed=[left, held, order])
