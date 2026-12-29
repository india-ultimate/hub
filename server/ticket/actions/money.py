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
from server.registration.limits import WHAT, over_limits, playing_counts, plural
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
    recipient,
    register,
)
from server.ticket.actions.roster import (
    _lock,
    _lock_rosters,
    _registration,
    _reread,
    payment_line,
)
from server.ticket.actions.runner import ActionRefused
from server.ticket.models import Ticket
from server.tournament.models import Event, Registration
from server.transaction.models import (
    RazorpayRefund,
    RazorpayTransaction,
    RazorpayTransactionPlayer,
)
from server.transaction.utils import standing_lines
from server.utils import today

logger = logging.getLogger(__name__)

REFUND_PERMISSIONS = ("server.refund_razorpaytransaction",)
Status = RazorpayTransaction.TransactionStatusChoices


def _days(n: int) -> str:
    return f"{n} day{'' if n == 1 else 's'}"


def _refund_emails(transaction: RazorpayTransaction) -> list[str]:
    # issue_refund_note emails the payer a note only against a receipt
    if Receipt.objects.filter(transaction=transaction, kind=Receipt.Kind.RECEIPT).exists():
        return [recipient(transaction.user, "the payer, with a refund note")]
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


def _lines(
    refunds: list[RazorpayRefund], failure: Exception | None, more_after: bool = False
) -> tuple[list[str], str]:
    """A line per refund made, then the failure, and the failure alone. `more_after`:
    refunds after the failed one were never tried."""
    lines = [
        f"Refunded {rupees(refund.amount)}{_whose(refund)} from {refund.transaction_id}."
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
    if lines or more_after:
        error = f"{error.rstrip('.')}. The rest was not refunded."
    return [*lines, error], error


def _refund_stop(line: RazorpayTransactionPlayer | None) -> str:
    if line is None:
        return "No payment found for this place."
    if not line.amount:
        return "This order is too old to refund one line. Refund it from admin."
    return ""


def _starts(event: Event) -> Check:
    days = (event.start_date - today()).days
    if days > 0:
        return Check("ok", f"The event starts in {_days(days)}")
    if days == 0:
        return Check("warn", "The event starts today")
    return Check("warn", f"The event started {_days(-days)} ago")


def _refund_money(reg: Registration, line: RazorpayTransactionPlayer) -> list[str]:
    """The card's money lines for refunding `line`, which paid for `reg`'s place."""
    changes, _ = describe_line_refund(line)  # its warning is that the place stays
    # A place passed on by a swap: the money goes back to whoever paid for it
    to = (
        f" to {line.transaction.user.get_full_name() or 'the payer'}"
        if line.player_id != reg.player_id
        else ""
    )
    return [f"Refund {rupees(line.amount or 0)}{to} from {line.transaction_id}", *changes]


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
            money = _refund_money(reg, line)
            emails = _refund_emails(line.transaction)
        check = _starts(reg.event)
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


def _players(n: int) -> str:
    return f"{n} player{'' if n == 1 else 's'}"


def _name(reg: Registration) -> str:
    return reg.player.user.get_full_name()


Paid = tuple[Registration, RazorpayTransactionPlayer]


Unpaid = tuple[Registration, RazorpayTransactionPlayer | None, str | Registration]


def _plan(regs: tuple[Registration, ...]) -> tuple[list[Paid], list[Unpaid]]:
    """The payments to refund, each once, and the rest of `regs` with why not: a stop
    text, or the registration whose refund already covers the same payment."""
    plan: list[Paid] = []
    rest: list[Unpaid] = []
    first: dict[int, Registration] = {}
    for reg in regs:
        line = payment_line(reg)
        if line is not None and line.pk in first:
            # A swapped-out player who came back may have paid again: that is this place's,
            # unless she stays on the roster, when it pays for her own place
            here = {"event": reg.event, "team_id": reg.team_id, "player_id": line.player_id}
            stays = Registration.objects.filter(**here).exclude(pk__in=[r.pk for r in regs])
            spare = (
                None
                if stays.exists()
                else standing_lines(reg.event, reg.team_id, line.player_id)
                .exclude(pk__in=first)
                .select_related("transaction__user")
                .first()
            )
            if spare is None:
                rest.append((reg, line, first[line.pk]))
                continue
            line = spare
        if line is None or _refund_stop(line):
            rest.append((reg, line, _refund_stop(line)))
        else:
            first[line.pk] = reg
            plan.append((reg, line))
    return plan, rest


def _owed(reg: Registration, line: RazorpayTransactionPlayer | None, why: str) -> str:
    """A run's line for a payment left unrefunded: once the players are gone, the only
    record of who is still owed what."""
    where = ""
    if line is not None:
        where = f", {rupees(line.amount)} from" if line.amount else ", from"
        where += f" {line.transaction_id}"
    return f"{_name(reg)}{where}. {why}"


@register
class RemovePlayers(Action):
    kind = "remove_players"
    label = "Remove paid players from a roster"
    verb = "Remove"
    description = (
        "Take several paid players off one team's roster for an event, refunding what each paid."
    )
    fields = (Field("registrations", FieldKind.REGISTRATION, "Registrations", many=True),)
    options = (Option("refund", "Refund the payments", True),)
    permissions = RemovePlayer.permissions
    option_permissions = RemovePlayer.option_permissions
    irreversible = True

    def resolve(self, params: dict[str, Any]) -> tuple[Registration, ...]:
        # A tuple: the agent reads each of a tuple's rows for who a card is about
        ids = params["registrations"]
        regs = tuple(
            Registration.objects.filter(pk__in=ids)
            .select_related("event__series", "team", "player__user")
            .order_by("pk")
        )
        if missing := sorted(set(ids) - {reg.pk for reg in regs}):
            raise ActionInvalid(f"Registration {missing[0]} doesn't exist.")
        if len({(reg.event_id, reg.team_id) for reg in regs}) > 1:
            raise ActionInvalid("All the players must be on one team's roster for one event.")
        return regs

    def may_request(self, asker: User, objs: Any) -> str | None:
        return RemovePlayer().may_request(asker, objs[0])

    def preview(self, objs: Any, options: dict[str, bool], ticket: Ticket) -> Preview:
        regs: tuple[Registration, ...] = objs
        event, team = regs[0].event, regs[0].team.name
        changes = [Change("Roster", f"{_name(reg)} on {team}", "removed") for reg in regs]
        money, checks, emails = [], [], []
        plan, rest = _plan(regs) if options.get("refund") else ([], [])
        for reg, line in plan:
            money += _refund_money(reg, line)
        for transaction in {line.transaction_id: line.transaction for _, line in plan}.values():
            emails += _refund_emails(transaction)
        if len(plan) > 1:
            money.append(f"Total refund {rupees(sum(line.amount or 0 for _, line in plan))}")
        for reg, _, why in rest:
            if isinstance(why, Registration):
                text = (
                    f"{_name(reg)}'s place was paid by the same payment as {_name(why)}'s; "
                    "refunded once"
                )
            else:
                text = f"No refund for {_name(reg)}: {why}"
            checks.append(Check("warn", text))
        playing = Registration.objects.filter(event=event, team=regs[0].team, is_playing=True)
        before = playing.count()
        after = before - sum(reg.is_playing for reg in regs)
        roster, limit = f"Roster {before} → {after}", event.roster_limit()
        if limit is None:
            check = Check("ok", roster)
        elif after <= limit:
            check = Check("ok", f"{roster}, within the limit of {limit}")
        else:
            check = Check("warn", f"{roster}, still over the limit of {limit}")
        left = playing_counts(playing.exclude(pk__in=[reg.pk for reg in regs]))
        for mu, n, cap in over_limits(event, left):
            if mu is not None:
                text = f"{plural(n, WHAT[mu])} left, still over the limit of {cap}"
                checks.append(Check("warn", text))
        players = _players(len(regs))
        return Preview(
            title=f"Remove {players} from {team}'s roster for {event.title}",
            changes=changes,
            money=money or ["No refund"],
            emails=emails,
            checks=[_starts(event), check, *checks],
            public_summary=f"{players.capitalize()} {'was' if len(regs) == 1 else 'were'} "
            f"removed from {team}'s roster.",
            generic_summary=f"players were removed from {team}'s roster.",
        )

    def run(self, objs: Any, options: dict[str, bool], staff: User, ticket: Ticket) -> RunResult:
        regs: tuple[Registration, ...] = objs
        with db_transaction.atomic():
            _lock_rosters(regs[0].event, regs[0].team)
            # Every one re-read before any is deleted, so a stale card removes no one
            regs = tuple(_reread(reg) for reg in regs)
            # Found while every place is still on the roster, as the preview found them
            plan, rest = _plan(regs) if options.get("refund") else ([], [])
            for reg in regs:
                RosterEntry.objects.filter(
                    event=reg.event, team=reg.team, player=reg.player
                ).delete()
                reg.delete()
        team = regs[0].team.name
        result = [f"{_name(reg)} was removed from {team}'s roster." for reg in regs]
        refunds: list[RazorpayRefund] = []
        failure: Exception | None = None
        owed: list[str] = []
        reason = f"Ticket #{ticket.id}"
        for reg, line in plan:
            if failure is not None:
                owed.append(f"Not refunded: {_owed(reg, line, 'An earlier refund failed.')}")
                continue
            # _send calls it at once, so it sees this loop's line
            send = lambda: [refund_line(line, staff, reason)]  # noqa: B023, E731
            made, failure = _send(send, line.transaction)
            refunds += made
            # Stop at the first failure: one that may have gone out is never sent again
            if isinstance(failure, RefundRefused):
                owed.append(f"Not refunded: {_owed(reg, line, 'The refund failed.')}")
            # Unless its refund was saved as standing before the error: it went back
            elif failure is not None and not _went_back([r for r in made if r.line_id == line.pk]):
                owed.append(f"Check Razorpay: {_owed(reg, line, '')}".rstrip())
        more, error = _lines(refunds, failure, more_after=len(owed) > 1)
        # A payment staff were warned about, or one that changed since the preview
        owed += [
            f"Not refunded: {_owed(reg, line, why)}"
            for reg, line, why in rest
            if isinstance(why, str)
        ]
        # The registrations are gone, so their history goes on the players
        return RunResult(
            lines=result + more + owed, changed=[reg.player for reg in regs], error=error
        )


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
            raise ActionInvalid(f"That person isn't on {order.pk}.")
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
            title = f"Refund {name}'s share of {order.pk}"
            summary = f"{name}'s share of {order.pk} was refunded."
        else:
            amount = order.amount - refunded
            changes, warnings = describe_order_refund(order)
            title = f"Refund {order.pk}"
            summary = f"{order.pk} was refunded."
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
            money=[f"Refund {rupees(amount)} of {order.pk}", *changes],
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
