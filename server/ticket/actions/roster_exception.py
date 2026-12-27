"""Let one team keep adding players to a tournament after rostering closed."""

import datetime
from typing import Any

from django.utils.timezone import localdate

from server.core.models import Team, User
from server.receipts.money import INDIA, rupees
from server.registration.models import RosterWindowException
from server.registration.windows import exception_fee, exception_for, last_rostering_day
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
from server.ticket.models import Ticket
from server.tournament.models import Event, Tournament
from server.utils import today


def _day(d: datetime.date) -> str:
    return f"{d:%-d %b %Y}"


def _fee(event: Event, ticket: Ticket, options: dict[str, bool]) -> tuple[int, int]:
    """(days, paise per player) the exception will charge: none when waived."""
    if not options.get("charge_late_fee"):
        return 0, 0
    return exception_fee(event, localdate(ticket.created_at, INDIA))


@register
class RosterException(Action):
    kind = "roster_exception"
    label = "Open rostering for one team"
    verb = "Open rostering"
    description = "Let one team add players to a tournament after its rostering deadline."
    fields = (
        Field("event", FieldKind.EVENT, "Event"),
        Field("team", FieldKind.TEAM, "Team"),
        Field("until", FieldKind.DATE, "Roster closes"),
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
        current = exception_for(event, team)
        checks: list[Check] = []
        if until < today():
            checks.append(Check("block", "The new date has passed."))
        if until > event.start_date:
            checks.append(
                Check(
                    "block", f"The new date is after the event starts on {_day(event.start_date)}."
                )
            )
        if until <= (own := event.last_rostering_day()):
            # It would open nothing, yet its frozen fee would replace the event's
            text = f"Rostering is already open for {team.name} until {_day(own)}."
            checks.append(Check("block", text))
        if not Tournament.objects.filter(event=event, teams=team).exists():
            checks.append(Check("block", f"{team.name} isn't registered for {event.title}."))
        if current and current.until:
            text = f"{team.name} already has an exception until {_day(current.until)}."
            checks.append(Check("warn", f"{text} This replaces it."))
        days, fee = _fee(event, ticket, options)
        if not options.get("charge_late_fee"):
            money = "Late fee waived"
        elif not fee:
            money = "No late fee"
        else:
            late = f"{days} day{'' if days == 1 else 's'} late"
            rate = rupees(event.player_late_penalty)
            money = f"Late fee {rupees(fee)} per player ({late} at {rate} a day)"
        summary = f"{team.name} can add players until {_day(until)}."
        return Preview(
            title=f"Let {team.name} add players to {event.title} until {_day(until)}",
            changes=[Change("Roster closes", _day(last_rostering_day(event, team)), _day(until))],
            money=[money],
            emails=[],
            checks=checks,
            # Team names aren't personal data, so both say the same
            public_summary=summary,
            generic_summary=summary,
            disabled_options=(
                {}
                if event.player_late_penalty
                else {"charge_late_fee": "This event has no late fee."}
            ),
        )

    def run(self, objs: Any, options: dict[str, bool], staff: User, ticket: Ticket) -> RunResult:
        event, team, until = objs
        days, fee = _fee(event, ticket, options)
        exception, _ = RosterWindowException.objects.update_or_create(
            event=event,
            team=team,
            defaults={
                "until": until,
                "late_days": days,
                "late_fee": fee,
                "granted_by": staff,
                "ticket": ticket,
            },
        )
        return RunResult(
            lines=[f"{team.name} can add players until {_day(until)}."], changed=[exception]
        )
