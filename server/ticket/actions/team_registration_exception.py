"""Let one team register for a tournament after team registration closed."""

import datetime
from typing import Any

from django.utils.timezone import localdate

from server.core.models import Team, User
from server.receipts.money import INDIA, rupees
from server.registration.models import RosterWindowException
from server.registration.windows import (
    last_team_registration_day,
    team_exception_fee,
    team_exception_for,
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
    register,
)
from server.ticket.actions.roster_exception import _day
from server.ticket.models import Ticket
from server.tournament.models import Event, Tournament
from server.utils import today


def _fee(event: Event, ticket: Ticket, options: dict[str, bool]) -> tuple[int, int]:
    """(days, paise for the team) the exception will charge: none when waived."""
    if not options.get("charge_late_fee"):
        return 0, 0
    return team_exception_fee(event, localdate(ticket.created_at, INDIA))


@register
class TeamRegistrationException(Action):
    kind = "team_registration_exception"
    label = "Open team registration for one team"
    verb = "Open team registration"
    description = "Let one team register for a tournament after its team registration closed."
    fields = (
        Field("event", FieldKind.EVENT, "Event"),
        Field("team", FieldKind.TEAM, "Team"),
        Field("until", FieldKind.DATE, "Team registration closes"),
    )
    options = (Option("charge_late_fee", "Charge the late fee", True),)
    permissions = ("server.change_event",)

    def resolve(self, params: dict[str, Any]) -> tuple[Event, Team, datetime.date]:
        event = Event.objects.filter(pk=params["event"]).first()
        if event is None:
            raise ActionInvalid("That event doesn't exist.")
        team = Team.objects.filter(pk=params["team"]).first()
        if team is None:
            raise ActionInvalid("That team doesn't exist.")
        return event, team, datetime.date.fromisoformat(params["until"])

    def may_request(self, asker: User, objs: Any) -> str | None:
        team = objs[1]
        if team.admins.filter(pk=asker.pk).exists():
            return None
        return f"Only an admin of {team.name} can ask for this."

    def preview(self, objs: Any, options: dict[str, bool], ticket: Ticket) -> Preview:
        event, team, until = objs
        current = team_exception_for(event, team)
        tournament = Tournament.objects.filter(event=event).first()
        checks: list[Check] = []
        if tournament is None:
            text = f"{event.title} has no tournament to register for."
            checks.append(Check("block", text))
        elif tournament.teams.filter(pk=team.pk).exists():
            text = f"{team.name} is already registered for {event.title}."
            checks.append(Check("block", text))
        if today() >= event.start_date:
            checks.append(Check("block", f"{event.title} has already started."))
        if until < today():
            checks.append(Check("block", "The new date has passed."))
        if until > event.start_date:
            checks.append(
                Check(
                    "block", f"The new date is after the event starts on {_day(event.start_date)}."
                )
            )
        if until <= (own := event.last_team_registration_day()):
            # It would open nothing, yet its frozen fee would replace the event's
            text = f"Team registration is already open until {_day(own)}."
            checks.append(Check("block", text))
        if current and current.team_until:
            text = f"{team.name} already has an exception until {_day(current.team_until)}."
            checks.append(Check("warn", f"{text} This replaces it."))
        days, fee = _fee(event, ticket, options)
        if not options.get("charge_late_fee"):
            money = "Late fee waived"
        elif not fee:
            money = "No late fee"
        else:
            late = f"{days} day{'' if days == 1 else 's'} late"
            rate = rupees(event.team_late_penalty)
            money = f"Late fee {rupees(fee)} for the team ({late} at {rate} a day)"
        summary = f"{team.name} can register until {_day(until)}"
        # The tournament page hides its register tile once the event's window shuts
        page = f"/tournament/{event.slug}/team/{team.slug}/registration"
        summary += f" at {page}." if event.slug and team.slug else "."
        before = _day(last_team_registration_day(event, team))
        return Preview(
            title=f"Let {team.name} register for {event.title} until {_day(until)}",
            changes=[Change("Team registration closes", before, _day(until))],
            money=[money],
            emails=[],
            checks=checks,
            # Team names aren't personal data, so both say the same
            public_summary=summary,
            generic_summary=summary,
            disabled_options=(
                {}
                if event.team_late_penalty
                else {"charge_late_fee": "This event has no late fee."}
            ),
        )

    def run(self, objs: Any, options: dict[str, bool], staff: User, ticket: Ticket) -> RunResult:
        event, team, until = objs
        days, fee = _fee(event, ticket, options)
        # The same row as a roster exception, whose own fields this leaves alone
        exception, _ = RosterWindowException.objects.update_or_create(
            event=event,
            team=team,
            defaults={
                "team_until": until,
                "team_late_days": days,
                "team_late_fee": fee,
                "granted_by": staff,
                "ticket": ticket,
            },
        )
        return RunResult(
            lines=[f"{team.name} can register until {_day(until)}."], changed=[exception]
        )
