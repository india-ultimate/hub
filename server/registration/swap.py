"""Ops give a paid place to another player, after the team's own swap has closed.

The row stays, so its admin history and the order that paid for it stay with
the place; the RosterSwap says who it passed to, as a team's swap does.
"""

from django.db import transaction as db_transaction
from django.urls import reverse
from django.utils.html import format_html

from server.core.models import Player, User
from server.middleware import unlogged
from server.registration.api import settle_if_paid, tell_swapped_out
from server.registration.models import RosterEntry, RosterSwap
from server.registration.state import Reason, build_context, open_hold, preview_swap
from server.registration.windows import last_rostering_day
from server.series.models import SeriesRegistration, is_playing_role
from server.tournament.models import Registration
from server.tournament.utils import series_role
from server.transaction.models import RazorpayTransaction
from server.utils import today


def blocked(reg: Registration, player: Player) -> str | None:
    """What no override gets past."""
    if player.pk == reg.player_id:
        return "That's who this place is already for."
    tournament = getattr(reg.event, "tournament", None)
    if tournament is not None and tournament.use_uc_registrations:
        return "This tournament's rosters come from Ultimate Central."
    theirs = (
        Registration.objects.filter(event=reg.event, player=player)
        .exclude(pk=reg.pk)
        .select_related("team")
        .first()
    )
    if theirs is not None:
        # Deleting a paid place loses its payment trail, so the way out is a swap there.
        return format_html(
            "{} is already registered for this event on {} "
            '(<a href="{}">registration #{}</a>). A player can be on only one team per '
            "event. Open that registration and swap someone else into it, or delete it "
            "if nobody paid for it, then swap here.",
            player.user.get_full_name(),
            theirs.team.name,
            reverse("admin:server_registration_change", args=[theirs.pk]),
            theirs.pk,
        )
    hold = _hold(reg, player)
    if hold is not None and open_hold(hold) is not None:
        return (
            f"{unlogged(player.user.get_full_name())} is being paid for. Try again in 20 minutes."
        )
    return None


def lost_payment(reg: Registration, player: Player) -> str | None:
    """Settle a checkout for them that Razorpay took money for, its callback and
    webhook lost, so they aren't swapped in too and charged twice.

    It asks Razorpay, so call it before taking the checkout lock.
    """
    hold = _hold(reg, player)
    order = hold.held_by_order if hold is not None else None
    if (
        order is not None
        and order.status not in (*RazorpayTransaction.SETTLED, "failed")
        and settle_if_paid(order)
    ):
        return "Their earlier payment went through; they're rostered now."
    return None


def _hold(reg: Registration, player: Player) -> RosterEntry | None:
    return (
        RosterEntry.objects.filter(
            event=reg.event, team=reg.team, player=player, held_by_order__isnull=False
        )
        .select_related("held_by_order")
        .first()
    )


def _role(reg: Registration, player: Player) -> str:
    return series_role(reg.event, reg.team, player) or reg.role


def swap_check(reg: Registration, player: Player, by: User) -> Reason | None:
    """The team swap's checks, judged as on the last day of rostering."""
    event, team = reg.event, reg.team
    day = min(today(), last_rostering_day(event, team))
    ctx = build_context(event, team, by, today=day, extra_player_ids=[player.pk])
    role = _role(reg, player)
    ctx.entries.append(RosterEntry(event=event, team=team, player=player, role=role))
    ctx.entry_roles[player.pk] = role
    reason = preview_swap(ctx, reg.player_id, player.pk)
    return None if reason.kind == "ready" else reason


def swap_player(reg: Registration, player: Player, by: User) -> Registration:
    event, team, old, old_role = reg.event, reg.team, reg.player, reg.role
    with db_transaction.atomic():
        # The checkout's lock: a swap and a payment for this team never interleave.
        list(RosterEntry.objects.select_for_update().filter(event=event, team=team).order_by("pk"))
        if (role := series_role(event, team, player)) is not None:
            reg.role, reg.is_playing = role, is_playing_role(role)
        reg.player = player
        reg.points = None
        reg.series_registration = (
            SeriesRegistration.objects.filter(series=event.series, team=team, player=player).first()
            if event.series
            else None
        )
        reg.save(update_fields=["player", "points", "series_registration", "role", "is_playing"])
        pair = {"player_id": old.pk, "team_id": team.pk}
        if not (
            Registration.objects.filter(**pair).exists()
            or SeriesRegistration.objects.filter(**pair).exists()
        ):
            Player.teams.through.objects.filter(**pair).delete()
        player.teams.add(team)
        RosterEntry.objects.filter(event=event, team=team, player=player).delete()
        RosterEntry.objects.get_or_create(
            event=event, team=team, player=old, defaults={"added_by": by, "role": old_role}
        )
        RosterSwap.objects.create(event=event, team=team, out_player=old, in_player=player, by=by)
        db_transaction.on_commit(lambda: tell_swapped_out(old, team, event, by))
    return reg
