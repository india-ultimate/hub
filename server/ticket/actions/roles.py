"""Change a player's role on a team's roster for an event."""

import copy
from typing import Any

from django.db import transaction

from server.core.models import User
from server.series.models import Role
from server.ticket.actions.base import (
    Action,
    Change,
    Check,
    Field,
    FieldKind,
    Preview,
    RunResult,
    register,
)
from server.ticket.actions.roster import _lock, _registration
from server.ticket.actions.runner import ActionRefused
from server.ticket.models import Ticket
from server.tournament.models import Registration
from server.tournament.utils import change_role

# A role of Default is a plain player
ROLES = tuple((role.value, "Player" if role == Role.DEFAULT else str(role.label)) for role in Role)
NAMES = dict(ROLES)


def _yes(playing: bool) -> str:
    return "Yes" if playing else "No"


@register
class ChangeRole(Action):
    kind = "change_role"
    label = "Change a player's roster role"
    verb = "Change"
    description = (
        "Make a rostered player captain, spirit captain, coach, manager or a plain player."
    )
    fields = (
        Field("registration", FieldKind.REGISTRATION, "Registration"),
        Field("role", FieldKind.CHOICE, "New role", choices=ROLES),
    )
    permissions = ("server.change_registration",)
    guide_section = "spirit-captain"

    def resolve(self, params: dict[str, Any]) -> tuple[Registration, str]:
        return _registration(params["registration"]), params["role"]

    def may_request(self, asker: User, objs: Any) -> str | None:
        team = objs[0].team
        if team.admins.filter(pk=asker.pk).exists():
            return None
        return f"Only an admin of {team.name} can ask for this."

    def self_serve(self, asker: User, objs: Any) -> str | None:
        reg, role = objs
        # A team admin's roster edit meets the same rules, at any time
        if self.may_request(asker, objs) or self._try(reg, role)[1]:
            return None
        # As the role dropdown names it; no names: the agent repeats these steps
        shown = "None" if role == Role.DEFAULT else NAMES[role]
        return (
            f'Open {reg.event.title} and choose {reg.team.name}. On the "Roster" tab, press the '
            f'pencil beside the player, choose {shown} under "Role" and press "Edit registration".'
        )

    def _try(self, reg: Registration, role: str) -> tuple[Registration, list[Check]]:
        """`reg` as it would be after the change, unsaved, and what stops it."""
        if reg.role == role:
            name = reg.player.user.get_full_name()
            return reg, [Check("block", f"{name} is already {NAMES[role]}.")]
        after = copy.copy(reg)
        # The rules a team admin meets on the roster page. Whether they play stays,
        # so a paid player made coach keeps their place; on a series its role decides
        error = change_role(after, role, None)
        return after, [Check("block", error["message"])] if error else []

    def preview(self, objs: Any, options: dict[str, bool], ticket: Ticket) -> Preview:
        reg, role = objs
        name, team = reg.player.user.get_full_name(), reg.team.name
        after, checks = self._try(reg, role)
        changes = [Change("Role", NAMES[reg.role], NAMES[role])]
        if after.is_playing != reg.is_playing:
            changes.append(Change("Playing", _yes(reg.is_playing), _yes(after.is_playing)))
        return Preview(
            title=f"Make {name} {NAMES[role]} on {team}",
            changes=changes,
            money=["No money moves."],
            # A team admin changing a role emails no one, so neither does this
            emails=[],
            checks=checks,
            public_summary=f"{name} is now {NAMES[role]} on {team}.",
            generic_summary=f"a player's role on {team} changed.",
        )

    def run(self, objs: Any, options: dict[str, bool], staff: User, ticket: Ticket) -> RunResult:
        reg, role = objs
        with transaction.atomic():
            reg = _lock(reg, reg.team)
            after, checks = self._try(reg, role)
            if checks:
                raise ActionRefused(" ".join(c.text for c in checks))
            after.save(update_fields=["role", "is_playing"])
        line = f"{reg.player.user.get_full_name()} is now {NAMES[role]} on {reg.team.name}."
        return RunResult(lines=[line], changed=[after])
