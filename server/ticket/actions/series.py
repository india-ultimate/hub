"""Resend a series roster invitation, or take a player off a series roster."""

from typing import Any

from django.db import transaction
from django.utils.timezone import localdate

from server.core.models import Player, Team, User
from server.series.models import PLAYING_ROLES, Role, Series, SeriesRegistration, is_playing_role
from server.series.models import SeriesRosterInvitation as Invitation
from server.series.utils import (
    can_register_player_to_series_roster,
    invite_to_series,
    playing_registrations,
)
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

Objs = tuple[Series, Team, Player]
NO_SENDER = "Ask a team admin to resend it."
FIELDS = (
    Field("series", FieldKind.SERIES, "Series"),
    Field("team", FieldKind.TEAM, "Team"),
    Field("player", FieldKind.PLAYER, "Player"),
)


def _resolve(params: dict[str, Any]) -> Objs:
    series = Series.objects.filter(pk=params["series"]).first()
    if series is None:
        raise ActionInvalid("That series doesn't exist.")
    team = Team.objects.filter(pk=params["team"]).first()
    if team is None:
        raise ActionInvalid("That team doesn't exist.")
    player = Player.objects.filter(pk=params["player"]).select_related("user").first()
    if player is None:
        raise ActionInvalid("That player doesn't exist.")
    return series, team, player


def _may_request(asker: User, objs: Objs) -> str | None:
    team = objs[1]
    if team.admins.filter(pk=asker.pk).exists():
        return None
    return f"Only an admin of {team.name} can ask for this."


def _roster_row(objs: Objs) -> SeriesRegistration | None:
    series, team, player = objs
    return SeriesRegistration.objects.filter(series=series, team=team, player=player).first()


@register
class SeriesInvite(Action):
    kind = "series_invite"
    label = "Resend a series roster invitation"
    verb = "Invite"
    description = (
        "Revoke a player's pending invitation to a team's series roster and send a new one."
    )
    fields = FIELDS
    permissions = ("server.change_seriesrosterinvitation",)
    guide_section = "rosters-and-deadlines"

    def resolve(self, params: dict[str, Any]) -> Objs:
        return _resolve(params)

    def may_request(self, asker: User, objs: Any) -> str | None:
        return _may_request(asker, objs)

    def self_serve(self, asker: User, objs: Any) -> str | None:
        series, team, player = objs
        # The roster page's Revoke then Invite a player, which meet the same checks
        if (
            _may_request(asker, objs)
            or not series.teams.filter(pk=team.pk).exists()
            or self._blocks(objs, self._role(objs))
        ):
            return None
        return (
            f'Open {series.name} and press "Roster" next to {team.name}. If '
            f'{player.user.get_full_name()}\'s invitation is still pending, press "Revoke" on '
            'it, then use "Invite a player" to invite them again.'
        )

    def _sender(self, objs: Objs, ticket: Ticket) -> User | None:
        """Who it's sent as: whoever sent the last one, else the asker, while a team
        admin. The email shows their username, often an email, so never anyone else."""
        series, team, player = objs
        last = Invitation.objects.filter(series=series, team=team, to_player=player)
        for pk in (
            last.order_by("-pk").values_list("from_user", flat=True).first(),
            ticket.created_by_id,
        ):
            if pk is not None and (admin := team.admins.filter(pk=pk).first()) is not None:
                return admin
        return None

    def _role(self, objs: Objs) -> str:
        series, team, player = objs
        last = Invitation.objects.filter(series=series, team=team, to_player=player).order_by("-pk")
        return last.values_list("role", flat=True).first() or Role.DEFAULT

    def _blocks(self, objs: Objs, role: str) -> list[str]:
        series, team, player = objs
        name = player.user.get_full_name()
        if _roster_row(objs) is not None:
            return [f"{name} is already on {team.name}'s roster."]
        ok, error = can_register_player_to_series_roster(series, team, player, role)
        if not ok and error:
            return [error["message"]]
        if is_playing_role(role):
            # The pending invitation is revoked first, so it doesn't count
            others = Invitation.objects.filter(
                series=series, team=team, status=Invitation.Status.PENDING, role__in=PLAYING_ROLES
            ).exclude(to_player=player)
            taken = playing_registrations(series, team)
            if taken + others.count() + 1 > series.series_roster_max_players:
                full = f"{team.name}'s series roster is full: {taken} players and "
                return [full + f"{others.count()} invitations."]
        return []

    def preview(self, objs: Any, options: dict[str, bool], ticket: Ticket) -> Preview:
        series, team, player = objs
        name = player.user.get_full_name()
        last = (
            Invitation.objects.filter(series=series, team=team, to_player=player)
            .order_by("-pk")
            .first()
        )
        sender = self._sender(objs, ticket)
        checks = [Check("block", text) for text in self._blocks(objs, self._role(objs))]
        if sender is None:
            checks.append(Check("block", NO_SENDER))
        else:
            checks.append(
                Check("ok", f"Sent in the name of {sender.get_full_name()}", staff_only=True)
            )
        if last is None:
            before = "none"
        elif last.status == Invitation.Status.PENDING and last.expires_on < localdate():
            before = f"expired {last.expires_on:%-d %b %Y}"
        else:
            before = f"{last.status.lower()}, expires {last.expires_on:%-d %b %Y}"
        fresh = Invitation(series=series, team=team, to_player=player)  # for the default expiry
        return Preview(
            title=f"Invite {name} to {team.name}'s {series.name} roster",
            changes=[
                Change(
                    "Invitation", before, f"new invitation, expires {fresh.expires_on:%-d %b %Y}"
                )
            ],
            money=["No money moves"],
            emails=[recipient(player.user, "the player")],
            checks=checks,
            public_summary=f"{name} was invited to {team.name}'s {series.name} roster.",
            generic_summary=f"a player was invited to {team.name}'s series roster.",
        )

    def run(self, objs: Any, options: dict[str, bool], staff: User, ticket: Ticket) -> RunResult:
        series, team, player = objs
        sender = self._sender(objs, ticket)
        if sender is None:
            raise ActionRefused(NO_SENDER)
        role = self._role(objs)
        with transaction.atomic():
            if blocks := self._blocks(objs, role):
                raise ActionRefused(" ".join(blocks))
            Invitation.objects.filter(
                series=series, team=team, to_player=player, status=Invitation.Status.PENDING
            ).update(status=Invitation.Status.REVOKED)
            invitation, error = invite_to_series(
                series=series, team=team, player=player, role=role, by=sender
            )
            if invitation is None:
                raise ActionRefused((error or {}).get("message", "The invitation wasn't sent."))
        line = f"{player.user.get_full_name()} was invited to {team.name}'s {series.name} roster."
        return RunResult(lines=[line], changed=[invitation])


@register
class SeriesRemove(Action):
    kind = "series_remove"
    label = "Remove a player from a series roster"
    verb = "Remove"
    description = "Take a player off a team's series roster."
    fields = FIELDS
    permissions = ("server.delete_seriesregistration",)
    irreversible = True

    def resolve(self, params: dict[str, Any]) -> Objs:
        return _resolve(params)

    def may_request(self, asker: User, objs: Any) -> str | None:
        return _may_request(asker, objs)

    def _blocks(self, objs: Objs) -> list[str]:
        series, team, player = objs
        name = player.user.get_full_name()
        row = _roster_row(objs)
        if row is None:
            return [f"{name} isn't on {team.name}'s {series.name} roster."]
        # Deleting the row would cascade to these
        events = row.registration_set.select_related("event")
        return [
            f"{name} is on {r.event.title}'s roster. Remove them from it first." for r in events
        ]

    def preview(self, objs: Any, options: dict[str, bool], ticket: Ticket) -> Preview:
        series, team, player = objs
        name = player.user.get_full_name()
        return Preview(
            title=f"Remove {name} from {team.name}'s {series.name} roster",
            changes=[Change("Series roster", "on", "off")],
            money=["No money moves"],
            emails=(
                []
                if player.user_id == ticket.created_by_id
                else [recipient(player.user, "the player")]
            ),
            checks=[Check("block", text) for text in self._blocks(objs)],
            public_summary=f"{name} was removed from {team.name}'s {series.name} roster.",
            generic_summary=f"a player was removed from {team.name}'s series roster.",
        )

    def run(self, objs: Any, options: dict[str, bool], staff: User, ticket: Ticket) -> RunResult:
        series, team, player = objs
        with transaction.atomic():
            # Locked first, so no checkout adds a registration the delete would cascade to
            row = (
                SeriesRegistration.objects.select_for_update()
                .filter(series=series, team=team, player=player)
                .first()
            )
            if blocks := self._blocks(objs):
                raise ActionRefused(" ".join(blocks))
            if row is not None:  # always, once nothing blocks
                row.delete()
            if player.user_id != ticket.created_by_id:
                transaction.on_commit(lambda: _tell_removed(player, team, series), robust=True)
        line = f"{player.user.get_full_name()} was removed from {team.name}'s {series.name} roster."
        return RunResult(lines=[line], changed=[player])


def _tell_removed(player: Player, team: Team, series: Series) -> None:
    tell(
        [player.user],
        f"You're off {team.name}'s {series.name} roster",
        f"Hi {player.user.first_name or 'there'},\n\n"
        f"Hub removed you from {team.name}'s roster for {series.name}.\n\n"
        "If this is a surprise, contact your captain.\n",
    )
