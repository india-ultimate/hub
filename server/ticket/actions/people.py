"""Fix a player's profile, or change a minor's guardian."""

import copy
import datetime
from typing import Any

from django.core.exceptions import ValidationError
from django.db import models

from server.core.accounts import find_login_user
from server.core.models import Guardianship, Player, User
from server.guardians.access import is_guardian_of, may_manage_guardian
from server.guardians.service import GuardianRefused, guardian_problem, set_guardian
from server.registration.models import RosterEntry
from server.series.models import SeriesRegistration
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
from server.ticket.actions.runner import ActionRefused
from server.ticket.models import Ticket, TicketQuestion
from server.tournament.models import Registration
from server.utils import today

PROFILE_FIELDS = (
    ("first_name", "First name"),
    ("last_name", "Last name"),
    ("date_of_birth", "Date of birth"),
    ("city", "City"),
    ("educational_institution", "College"),
    ("gender", "Gender"),
)
USER_FIELDS = {"first_name", "last_name"}


def _player(pk: int) -> Player:
    found = Player.objects.filter(pk=pk).select_related("user").first()
    if found is None:
        raise ActionInvalid("That player doesn't exist.")
    return found


def _set(player: Player, field: str, value: str) -> models.Model:
    """The row holding `field`, set to `value` and validated. Raises ValidationError."""
    row: models.Model = player.user if field in USER_FIELDS else player
    setattr(row, field, value)
    # Only this field: old rows missing others (imported players) must not block a fix
    row.full_clean(exclude=[f.name for f in row._meta.fields if f.name != field])
    return row


def _rosters(player: Player) -> list[str]:
    """Current and upcoming rosters the player is on, as "Event (Team)"."""
    live = {"event__end_date__gte": today()}
    found = [
        f"{r.event.title} ({r.team.name})"
        for r in Registration.objects.filter(player=player, **live).select_related("event", "team")
    ]
    found += [
        f"{r.event.title} ({r.team.name})"
        for r in RosterEntry.objects.filter(player=player, **live).select_related("event", "team")
    ]
    series = SeriesRegistration.objects.filter(
        player=player, series__end_date__gte=today()
    ).select_related("series", "team")
    return found + [f"{r.series.name} ({r.team.name})" for r in series]


def _shown(value: Any, gender: bool = False) -> str:
    if isinstance(value, datetime.date):
        return f"{value:%-d %b %Y}"
    if gender and value in Player.GenderTypes.values:
        return str(Player.GenderTypes(value).label)
    return str(value or "")


@register
class FixProfile(Action):
    kind = "fix_profile"
    label = "Fix a profile"
    verb = "Save"
    description = "Change a player's first name, last name, date of birth, gender, city or college."
    fields = (
        Field("player", FieldKind.PLAYER, "Player"),
        Field("field", FieldKind.CHOICE, "What to change", choices=PROFILE_FIELDS),
        # Optional so a missing value still gets the asker their own steps; the preview
        # blocks a card without one
        Field("value", FieldKind.TEXT, "New value", required=False),
    )
    permissions = ("server.change_player",)
    guide_section = "profile"

    def resolve(self, params: dict[str, Any]) -> tuple[Player, str, str]:
        return _player(params["player"]), params["field"], params.get("value", "")

    def self_serve(self, asker: User, objs: Any) -> str | None:
        player, field, value = objs
        # Who Hub's profile form lets edit it: the player, or a minor's guardian
        if asker.pk != player.user_id and not is_guardian_of(asker, player):
            return None
        # The form takes every field, whatever the value; only not a birth date across 18
        changed = copy.deepcopy(player)
        try:
            _set(changed, field, value)
        except ValidationError:
            pass
        else:
            if changed.is_minor != player.is_minor:
                return None
        return (
            'On the Dashboard, under "Player information", press "Profile info", change the '
            f'{dict(PROFILE_FIELDS)[field].lower()} and press "Submit".'
        )

    def agent_refusal(self, objs: Any, ticket: Ticket) -> str | None:
        _, field, value = objs
        # No date of birth to or from the model
        if field == "date_of_birth":
            return "Only staff can change a date of birth."
        # The model never writes card text: the value must be one the asker typed
        answers = ticket.questions.filter(status=TicketQuestion.Status.ANSWERED)
        if not value or not any(
            value == str(v).strip() for q in answers for v in q.answers.values()
        ):
            return "Ask the person for the new value first."
        return None

    def may_request(self, asker: User, objs: Any) -> str | None:
        if objs[0].user_id == asker.pk:
            return None
        return "Only the player can ask to fix their own profile."

    def preview(self, objs: Any, options: dict[str, bool], ticket: Ticket) -> Preview:
        player, field, value = objs
        label = dict(PROFILE_FIELDS)[field]
        name = player.user.get_full_name()
        dob = field == "date_of_birth"
        gender = field == "gender"
        before = _shown(getattr(player.user if field in USER_FIELDS else player, field), gender)
        after = _shown(value, gender)
        checks = []
        changed = copy.deepcopy(player)
        if not value:
            # Optional only so the asker gets their own steps first; never a way to clear
            checks.append(Check("block", "Give the new value."))
        else:
            try:
                row = _set(changed, field, value)
            except ValidationError as e:
                # The message may quote the value, and a date of birth is for staff only
                text = f"{label} isn't valid: {' '.join(e.messages)}"
                checks.append(Check("block", text, staff_only=dob))
            else:
                after = _shown(getattr(row, field), gender)
                if dob and changed.is_minor != player.is_minor:
                    text = "Changing someone across 18 needs guardian changes. Do it in admin."
                    checks.append(Check("block", text))
        if field in USER_FIELDS:
            checks.append(Check("warn", "Their profile link will change."))
        # Roster limits count match_up, not gender, so this is a warning, never a block
        if gender and (rosters := _rosters(player)):
            text = f"On these rosters: {', '.join(rosters)}. Roster limits use matching, which this doesn't change."
            checks.append(Check("warn", text, staff_only=True))
        what = label.lower()
        return Preview(
            title=f"Change {name}'s {what}",
            changes=[Change(label, before, after, staff_only=dob)],
            money=[],
            emails=[],
            checks=checks,
            # No values: a date of birth must never reach a ticket message
            public_summary=f"{name}'s {what} was changed.",
            generic_summary=f"a player's {what} was changed.",
        )

    def run(self, objs: Any, options: dict[str, bool], staff: User, ticket: Ticket) -> RunResult:
        player, field, value = objs
        label = dict(PROFILE_FIELDS)[field]
        try:
            row = _set(player, field, value)
        except ValidationError as e:
            raise ActionRefused(" ".join(e.messages)) from e
        row.save(update_fields=[field])
        return RunResult(lines=[f"{label} was changed."], changed=[row])


@register
class GuardianLink(Action):
    kind = "guardian_link"
    label = "Change a guardian"
    verb = "Change guardian"
    description = "Make someone else a minor's guardian and send them a link to confirm."
    fields = (
        Field("player", FieldKind.PLAYER, "Minor"),
        Field("email", FieldKind.EMAIL, "Guardian's email"),
        Field(
            "relation",
            FieldKind.CHOICE,
            "Relation",
            choices=(("MO", "Mother"), ("FA", "Father"), ("LG", "Legal guardian")),
        ),
    )
    permissions = ("server.change_guardianship",)
    # A minor's data never reaches the model
    agent_may_prepare = False
    guide_section = "waiver-and-guardian"

    def resolve(self, params: dict[str, Any]) -> tuple[Player, str, str]:
        return _player(params["player"]), params["email"], params["relation"]

    def self_serve(self, asker: User, objs: Any) -> str | None:
        player, email, _ = objs
        # shortcut: skips Hub's 3-changes-an-hour limit, which only delays them an hour
        if (
            asker.is_staff
            or not may_manage_guardian(asker, player)
            or guardian_problem(player, email)
        ):
            return None
        return (
            'On the Dashboard, under "Player information", press "Change guardian", enter the '
            'new guardian\'s email and press "Save".'
        )

    def preview(self, objs: Any, options: dict[str, bool], ticket: Ticket) -> Preview:
        player, email, relation = objs
        first = player.user.first_name
        current = Guardianship.objects.filter(player=player).select_related("user").first()
        checks = []
        if not player.is_minor:
            checks.append(Check("block", f"{first} isn't a minor."))
        if problem := guardian_problem(player, email):
            # About the guardian's account, a third party's
            checks.append(Check("block", problem, staff_only=True))
        existing = find_login_user(email)
        same = current is not None and existing is not None and current.user_id == existing.pk
        if same and current is not None and current.relation == relation:
            checks.append(Check("block", f"This is already {first}'s guardian."))
        emails = [] if same else ["The new guardian (a link to confirm)"]
        if current is not None and not same:
            emails.append(recipient(current.user, "the previous guardian"))
        before = (current.user.get_full_name() or current.user.email) if current else "None"
        name = player.user.get_full_name()
        return Preview(
            title=f"Change {first}'s guardian",
            # The guardian is a third party: their email is for handlers only
            changes=[Change("Guardian", before, email, staff_only=True)],
            money=[],
            emails=emails,
            checks=checks,
            public_summary=f"{name}'s guardian was changed.",
            generic_summary="a player's guardian was changed.",
        )

    def run(self, objs: Any, options: dict[str, bool], staff: User, ticket: Ticket) -> RunResult:
        player, email, relation = objs
        try:
            g = set_guardian(player, email, relation, staff)
        except GuardianRefused as e:
            raise ActionRefused(str(e)) from e
        return RunResult(lines=[f"{player.user.first_name}'s guardian was changed."], changed=[g])
