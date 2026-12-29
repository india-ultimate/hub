"""Withdraw a team from a tournament, or change who admins a team. A withdrawal's
refunds go out after its data change has committed, as in money.py."""

import logging
from functools import partial
from typing import Any

from django.db import transaction as db_transaction
from django.db.models import QuerySet

from server.core.models import Player, Team, User
from server.receipts.money import rupees
from server.registration.models import RosterEntry, RosterMove
from server.registration.state import open_hold
from server.subscription.refunds import refund_order, refunded_total, unrefunded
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
from server.ticket.actions.money import REFUND_PERMISSIONS, _lines, _refund_emails, _send
from server.ticket.actions.runner import ActionRefused, tell
from server.ticket.models import Ticket
from server.tournament.models import Event, Registration, Tournament
from server.transaction.models import RazorpayTransaction, RazorpayTransactionPlayer
from server.utils import is_today_in_between_dates

Kinds = RazorpayTransaction.TransactionTypeChoices
TEAM_FEES = (Kinds.TEAM_REGISTRATION, Kinds.PARTIAL_TEAM_REGISTRATION)
logger = logging.getLogger(__name__)


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _orders(event: Event, team: Team, kinds: tuple[str, ...]) -> list[RazorpayTransaction]:
    """The team's paid orders of `kinds` at `event` with money left to give back."""
    paid = RazorpayTransaction.objects.filter(
        event=event,
        team=team,
        type__in=kinds,
        status=RazorpayTransaction.TransactionStatusChoices.COMPLETED,
    ).order_by("payment_date")
    return [order for order in paid if order.amount > refunded_total(order)]


def _name(user: User) -> str:
    return user.get_full_name() or "Unnamed account"  # never the username, often an email


def _admin_names(admins: QuerySet[User] | list[User]) -> str:
    return ", ".join(sorted(_name(user) for user in admins))


@register
class WithdrawTeam(Action):
    kind = "withdraw_team"
    label = "Withdraw a team from a tournament"
    verb = "Withdraw"
    description = (
        "Take a team out of a tournament, removing its roster, and refund its team fee "
        "and, if chosen, its player fees."
    )
    fields = (Field("event", FieldKind.EVENT, "Event"), Field("team", FieldKind.TEAM, "Team"))
    options = (
        Option("refund_team_fee", "Refund the team fee", True),
        Option("refund_player_fees", "Refund the player fees", False),
    )
    permissions = ("server.change_tournament", "server.delete_registration")
    option_permissions = {
        "refund_team_fee": REFUND_PERMISSIONS,
        "refund_player_fees": REFUND_PERMISSIONS,
    }
    irreversible = True
    guide_section = "tournament-registration"

    def resolve(self, params: dict[str, Any]) -> tuple[Tournament, Team]:
        tournament = (
            Tournament.objects.filter(event_id=params["event"]).select_related("event").first()
        )
        if tournament is None:
            raise ActionInvalid("That event doesn't exist or has no tournament.")
        team = Team.objects.filter(pk=params["team"]).first()
        if team is None:
            raise ActionInvalid("That team doesn't exist.")
        return tournament, team

    def may_request(self, asker: User, objs: Any) -> str | None:
        team = objs[1]
        if team.admins.filter(pk=asker.pk).exists():
            return None
        return f"Only an admin of {team.name} can ask for this."

    def self_serve(self, asker: User, objs: Any) -> str | None:
        tournament, team = objs
        event = tournament.event
        # Hub's "Withdraw team" is for free tournaments still taking teams, and leaves
        # the roster behind, so it's the same change only with nobody on it
        if (
            self.may_request(asker, objs)
            or event.team_fee
            or not tournament.teams.filter(pk=team.pk).exists()
            or not is_today_in_between_dates(
                event.team_registration_start_date, event.last_team_registration_day()
            )
            or self._blocks(tournament, team)
            or Registration.objects.filter(event=event, team=team).exists()
            or RosterEntry.objects.filter(event=event, team=team).exists()
        ):
            return None
        return (
            f'Open {event.title}, choose "Register your team" and press "Withdraw team" next '
            f"to {team.name}."
        )

    def _blocks(self, tournament: Tournament, team: Team) -> list[str]:
        event = tournament.event
        blocks = []
        if tournament.status in (Tournament.Status.LIVE, Tournament.Status.COMPLETED):
            blocks.append(f"{event.title} is {tournament.get_status_display().lower()}.")
        if not (
            tournament.teams.filter(pk=team.pk).exists()
            or tournament.partial_teams.filter(pk=team.pk).exists()
        ):
            blocks.append(f"{team.name} isn't registered for {event.title}.")
        entries = RosterEntry.objects.filter(event=event, team=team, held_by_order__isnull=False)
        # A checkout that completes after the withdrawal would roster its players again
        if any(open_hold(entry) for entry in entries.select_related("held_by_order")):
            blocks.append(
                f"A payment for {team.name}'s players is in progress. Try again in 20 minutes."
            )
        return blocks

    def _player_fee_stop(self, event: Event, team: Team, orders: list[RazorpayTransaction]) -> str:
        if not orders:
            return "No player fees to refund."
        lines = unrefunded(RazorpayTransactionPlayer.objects.filter(transaction__in=orders))
        payers = lines.values("player")
        if Registration.objects.filter(event=event, player__in=payers).exclude(team=team).exists():
            return (
                "Some players paid for here now play on another team. "
                "Refund the others one by one."
            )
        return ""

    def preview(self, objs: Any, options: dict[str, bool], ticket: Ticket) -> Preview:
        tournament, team = objs
        event = tournament.event
        regs = Registration.objects.filter(event=event, team=team).count()
        entries = RosterEntry.objects.filter(event=event, team=team).count()
        partial = not tournament.teams.filter(pk=team.pk).exists() and (
            tournament.partial_teams.filter(pk=team.pk).exists()
        )
        changes = [
            Change("Teams", "partially registered" if partial else "registered", "withdrawn"),
            Change("Players", _plural(regs, "registration"), "removed"),
        ]
        if entries:
            changes.append(Change("Unpaid roster lines", str(entries), "removed"))

        team_orders = _orders(event, team, TEAM_FEES)
        player_orders = _orders(event, team, (Kinds.PLAYER_REGISTRATION,))
        disabled = {}
        if not team_orders:
            disabled["refund_team_fee"] = "No team fee to refund."
        if stop := self._player_fee_stop(event, team, player_orders):
            disabled["refund_player_fees"] = stop
        refunding = [
            (order, what)
            for key, orders, what in (
                ("refund_team_fee", team_orders, "team fee"),
                ("refund_player_fees", player_orders, "player fees"),
            )
            if options.get(key) and key not in disabled
            for order in orders
        ]
        money = [
            f"Refund {rupees(order.amount - refunded_total(order))} {what} from {order.pk}"
            for order, what in refunding
        ]
        notes = {text for order, _ in refunding for text in _refund_emails(order)}
        checks = [Check("block", text) for text in self._blocks(tournament, team)]
        moved_in = RosterMove.objects.filter(
            event=event,
            to_team=team,
            player__in=Registration.objects.filter(event=event, team=team).values("player"),
        )
        if options.get("refund_player_fees") and moved_in.exists():
            # Their payment stays on the order of the team they came from
            text = "Some players here were paid for on another team. Refund them one by one."
            checks.append(Check("warn", text))
        admins = [recipient(admin, "team admin") for admin in _told(team, ticket)]
        summary = f"{team.name} was withdrawn from {event.title}."
        return Preview(
            title=f"Withdraw {team.name} from {event.title}",
            changes=changes,
            money=money or ["No refund"],
            emails=[*admins, *sorted(notes)],
            checks=checks,
            public_summary=summary,
            generic_summary=summary,
            disabled_options=disabled,
        )

    def run(self, objs: Any, options: dict[str, bool], staff: User, ticket: Ticket) -> RunResult:
        tournament, team = objs
        event = tournament.event
        with db_transaction.atomic():
            tournament = (
                Tournament.objects.select_for_update().select_related("event").get(pk=tournament.pk)
            )
            # The checkout's lock, so no payment rosters a player into the team meanwhile
            list(
                RosterEntry.objects.select_for_update()
                .filter(event=event, team=team)
                .order_by("pk")
            )
            # move_player and swap_place lock the tournament first, so they wait for this
            list(Registration.objects.select_for_update().filter(event=event, team=team))
            if blocks := self._blocks(tournament, team):
                raise ActionRefused(" ".join(blocks))
            if options.get("refund_player_fees") and (
                stop := self._player_fee_stop(
                    event, team, _orders(event, team, (Kinds.PLAYER_REGISTRATION,))
                )
            ):
                raise ActionRefused(stop)
            moved_in = _moved_in(event, team) if options.get("refund_player_fees") else []
            regs, _ = Registration.objects.filter(event=event, team=team).delete()
            entries, _ = RosterEntry.objects.filter(event=event, team=team).delete()
            tournament.teams.remove(team)
            tournament.partial_teams.remove(team)
            told = _told(team, ticket)
        removed = f"{_plural(regs, 'registration')} and {_plural(entries, 'unpaid roster line')}"
        were = "was" if regs + entries == 1 else "were"
        lines = [f"{team.name} was withdrawn from {event.title}.", f"{removed} {were} removed."]
        lines += [
            f"{name} moved in from another team, so their fee wasn't refunded here."
            for name in moved_in
        ]
        errors = []
        failed = set()
        reason = f"Ticket #{ticket.id}"
        for key, kinds in (
            ("refund_team_fee", TEAM_FEES),
            ("refund_player_fees", (Kinds.PLAYER_REGISTRATION,)),
        ):
            for order in _orders(event, team, kinds) if options.get(key) else []:
                refunds, failure = _send(partial(refund_order, order, staff, reason), order)
                more, error = _lines(refunds, failure)
                lines += more
                if error:
                    errors.append(error)
                    failed.add(key)
        # After the refunds, so it says what actually went back. It ran, so a failed
        # email must not raise: staff would see it unrun and could refund twice
        try:
            _tell_withdrawn(told, team, event, options, failed, bool(moved_in))
        except Exception:
            logger.exception("Couldn't email %s's admins about the withdrawal", team.pk)
        return RunResult(lines=lines, changed=[tournament, team], error=" ".join(errors))


def _moved_in(event: Event, team: Team) -> list[str]:
    """The names of players here staff moved in: their fee stays with the old team's order."""
    players = Player.objects.filter(
        roster_moves__event=event,
        roster_moves__to_team=team,
        registration__event=event,
        registration__team=team,
    ).select_related("user")
    return sorted({player.user.get_full_name() for player in players})


def _told(team: Team, ticket: Ticket) -> list[User]:
    """The team's admins to email: the asker follows the ticket instead."""
    return list(team.admins.exclude(pk=ticket.created_by_id))


def _tell_withdrawn(
    admins: list[User],
    team: Team,
    event: Event,
    options: dict[str, bool],
    failed: set[str],
    moved_in: bool,
) -> None:
    said = []
    if options.get("refund_team_fee"):
        said.append(
            "The team fee refund didn't go through yet; staff will follow up."
            if "refund_team_fee" in failed
            else "The team fee goes back to whoever paid it."
        )
    if options.get("refund_player_fees"):
        if "refund_player_fees" in failed:
            said.append("Some player fee refunds didn't go through yet; staff will follow up.")
        elif moved_in:
            said.append(
                "The player fees go back to whoever paid them, except for players who moved "
                "in from another team."
            )
        else:
            said.append("The player fees go back to whoever paid them.")
    refunds = " ".join(said) or "No fees were refunded."
    tell(
        admins,
        f"{team.name} was withdrawn from {event.title}",
        f"Hi,\n\nHub staff withdrew {team.name} from {event.title} after a support ticket. "
        f"The team's roster for the event was removed with it. {refunds}\n\n"
        "If this is a surprise, talk to your team's other admins.\n",
    )


@register
class TeamAdmins(Action):
    kind = "team_admins"
    label = "Change a team's admins"
    verb = "Change admins"
    description = "Make someone an admin of a team, or remove one of its admins."
    fields = (
        Field("team", FieldKind.TEAM, "Team"),
        Field("add", FieldKind.PLAYER, "Make admin", required=False),
        Field("remove", FieldKind.PLAYER, "Remove as admin", required=False),
    )
    permissions = ("server.change_team",)
    guide_section = "team-admins"

    def resolve(self, params: dict[str, Any]) -> tuple[Team, User | None, User | None]:
        team = Team.objects.filter(pk=params["team"]).first()
        if team is None:
            raise ActionInvalid("That team doesn't exist.")
        if "add" not in params and "remove" not in params:
            raise ActionInvalid("Pick someone to make admin or remove as admin.")
        people: list[User | None] = []
        for key in ("add", "remove"):
            if key not in params:
                people.append(None)
                continue
            player = Player.objects.filter(pk=params[key]).select_related("user").first()
            if player is None:
                raise ActionInvalid("That player doesn't exist.")
            people.append(player.user)
        return team, people[0], people[1]

    def may_request(self, asker: User, objs: Any) -> str | None:
        team, add, remove = objs
        self_add = add is not None and add.pk == asker.pk and remove in (None, asker)
        if self_add or team.admins.filter(pk=asker.pk).exists():
            return None
        return f"Only an admin of {team.name}, or the person being made admin, can ask for this."

    def self_serve(self, asker: User, objs: Any) -> str | None:
        team, add, remove = objs
        # Hub's team form: admins only, and never removing yourself
        if not team.admins.filter(pk=asker.pk).exists() or (remove and remove.pk == asker.pk):
            return None
        if any(check.level == "block" for check in self._checks(team, add, remove, asker.pk)[0]):
            return None
        steps = [
            step
            for step, user in (("add the new admin", add), ("remove the admin leaving", remove))
            if user
        ]
        return self._steps(team, " and ".join(steps))

    def self_serve_before_asking(self, asker: User, params: dict[str, Any]) -> str | None:
        team = Team.objects.filter(pk=clean_values(self.fields[:1], params)["team"]).first()
        # Who to add is the answer; an admin adds anyone on the team form. Not with a
        # removal: it may be themselves, which the form refuses
        if team is None or params.get("remove") or not team.admins.filter(pk=asker.pk).exists():
            return None
        return self._steps(team, "add the new admin")

    def _steps(self, team: Team, what: str) -> str:
        # No names: the agent repeats these steps
        return (
            f'Open {team.name}\'s page and press "Edit details". Under "Select the admins", '
            f'{what}, then press "Update".'
        )

    def _checks(
        self, team: Team, add: User | None, remove: User | None, asker_id: int | None
    ) -> tuple[list[Check], list[User]]:
        """The checks, and the admins after the change."""
        admins = list(team.admins.all())
        ids = {user.pk for user in admins}
        checks = []
        if add is not None and add.pk in ids:
            checks.append(Check("block", f"{_name(add)} is already an admin of {team.name}."))
        if remove is not None and remove.pk not in ids:
            checks.append(Check("block", f"{_name(remove)} isn't an admin of {team.name}."))
        after = [user for user in admins if remove is None or user.pk != remove.pk]
        if add is not None and add.pk not in ids:
            after.append(add)
        if not after:
            checks.append(Check("block", f"This would leave {team.name} with no admin."))
        if asker_id not in ids:
            checks.append(
                Check(
                    "warn",
                    "The asker is not an admin of this team. Check with a current admin first.",
                    staff_only=True,
                )
            )
        return checks, after

    def preview(self, objs: Any, options: dict[str, bool], ticket: Ticket) -> Preview:
        team, add, remove = objs
        checks, after = self._checks(team, add, remove, ticket.created_by_id)
        parts = []
        if add is not None:
            parts.append(f"make {_name(add)} an admin of {team.name}")
        if remove is not None:
            parts.append(f"remove {_name(remove)} as an admin of {team.name}")
        title = " and ".join(parts)
        return Preview(
            title=title[0].upper() + title[1:],
            changes=[Change("Admins", _admin_names(team.admins.all()), _admin_names(after))],
            money=["No money moves."],
            emails=[
                recipient(user, role)
                for user, role in ((add, "made admin"), (remove, "removed as admin"))
                if user is not None and user.pk != ticket.created_by_id
            ],
            checks=checks,
            public_summary=f"{team.name}'s admins are now {_admin_names(after)}.",
            generic_summary=f"{team.name}'s admins were changed.",
        )

    def run(self, objs: Any, options: dict[str, bool], staff: User, ticket: Ticket) -> RunResult:
        team, add, remove = objs
        with db_transaction.atomic():
            team = Team.objects.select_for_update().get(pk=team.pk)  # one admin change at a time
            checks, _ = self._checks(team, add, remove, ticket.created_by_id)
            if blocks := [c.text for c in checks if c.level == "block"]:
                raise ActionRefused(" ".join(blocks))
            lines = []
            if add is not None:
                team.admins.add(add)
                lines.append(f"{_name(add)} is now an admin of {team.name}.")
            if remove is not None:
                team.admins.remove(remove)
                lines.append(f"{_name(remove)} is no longer an admin of {team.name}.")
            db_transaction.on_commit(lambda: _tell_admins(team, add, remove, ticket), robust=True)
        return RunResult(lines=lines, changed=[team])


def _tell_admins(team: Team, add: User | None, remove: User | None, ticket: Ticket) -> None:
    for user, subject, did in (
        (add, f"You're now an admin of {team.name}", f"made you an admin of {team.name}"),
        (
            remove,
            f"You're no longer an admin of {team.name}",
            f"removed you as an admin of {team.name}",
        ),
    ):
        if user is not None and user.pk != ticket.created_by_id:
            tell(
                [user],
                subject,
                f"Hi {user.first_name or 'there'},\n\n"
                f"Hub staff {did} after a support ticket.\n\n"
                "If this is a surprise, talk to the team's other admins.\n",
            )
