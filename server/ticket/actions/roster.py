"""Give a paid place to another player, or move a paid player to another team."""

import html
from typing import Any

from django.db import transaction
from django.utils.html import strip_tags

from server.core.models import Player, Team, User
from server.registration.models import RosterEntry, RosterMove, RosterSwap
from server.registration.state import open_hold
from server.registration.swap import blocked, lost_payment, swap_check, swap_player
from server.registration.windows import rostering_open
from server.series.models import SeriesRegistration, is_playing_role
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
    clean_values,
    recipient,
    register,
)
from server.ticket.actions.runner import ActionRefused, tell
from server.ticket.models import Ticket
from server.tournament.models import Event, Registration, Tournament
from server.tournament.utils import can_register_player_to_series_event, series_role
from server.transaction.models import RazorpayTransactionPlayer
from server.transaction.utils import kept_line, standing_lines

PERMISSIONS = ("server.change_registration",)
OVER_LIMIT = Option("over_limit_ok", "Move even though it breaks the team's player limits", False)


def _registration(pk: int) -> Registration:
    reg = (
        Registration.objects.filter(pk=pk)
        .select_related("event__series", "team", "player__user")
        .first()
    )
    if reg is None:
        raise ActionInvalid("That registration doesn't exist.")
    return reg


CHANGED = "This registration changed after the card was checked. Check the card again."


def _lock(reg: Registration, *teams: Team) -> Registration:
    """Take withdraw_team's locks and the checkout's on `teams`, and re-read `reg`
    under them. Refused when another run saved it since it was read."""
    _lock_rosters(reg.event, *teams)
    return _reread(reg)


def _lock_rosters(event: Event, *teams: Team) -> None:
    # Withdraw's order (tournament, roster lines, registrations), so the two queue up
    # instead of deadlocking; a fully paid team has no roster lines to lock at all
    list(Tournament.objects.select_for_update().filter(event=event))
    list(RosterEntry.objects.select_for_update().filter(event=event, team__in=teams).order_by("pk"))


def _reread(reg: Registration) -> Registration:
    """`reg` locked and read afresh, after _lock_rosters. Refused when it changed."""
    now = Registration.objects.select_for_update().filter(pk=reg.pk)
    if not now.exists():
        raise ActionRefused("That registration doesn't exist.")
    if not now.filter(team=reg.team_id, player=reg.player_id).exists():
        raise ActionRefused(CHANGED)
    return _registration(reg.pk)


def payment_line(reg: Registration) -> RazorpayTransactionPlayer | None:
    """The earliest standing line that paid for `reg`'s place, following the
    place back through moves (to the team it was paid on) and swaps (to the payer)."""
    player_id, team_id, seen = reg.player_id, reg.team_id, set()
    while (player_id, team_id) not in seen:
        seen.add((player_id, team_id))
        line = (
            standing_lines(reg.event, team_id, player_id)
            .select_related("transaction__user")
            .first()
        )
        if line is not None:
            return line
        here = {"event": reg.event, "player_id": player_id}
        if move := RosterMove.objects.filter(**here, to_team_id=team_id).first():
            if (line := kept_line(move)) is not None:
                return line
            team_id = move.from_team_id
        elif swap := RosterSwap.objects.filter(
            event=reg.event, team_id=team_id, in_player_id=player_id
        ).first():
            player_id = swap.out_player_id
    return None


@register
class SwapPlace(Action):
    kind = "swap_place"
    label = "Give a paid place to another player"
    verb = "Swap"
    description = "Pass a paid player's place on a team to someone else. No money moves."
    fields = (
        Field("registration", FieldKind.REGISTRATION, "Registration"),
        Field("player", FieldKind.PLAYER, "Player coming in"),
    )
    options = (Option("swap_anyway", "Swap anyway", False),)
    permissions = PERMISSIONS
    guide_section = "rosters-and-deadlines"

    def resolve(self, params: dict[str, Any]) -> tuple[Registration, Player]:
        reg = _registration(params["registration"])
        player = Player.objects.filter(pk=params["player"]).select_related("user").first()
        if player is None:
            raise ActionInvalid("That player doesn't exist.")
        return reg, player

    def may_request(self, asker: User, objs: Any) -> str | None:
        team = objs[0].team
        if team.admins.filter(pk=asker.pk).exists():
            return None
        return f"Only an admin of {team.name} can ask for this."

    def self_serve(self, asker: User, objs: Any) -> str | None:
        reg, player = objs
        role = series_role(reg.event, reg.team, player) or reg.role
        how = self._swap_open(asker, reg, role)
        if how is None or blocked(reg, player) or swap_check(reg, player, asker):
            return None
        return how

    def self_serve_before_asking(self, asker: User, params: dict[str, Any]) -> str | None:
        reg = _registration(clean_values(self.fields[:1], params)["registration"])
        # Who comes in is the answer; if they can't, the asker writes back and gets asked
        return self._swap_open(asker, reg, reg.role)

    def _swap_open(self, asker: User, reg: Registration, role: str) -> str | None:
        """The swap steps while the asker's own swap is open for `reg` playing `role`."""
        # The team's own swap: open only while rostering is, and with no override. A free
        # place is rostered on adding, never left unpaid for the swap dialog to offer
        tournament = getattr(reg.event, "tournament", None)
        if (
            self.may_request(asker, (reg, None))
            # blocked()'s one check that doesn't need who comes in
            or (tournament is not None and tournament.use_uc_registrations)
            or not reg.event.roster_fee(is_playing_role(role))
            or not rostering_open(reg.event, reg.team)
        ):
            return None
        # No names: the agent repeats these steps
        return (
            f"On {reg.team.name}'s registration page for {reg.event.title}, add the incoming "
            'player with "+ Add people" if they aren\'t listed yet, then press "Swap a player" '
            "and swap out the player leaving for them."
        )

    def _stops(self, reg: Registration, player: Player, by: User, anyway: bool) -> list[Check]:
        if stop := blocked(reg, player):
            # Its admin link is for the admin page; the card shows the words
            return [Check("block", html.unescape(strip_tags(stop)), staff_only=True)]
        reason = swap_check(reg, player, by)
        if reason is None:
            return []
        if anyway:
            return [Check("warn", reason.text)]
        return [Check("block", f"{reason.text}. Tick Swap anyway to override.")]

    def preview(self, objs: Any, options: dict[str, bool], ticket: Ticket) -> Preview:
        reg, player = objs
        old, new, team = reg.player.user.get_full_name(), player.user.get_full_name(), reg.team.name
        # Judged as staff, who hold no checkout of their own
        checks = self._stops(reg, player, User(is_staff=True), options.get("swap_anyway", False))
        return Preview(
            title=f"Give {old}'s place on {team} to {new}",
            changes=[Change("Place", old, new)],
            money=["No money moves."],
            emails=[recipient(reg.player.user, "the player swapped out")],
            checks=checks,
            public_summary=f"{new} took {old}'s place on {team}.",
            generic_summary=f"a place on {team} passed to another player.",
        )

    def run(self, objs: Any, options: dict[str, bool], staff: User, ticket: Ticket) -> RunResult:
        reg, player = objs
        if stop := lost_payment(reg, player):  # asks Razorpay, so before the lock
            raise ActionRefused(stop)
        with transaction.atomic():
            reg = _lock(reg, reg.team)
            checks = self._stops(reg, player, staff, options.get("swap_anyway", False))
            if blocks := [c.text for c in checks if c.level == "block"]:
                raise ActionRefused(" ".join(blocks))
            old = reg.player.user.get_full_name()
            swap_player(reg, player, staff)
        new = player.user.get_full_name()
        return RunResult(lines=[f"{new} took {old}'s place on {reg.team.name}."], changed=[reg])


@register
class MovePlayer(Action):
    kind = "move_player"
    label = "Move a paid player to another team"
    verb = "Move"
    description = "Move a paid player to another team at the same event, keeping the payment."
    fields = (
        Field("registration", FieldKind.REGISTRATION, "Registration"),
        Field("team", FieldKind.TEAM, "Move to team"),
    )
    options = (OVER_LIMIT,)
    permissions = PERMISSIONS

    def resolve(self, params: dict[str, Any]) -> tuple[Registration, Team]:
        reg = _registration(params["registration"])
        team = Team.objects.filter(pk=params["team"]).first()
        if team is None:
            raise ActionInvalid("That team doesn't exist.")
        return reg, team

    def may_request(self, asker: User, objs: Any) -> str | None:
        reg, target = objs
        if Team.objects.filter(pk__in=[reg.team_id, target.pk], admins=asker).count() == len(
            {reg.team_id, target.pk}
        ):
            return None
        return "Only an admin of both teams can ask for this."

    def _checks(self, reg: Registration, target: Team, over_limit_ok: bool) -> list[Check]:
        event, name = reg.event, reg.player.user.get_full_name()
        blocks = []
        if payment_line(reg) is None:
            blocks.append("No payment found for this place.")
        if reg.team_id == target.pk:
            blocks.append(f"{name} is already on {target.name}.")
        tournament = Tournament.objects.filter(event=event).first()
        if tournament is not None and tournament.use_uc_registrations:
            blocks.append("This tournament's rosters come from Ultimate Central.")
        if not Tournament.objects.filter(event=event, teams=target).exists():
            blocks.append(f"{target.name} isn't registered for {event.title}.")
        on_series = series_role(event, target, reg.player) is not None
        if event.series and not on_series:
            blocks.append(f"{name} isn't on {target.name}'s series roster.")
        held = RosterEntry.objects.filter(event=event, team=target, player=reg.player)
        if any(open_hold(entry) for entry in held.select_related("held_by_order")):
            blocks.append(f"{name} is being paid for on {target.name}. Try again in 20 minutes.")
        checks = [Check("block", text) for text in blocks]
        if (on_series or not event.series) and reg.team_id != target.pk:
            # The caps checkout holds the target team to
            fits, error = can_register_player_to_series_event(
                event, target, reg.player, playing=reg.is_playing
            )
            if not fits and error is not None:
                if over_limit_ok:
                    checks.append(Check("warn", error["message"]))
                else:
                    text = f"{error['message']}. Tick {OVER_LIMIT.label} to override."
                    checks.append(Check("block", text))
        return checks

    def preview(self, objs: Any, options: dict[str, bool], ticket: Ticket) -> Preview:
        reg, target = objs
        name, source = reg.player.user.get_full_name(), reg.team.name
        line = payment_line(reg)
        money = "No money moves."
        if line is not None:
            money += f" The payment stays with {line.transaction.order_id}."
        return Preview(
            title=f"Move {name} from {source} to {target.name}",
            changes=[Change("Team", source, target.name)],
            money=[money],
            emails=(
                []
                if reg.player.user_id == ticket.created_by_id
                else [recipient(reg.player.user, "the player")]
            ),
            checks=self._checks(reg, target, options.get("over_limit_ok", False)),
            public_summary=f"{name} was moved from {source} to {target.name}.",
            generic_summary=f"a player was moved from {source} to {target.name}.",
        )

    def run(self, objs: Any, options: dict[str, bool], staff: User, ticket: Ticket) -> RunResult:
        reg, target = objs
        source = reg.team
        with transaction.atomic():
            reg = _lock(reg, source, target)
            checks = self._checks(reg, target, options.get("over_limit_ok", False))
            if blocks := [c.text for c in checks if c.level == "block"]:
                raise ActionRefused(" ".join(blocks))
            # Read before the team changes: it's found from the team it paid on
            paid = payment_line(reg)
            event, player = reg.event, reg.player
            if (role := series_role(event, target, player)) is not None:
                reg.role, reg.is_playing = role, is_playing_role(role)
            reg.team = target
            reg.series_registration = (
                SeriesRegistration.objects.filter(
                    series=event.series, team=target, player=player
                ).first()
                if event.series
                else None
            )
            reg.save(update_fields=["team", "series_registration", "role", "is_playing"])
            # The links move by hand, as in swap_player: the signals fire on create only
            pair = {"player_id": player.pk, "team_id": source.pk}
            if not (
                Registration.objects.filter(**pair).exists()
                or SeriesRegistration.objects.filter(**pair).exists()
            ):
                Player.teams.through.objects.filter(**pair).delete()
            player.teams.add(target)
            RosterEntry.objects.filter(event=event, team=target, player=player).delete()
            RosterMove.objects.create(
                event=event, player=player, from_team=source, to_team=target, by=staff, line=paid
            )
            if player.user_id != ticket.created_by_id:
                transaction.on_commit(lambda: _tell_moved(player, source, target, reg), robust=True)
        line = f"{player.user.get_full_name()} was moved from {source.name} to {target.name}."
        return RunResult(lines=[line], changed=[reg])


def _tell_moved(player: Player, source: Team, target: Team, reg: Registration) -> None:
    tell(
        [player.user],
        f"You're now on {target.name}'s roster for {reg.event.title}",
        f"Hi {player.user.first_name or 'there'},\n\n"
        f"Hub moved you from {source.name} to {target.name} for {reg.event.title}. "
        "Your payment stays as it is, so there's nothing more to pay.\n\n"
        "If this is a surprise, contact your captain.\n",
    )
