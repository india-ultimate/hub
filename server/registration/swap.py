"""Ops give a paid place to another player, after the team's own swap has closed.

The row stays, so its admin history and the order that paid for it stay with
the place; the RosterSwap says who it passed to, as a team's swap does.
"""

from django.db import transaction as db_transaction

from server.core.models import Player, User
from server.registration.api import _tell_swapped_out
from server.registration.models import RosterEntry, RosterSwap
from server.registration.state import Reason, build_context, preview_swap
from server.series.models import SeriesRegistration
from server.tournament.models import Registration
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
        return (
            f"{player.user.get_full_name()} already has a registration for this event, "
            f"on {theirs.team.name} (#{theirs.pk}). Delete that one first, then swap."
        )
    return None


def swap_check(reg: Registration, player: Player, by: User) -> Reason | None:
    """The team swap's checks, judged as on the last day of rostering."""
    event, team = reg.event, reg.team
    day = min(today(), event.last_rostering_day())
    ctx = build_context(event, team, by, today=day, extra_player_ids=[player.pk])
    ctx.entries.append(RosterEntry(event=event, team=team, player=player, role=reg.role))
    ctx.entry_roles[player.pk] = reg.role
    reason = preview_swap(ctx, reg.player_id, player.pk)
    return None if reason.kind == "ready" else reason


def swap_player(reg: Registration, player: Player, by: User) -> Registration:
    event, team, old = reg.event, reg.team, reg.player
    with db_transaction.atomic():
        # The checkout's lock: a swap and a payment for this team never interleave.
        list(RosterEntry.objects.select_for_update().filter(event=event, team=team))
        reg.player = player
        reg.points = None
        reg.series_registration = (
            SeriesRegistration.objects.filter(series=event.series, team=team, player=player).first()
            if event.series
            else None
        )
        reg.save(update_fields=["player", "points", "series_registration"])
        pair = {"player_id": old.pk, "team_id": team.pk}
        if not (
            Registration.objects.filter(**pair).exists()
            or SeriesRegistration.objects.filter(**pair).exists()
        ):
            Player.teams.through.objects.filter(**pair).delete()
        player.teams.add(team)
        RosterEntry.objects.filter(event=event, team=team, player=player).delete()
        RosterEntry.objects.get_or_create(
            event=event, team=team, player=old, defaults={"added_by": by, "role": reg.role}
        )
        RosterSwap.objects.create(event=event, team=team, out_player=old, in_player=player, by=by)
        db_transaction.on_commit(lambda: _tell_swapped_out(old, team, event, by))
    return reg
