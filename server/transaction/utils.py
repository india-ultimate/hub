import contextlib
import logging
import time
from typing import Any

from django.conf import settings
from django.db import IntegrityError
from django.db import transaction as db_transaction
from django.db.models import Model, Q, QuerySet

from server.core.models import Player, Team, User
from server.guardians.access import wards_of
from server.middleware import unlogged
from server.payment_account.models import PaymentAccount
from server.receipts.issue import rows_for_order
from server.receipts.money import rupees
from server.receipts.rows import Row, person_label, row
from server.registration.models import RosterEntry, RosterMove
from server.registration.windows import (
    last_team_registration_day,
    late_penalty,
    rostering_open,
    team_late_penalty,
)
from server.season.models import Season
from server.series.models import Role, is_playing_role
from server.subscription import catalog, eligibility
from server.subscription.pricing import MAX_GROUP, NeedsGrant, NotForSale, Quote, quote
from server.subscription.purchase import fulfil
from server.tournament.models import Event, Registration, Tournament
from server.tournament.utils import can_register_player_to_series_event, series_role
from server.types import message_response
from server.utils import is_today_in_between_dates

from .client import razorpay
from .models import (
    AuthenticatedHttpRequest,
    ManualTransaction,
    PaymentGateway,
    PhonePeTransaction,
    RazorpayRefund,
    RazorpayTransaction,
    RazorpayTransactionPlayer,
)
from .schema import (
    PlayerRegistrationSchema,
    SubscriptionOrderSchema,
    TeamRegistrationSchema,
)

logger = logging.getLogger(__name__)
Kinds = RazorpayTransaction.TransactionTypeChoices

NOT_SET_UP = "Payments for this tournament aren't set up yet. Please contact the organisers."


class ValidationError(Exception):
    """An order that cannot be placed, with the reason to show the buyer."""


def _names(players: list[Player]) -> str:
    names = ", ".join(sorted(player.user.get_full_name() for player in players))
    if len(names) > razorpay.RAZORPAY_NOTES_MAX:
        names = names[:500] + "..."
    return names


def build_subscription_order(
    order: SubscriptionOrderSchema,
) -> tuple[Season, list[tuple[Player, Quote]]]:
    """Check every line and price it, before any money is involved.

    Nothing about a subscription is created here. A payment that never
    completes must leave no trace, which is what the old code got wrong.
    """
    try:
        season = Season.objects.get(id=order.season_id)
    except Season.DoesNotExist as error:
        raise ValidationError("Season does not exist!") from error

    # You may only buy the season that is running. Plans stay is_available
    # after a season ends, and a tab opened before the picker was removed
    # still offers every season; the page stopped asking, this is the money.
    if season != Season.current():
        raise ValidationError(f"{season.name} is not the season that is running.")

    if not order.items:
        raise ValidationError("An order needs at least one person in it.")
    if len(order.items) > MAX_GROUP:
        raise ValidationError(f"An order can hold at most {MAX_GROUP} people.")

    player_ids = [item.player_id for item in order.items]
    if len(set(player_ids)) != len(player_ids):
        raise ValidationError("The same person appears twice in this order.")

    players = {
        player.id: player
        for player in Player.objects.filter(id__in=player_ids).select_related("user")
    }
    missing = sorted(set(player_ids) - set(players))
    if missing:
        raise ValidationError(f"Some players couldn't be found in the DB: {missing}")

    lines = []
    for item in order.items:
        player = players[item.player_id]
        plan = catalog.plan_for(season, item.plan_type)
        if plan is None:
            raise ValidationError(f"{item.plan_type} is not offered for {season.name}.")
        try:
            priced = quote(player, plan)
        except (NotForSale, NeedsGrant) as error:
            raise ValidationError(f"{unlogged(player.user.get_full_name())}: {error}") from error
        lines.append((player, priced))

    return season, lines


def order_description(
    kind: str,
    buyer: str,
    player_names: str,
    *,
    team_name: str = "",
    event_title: str = "",
    form_title: str = "",
    single_line: tuple[str, str, str] | None = None,
) -> str:
    """What Razorpay shows for an order; single_line is (member, tier, season)."""
    if kind in (Kinds.TEAM_REGISTRATION, Kinds.PARTIAL_TEAM_REGISTRATION):
        description = f"Team registration payment by {buyer} for {team_name}, event: {event_title}"
    elif kind == Kinds.PLAYER_REGISTRATION:
        description = (
            f"Player registration payment by {buyer} for {player_names}, event: {event_title}"
        )
    elif kind == Kinds.FORM_PAYMENT:
        description = f"Payment by {buyer} for form: {form_title}"
    elif single_line is not None:
        member, tier, season = single_line
        description = f"{tier.removesuffix(' Subscription')} subscription for {member}, {season}"
    else:
        description = f"Subscription group payment by {buyer} for {player_names}"
    if len(description) > razorpay.RAZORPAY_DESCRIPTION_MAX:
        description = description[:250] + "..."
    return description


def order_for_checkout(transaction: RazorpayTransaction) -> dict[str, Any]:
    """An unpaid order as Razorpay checkout needs it, from what was saved."""
    user, account = transaction.user, transaction.account
    lines = list(
        transaction.razorpaytransactionplayer_set.select_related(
            "player__user", "plan__type", "plan__season"
        )
    )
    form_response = transaction.formresponse_set.select_related("form").first()
    single = lines[0] if len(lines) == 1 and lines[0].plan else None
    return {
        "order_id": transaction.order_id,
        "amount": transaction.amount,
        "currency": transaction.currency,
        "receipt": "",
        "key": account.key_id if account else settings.RAZORPAY_KEY_ID,
        "name": account.name if account else settings.APP_NAME,
        "image": settings.LOGO_URL,
        "description": order_description(
            transaction.type,
            user.get_full_name(),
            _names([line.player for line in lines]),
            team_name=transaction.team.name if transaction.team else "",
            event_title=transaction.event.title if transaction.event else "",
            form_title=form_response.form.title if form_response else "",
            single_line=(
                (single.player.user.get_full_name(), single.plan.type.name, single.plan.season.name)
                if single and single.plan
                else None
            ),
        ),
        "prefill": {"name": user.get_full_name(), "email": user.email, "contact": user.phone},
    }


def order_lines(transaction: RazorpayTransaction, description: str) -> list[Row]:
    """What an unpaid order buys, in its receipt's rows. One row of the
    description instead whenever the rows don't add up to the order."""
    rows = _rows(transaction)
    if not rows or sum(row["amount"] for row in rows) != transaction.amount:
        return [row(description, [], transaction.amount)]
    return rows


def _rows(transaction: RazorpayTransaction) -> list[Row]:
    if transaction.type == Kinds.ANNUAL_SUBSCRIPTION:
        return rows_for_order(transaction)
    if transaction.type == Kinds.FORM_PAYMENT:
        response = transaction.formresponse_set.select_related("form").first()
        return [row(f"Form: {response.form.title}", [], transaction.amount)] if response else []
    event = transaction.event
    if event is None or "base_amount" not in transaction.notes:
        return []
    base = int(transaction.notes["base_amount"])
    late = int(transaction.notes.get("penalty_amount", 0))
    days = int(transaction.notes.get("days_late", 0))
    if transaction.type == Kinds.PLAYER_REGISTRATION:
        lines = transaction.razorpaytransactionplayer_set.select_related("player__user")
        people = sorted(
            person_label(
                line.player.user.first_name,
                line.player.user.last_name,
                line.player.user.username,
                line.player.iu_id,
            )
            for line in lines
        )
        item = "Player fee"
    else:
        people = [transaction.team.name] if transaction.team else []
        if transaction.type == Kinds.PARTIAL_TEAM_REGISTRATION:
            item = "Partial team fee"
        elif event.partial_team_fee and base == event.team_fee - event.partial_team_fee:
            item = "Rest of the team fee"
        else:
            item = "Team fee"
    rows = [row(f"{item}, {event.title}", people, base)]
    if late:
        rows.append(row(f"Late fee, {days} day{'' if days == 1 else 's'} late", people, late))
    return rows


def create_transaction(
    request: AuthenticatedHttpRequest,
    order: SubscriptionOrderSchema | PlayerRegistrationSchema | TeamRegistrationSchema,
) -> tuple[int, str | message_response | dict[str, Any]]:
    user = request.user
    ts = round(time.time())
    lines: list[tuple[Player, Quote]] = []
    # Where the money goes: a registration pays the event's account, if it
    # has one. Subscriptions are always ours.
    account: PaymentAccount | None = None
    per_player_penalty = 0
    player_names = ""
    roles: dict[int, str] = {}  # player-fee lines: the place each one pays for

    if isinstance(order, PlayerRegistrationSchema):
        players = Player.objects.filter(id__in=order.player_ids)
        player_ids = {p.id for p in players}
        if len(player_ids) != len(order.player_ids):
            missing_players = set(order.player_ids) - player_ids
            return 422, {
                "message": f"Some players couldn't be found in the DB: {sorted(missing_players)}"
            }

    if isinstance(order, SubscriptionOrderSchema):
        try:
            season, lines = build_subscription_order(order)
        except ValidationError as invalid:
            return 422, {"message": str(invalid)}
        start_date = season.start_date
        end_date = season.end_date
        event = None
        team = None
        # The amount always comes from the plans, never from the client.
        amount = sum(priced.amount for _, priced in lines)
        members = [player for player, _ in lines]
        player_names = _names(members)
        notes: dict[str, int | str] = {
            "user_id": user.id,
            "season_id": season.id,
            "player_ids": str([player.id for player in members]),
            "players": player_names,
            "iu_ids": ", ".join(player.iu_id or "new" for player in members),
        }
        first = members[0]
        receipt = (
            f"{first.iu_id or first.id}:{season.id}:{ts}"
            if len(members) == 1
            else f"group:{season.id}:{ts}"
        )

    elif isinstance(order, TeamRegistrationSchema):
        try:
            event = Event.objects.get(id=order.event_id)
            team = Team.objects.get(id=order.team_id)
        except Event.DoesNotExist:
            return 422, {"message": "Event does not exist!"}
        except Team.DoesNotExist:
            return 422, {"message": "Team does not exist!"}

        if request.user not in team.admins.all():
            return 401, {"message": "Only team admins can register a team to a tournament !"}

        try:
            tournament = Tournament.objects.get(event=event)
        except Tournament.DoesNotExist:
            return 400, {"message": "Tournament does not exist"}
        account = event.payment_account

        if order.partial:
            partial_end = (
                event.team_partial_registration_end_date or event.team_registration_end_date
            )
            if not is_today_in_between_dates(event.team_registration_start_date, partial_end):
                return 400, {"message": "Partial team registration has closed!"}
        elif not is_today_in_between_dates(
            event.team_registration_start_date, last_team_registration_day(event, team)
        ):
            return 400, {"message": "Team registration has closed, you can't register a team now!"}

        if event.series and team not in event.series.teams.all():
            return 400, {
                "message": "Team is not part of the series",
            }

        if event.max_num_teams and len(tournament.teams.all()) >= event.max_num_teams:
            return 400, {"message": "Tournament already has maximum registered teams!"}

        start_date = event.start_date
        end_date = event.end_date
        season = None

        if order.partial:
            amount = event.partial_team_fee
        elif team in tournament.partial_teams.all():
            amount = event.team_fee - event.partial_team_fee
        else:
            amount = event.team_fee

        days_late = 0
        penalty = 0
        if not order.partial:
            days_late, penalty = team_late_penalty(event, team)
        base_amount = amount
        amount += penalty
        if order.expected_amount is not None and order.expected_amount != amount:
            return 409, {"message": f"The team fee is now {rupees(amount)}. Quote it again."}

        notes = {
            "user_id": user.id,
            "team_id": team.id,
            "event_id": event.id,
            "base_amount": str(base_amount),
            "penalty_amount": str(penalty),
            "days_late": str(days_late),
        }
        receipt = f"team:{event.id}:{team.id}:{ts}"

    elif isinstance(order, PlayerRegistrationSchema):
        try:
            team = Team.objects.get(id=order.team_id)
            event = Event.objects.get(id=order.event_id)
            tournament = Tournament.objects.get(event=event)
        except (Event.DoesNotExist, Team.DoesNotExist, Tournament.DoesNotExist):
            return 400, {"message": "Team/Event/Tournament does not exist"}
        account = event.payment_account

        if not rostering_open(event, team):
            return 400, {"message": "Rostering has closed, you can't roster players now !"}

        if team not in tournament.teams.all():
            return 400, {"message": f"{team.name} is not registered for ${event.title} !"}

        if request.user not in team.admins.all():
            return 401, {"message": "Only team admins can roster players to the team"}

        if len(players) == 0:
            return 400, {"message": "No players selected !"}

        # Off a series, the role they were added to the roster in.
        roles = dict(
            RosterEntry.objects.filter(event=event, team=team, player__in=players).values_list(
                "player_id", "role"
            )
        )
        accepted: list[Player] = []  # playing players of this batch, who also take a spot
        for player in players:
            if event.series:
                roles[player.id] = series_role(event, team, player) or Role.DEFAULT
            roles.setdefault(player.id, Role.DEFAULT)
            is_playing = is_playing_role(roles[player.id])
            can_register, error = can_register_player_to_series_event(
                event=event, team=team, player=player, playing=is_playing, pending=accepted
            )
            if not can_register and error:
                return 400, error
            if is_playing:
                accepted.append(player)

            subscription_error = eligibility.check(player, event, is_playing=is_playing)
            if subscription_error is not None:
                return 400, subscription_error

            if Registration.objects.filter(event=event, player=player).exists():
                return 400, {
                    "message": f"Player - {unlogged(player.user.get_full_name())} already registered for this event in another team !"
                }

        start_date = event.start_date
        end_date = event.end_date
        season = None

        days_late, per_player_penalty = late_penalty(event, team)
        base_amount = sum(event.roster_fee(is_playing_role(roles[p.id])) for p in players)
        penalty = per_player_penalty * len(players)
        amount = base_amount + penalty

        player_names = ", ".join(sorted([player.user.get_full_name() for player in players]))
        if len(player_names) > razorpay.RAZORPAY_NOTES_MAX:
            player_names = player_names[:500] + "..."

        notes = {
            "user_id": user.id,
            "team_id": team.id,
            "event_id": event.id,
            "player_ids": str(player_ids),
            "players": player_names,
            "base_amount": str(base_amount),
            "penalty_amount": str(penalty),
            "days_late": str(days_late),
        }
        receipt = f"player:{event.id}:{team.id}:{ts}"

    if account is not None and not account.is_ready():
        # Never fall back to our account: the money would land in the wrong place.
        logger.error("Payment account %s can't take orders for event %s", account.slug, event)
        return 400, {"message": NOT_SET_UP}

    data = razorpay.create_order(amount, receipt=receipt, notes=notes, account=account)
    if data is None:
        return 502, "Failed to connect to Razorpay."

    data.update(
        {
            "start_date": start_date,
            "end_date": end_date,
            "user": user,
            "account": account,
            "notes": notes,
            # Subscription lines are written below, each with what it bought.
            "players": players if isinstance(order, PlayerRegistrationSchema) else [],
            "event": event,
            "season": season,
            "team": team,
            "type": (
                RazorpayTransaction.TransactionTypeChoices.PARTIAL_TEAM_REGISTRATION
                if isinstance(order, TeamRegistrationSchema) and order.partial
                else (
                    RazorpayTransaction.TransactionTypeChoices.TEAM_REGISTRATION
                    if isinstance(order, TeamRegistrationSchema)
                    else (
                        RazorpayTransaction.TransactionTypeChoices.PLAYER_REGISTRATION
                        if isinstance(order, PlayerRegistrationSchema)
                        else RazorpayTransaction.TransactionTypeChoices.ANNUAL_SUBSCRIPTION
                    )
                )
            ),
        }
    )
    with db_transaction.atomic():
        transaction = RazorpayTransaction.create_from_order_data(data)
        RazorpayTransactionPlayer.objects.bulk_create(
            RazorpayTransactionPlayer(
                transaction=transaction, player=player, plan=priced.plan, amount=priced.amount
            )
            for player, priced in lines
        )
    if isinstance(order, PlayerRegistrationSchema) and event is not None:
        # Each person's share, so one player can be refunded on their own.
        for player_id, role in roles.items():
            RazorpayTransactionPlayer.objects.filter(
                transaction=transaction, player_id=player_id
            ).update(amount=event.roster_fee(is_playing_role(role)) + per_player_penalty, role=role)

    description = order_description(
        transaction.type,
        user.get_full_name(),
        player_names,
        team_name=team.name if team is not None else "",
        event_title=event.title if event is not None else "",
        single_line=(
            (
                lines[0][0].user.get_full_name(),
                lines[0][1].plan.type.name,
                lines[0][1].plan.season.name,
            )
            if len(lines) == 1
            else None
        ),
    )
    data.update(
        {
            "name": account.name if account else settings.APP_NAME,
            "image": settings.LOGO_URL,
            "description": description,
            "prefill": {"name": user.get_full_name(), "email": user.email, "contact": user.phone},
        }
    )

    return 200, data


def apply_transaction(transaction: RazorpayTransaction, notify: bool = True) -> None:
    """Give the buyer what a captured payment bought.

    Every payment route ends here, so the one guard below is the only place
    that decides whether an order is settled enough to act on. A refunded
    order never is, however many times Razorpay reports it as captured.

    `notify` off skips the confirmation emails, for a bulk historical resync.
    """
    if transaction.status != RazorpayTransaction.TransactionStatusChoices.COMPLETED:
        return

    kinds = RazorpayTransaction.TransactionTypeChoices
    if transaction.type == kinds.ANNUAL_SUBSCRIPTION:
        fulfil(transaction, notify=notify)
    elif transaction.type == kinds.TEAM_REGISTRATION:
        update_transaction_team_registration(transaction)
    elif transaction.type == kinds.PLAYER_REGISTRATION:
        update_transaction_player_registrations(transaction)
    elif transaction.type == kinds.PARTIAL_TEAM_REGISTRATION:
        update_transaction_partial_team_registration(transaction)
    elif transaction.type == kinds.FORM_PAYMENT:
        # Lazy import to avoid a transaction <-> forms import cycle.
        from server.forms.utils import mark_form_response_paid

        mark_form_response_paid(transaction)


def update_transaction_team_registration(
    transaction: RazorpayTransaction,
) -> None:
    try:
        tournament = Tournament.objects.get(event=transaction.event)
    except Tournament.DoesNotExist:
        return

    team = transaction.team
    if team is None:
        return
    if tournament.teams.filter(pk=team.pk).exists():
        # Already in: a replayed order changes nothing, and a second full fee
        # (two admins paying at once) goes back.
        if _other_team_fee(transaction, Kinds.TEAM_REGISTRATION).exists():
            _refund_duplicate_team_fee(transaction)
        return
    # Priced as the whole fee, so placed before the partial landed: two admins
    # paying at once. The partial keeps the spot, and the rest is paid as
    # usual. The remainder is priced lower and moves the team in.
    if (
        transaction.event is not None
        and transaction.notes.get("base_amount") == str(transaction.event.team_fee)
        and tournament.partial_teams.filter(pk=team.pk).exists()
    ):
        _refund_duplicate_team_fee(transaction)
        return
    tournament.partial_teams.remove(team)
    tournament.teams.add(team)


def update_transaction_partial_team_registration(
    transaction: RazorpayTransaction,
) -> None:
    try:
        tournament = Tournament.objects.get(event=transaction.event)
    except Tournament.DoesNotExist:
        return

    team = transaction.team
    if team is None or transaction.event is None:
        return
    in_full = tournament.teams.filter(pk=team.pk).exists()
    if in_full or tournament.partial_teams.filter(pk=team.pk).exists():
        # The spot is held. Another partial fee, or a full fee paid outright
        # (not the remainder after this partial), means this one is extra.
        full_price = _other_team_fee(transaction, Kinds.TEAM_REGISTRATION).filter(
            notes__base_amount=str(transaction.event.team_fee)
        )
        if _other_team_fee(transaction, Kinds.PARTIAL_TEAM_REGISTRATION).exists() or (
            full_price.exists()
        ):
            _refund_duplicate_team_fee(transaction)
        return
    tournament.partial_teams.add(team)


def _other_team_fee(transaction: RazorpayTransaction, kind: str) -> QuerySet[RazorpayTransaction]:
    """Another paid team-fee order of this kind for the same team and event.

    One with any refund against it has already been dealt with, so it never
    makes the order it was refunded in favour of look like a duplicate.
    """
    return RazorpayTransaction.objects.filter(
        event=transaction.event,
        team=transaction.team,
        type=kind,
        status=RazorpayTransaction.TransactionStatusChoices.COMPLETED,
        refunds__isnull=True,
    ).exclude(pk=transaction.pk)


def _refund_duplicate_team_fee(transaction: RazorpayTransaction) -> None:
    # Lazy: refunds imports this module's models and client.
    from server.subscription.refunds import RefundRefused, refund_order

    try:
        refund_order(transaction, by=None, reason="Team fee already paid for this tournament.")
    except RefundRefused as refused:
        # Razorpay's refusal is kept as a failed refund on the order for staff.
        logger.error("Duplicate team fee %s not refunded: %s", transaction.order_id, refused)


def update_transaction_player_registrations(
    transaction: RazorpayTransaction,
) -> None:
    event = transaction.event
    team = transaction.team
    if event is None or team is None:
        return
    for line in RazorpayTransactionPlayer.objects.filter(transaction=transaction).select_related(
        "player"
    ):
        player = line.player
        if line.refunds.exclude(status=RazorpayRefund.Status.FAILED).exists():
            continue  # given back already: a replayed order doesn't roster them again
        elsewhere = Registration.objects.filter(event=event, player=player).exclude(team=team)
        if elsewhere.exists():
            move = RosterMove.objects.filter(event=event, player=player, from_team=team).first()
            keeper = kept_line(move) if move is not None else None
            if keeper is None:
                _refund_unrosterable(line)
            elif keeper != line:
                # Paid twice on the team staff moved them off: only the first payment went along
                _refund_unrosterable(line, f"Already paid for in order {keeper.transaction_id}.")
            continue
        if (other := _paid_in_another_order(line)) is not None:
            _refund_unrosterable(line, f"Already paid for in order {other}.")
            continue
        # The place the line paid for; older lines didn't record one.
        role: str = line.role or (event.series and series_role(event, team, player)) or Role.DEFAULT
        try:
            Registration.objects.get_or_create(
                event=event,
                team=team,
                player=player,
                defaults={"is_playing": is_playing_role(role), "role": role},
            )
        except IntegrityError:
            # Another team rostered them after the check above. The create ran
            # in its own savepoint, so carrying on with the rest is safe.
            _refund_unrosterable(line)
    RosterEntry.objects.filter(
        event=event, team=team, player__in=transaction.players.all()
    ).delete()


def _standing(lines: QuerySet[RazorpayTransactionPlayer]) -> QuerySet[RazorpayTransactionPlayer]:
    """The completed player-fee lines among `lines` that still stand. A refund made in
    the Razorpay dashboard names no line, but the sync flags the lines for review."""
    from server.subscription.refunds import unrefunded  # Lazy: refunds imports this module

    return unrefunded(
        lines.filter(
            needs_review=False,
            transaction__type=Kinds.PLAYER_REGISTRATION,
            transaction__status=RazorpayTransaction.TransactionStatusChoices.COMPLETED,
        )
    )


def standing_lines(
    event: Event, team_id: int, player_id: int
) -> QuerySet[RazorpayTransactionPlayer]:
    """The completed player-fee lines for this person on this team that still
    stand, earliest first: the first is the one that keeps their place."""
    return _standing(
        RazorpayTransactionPlayer.objects.filter(
            player_id=player_id, transaction__event=event, transaction__team_id=team_id
        )
    ).order_by("transaction__payment_date", "pk")


def kept_line(move: RosterMove) -> RazorpayTransactionPlayer | None:
    """The payment that went with a moved player: the one the move recorded while
    it stands, else the earliest standing one on the team they left."""
    # After two moves the stored line is on the team before the one they left
    stored = (
        _standing(RazorpayTransactionPlayer.objects.filter(pk=move.line_id)).first()
        if move.line_id
        else None
    )
    return stored or standing_lines(move.event, move.from_team_id, move.player_id).first()


def _paid_in_another_order(line: RazorpayTransactionPlayer) -> str | None:
    """The other paid order already rostering this person here, if there is one.

    Two admins can each pay for the same player. The order whose line still
    stands keeps them; a line refunded or flagged for review doesn't count,
    so replaying the order that kept them changes nothing.
    """
    transaction = line.transaction
    if not Registration.objects.filter(
        event=transaction.event, team=transaction.team, player=line.player
    ).exists():
        return None
    # Staff moved them here, so the payment that came along keeps the place
    move = RosterMove.objects.filter(
        event=transaction.event, player=line.player, to_team=transaction.team
    ).first()
    if move is not None and (keeper := kept_line(move)) is not None and keeper != line:
        return keeper.transaction_id
    other = (
        RazorpayTransactionPlayer.objects.filter(
            player=line.player,
            needs_review=False,
            refunds__isnull=True,
            transaction__event=transaction.event,
            transaction__team=transaction.team,
            transaction__type=Kinds.PLAYER_REGISTRATION,
            transaction__status=RazorpayTransaction.TransactionStatusChoices.COMPLETED,
        )
        .exclude(transaction=transaction)
        .first()
    )
    return other.transaction_id if other is not None else None


def _refund_unrosterable(
    line: RazorpayTransactionPlayer,
    note: str = "Rostered for another team before this payment completed.",
) -> None:
    """Someone paid for can't be rostered by this payment, so it goes back."""
    # Lazy: refunds imports this module's models and client.
    from server.subscription.refunds import RefundRefused, refund_line

    line.needs_review = True
    line.review_note = note
    line.save(update_fields=["needs_review", "review_note"])
    if not line.amount:
        return  # an order placed before per-line amounts: staff refund by hand
    # Refused: stays needs_review for staff; the refund record holds Razorpay's error.
    with contextlib.suppress(RefundRefused):
        refund_line(line, by=None, reason=line.review_note)


def list_transactions_by_type(
    user: User, payment_type: PaymentGateway, user_only: bool = True, only_invalid: bool = False
) -> QuerySet[Model]:
    transaction_classes: dict[
        PaymentGateway, type[ManualTransaction | RazorpayTransaction | PhonePeTransaction]
    ] = {
        PaymentGateway.MANUAL: ManualTransaction,
        PaymentGateway.RAZORPAY: RazorpayTransaction,
        PaymentGateway.PHONEPE: PhonePeTransaction,
    }
    Cls = transaction_classes[payment_type]  # noqa: N806
    order_by = (
        "-payment_date"
        if payment_type in {PaymentGateway.MANUAL, PaymentGateway.RAZORPAY}
        else "-transaction_date"
    )

    if not user_only and user.is_staff:
        # Only manual transactions have `validated`: only_invalid with another
        # gateway raises FieldError, as it always has.
        transactions = (
            Cls.objects.filter(validated=False)  # type: ignore[misc]
            if only_invalid
            else Cls.objects.all()
        )

    else:
        # Get ids of all associated players of a user (player + wards)
        ward_ids = set(wards_of(user).values_list("player_id", flat=True))
        player_id = set(Player.objects.filter(user=user).values_list("id", flat=True))
        player_ids = ward_ids.union(player_id)

        query = Q(user=user) | Q(players__in=player_ids)
        transactions = Cls.objects.filter(query)
        if only_invalid:
            transactions = transactions.filter(validated=False)  # type: ignore[misc]

    return (
        transactions.distinct()
        .order_by(order_by)
        .select_related("user", "event__series", "event__payment_account")
        .prefetch_related(
            "players__user", "event__series__teams", "event__series__seriesregistration_set"
        )
    )
