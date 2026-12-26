"""A team's rostering window and late fee: the event's, unless staff opened it
longer for that team with a RosterWindowException."""

import datetime

from server.core.models import Team
from server.registration.models import RosterWindowException
from server.tournament.models import Event
from server.utils import calculate_late_penalty
from server.utils import today as today_ist


def exception_for(event: Event, team: Team | None) -> RosterWindowException | None:
    if team is None:
        return None
    return RosterWindowException.objects.filter(event=event, team=team).first()


def last_rostering_day(event: Event, team: Team | None) -> datetime.date:
    last = event.last_rostering_day()
    exception = exception_for(event, team)
    return max(last, exception.until) if exception else last


def rostering_open(event: Event, team: Team | None, today: datetime.date | None = None) -> bool:
    day = today or today_ist()
    return event.player_registration_start_date <= day <= last_rostering_day(event, team)


def late_penalty(
    event: Event, team: Team | None, today: datetime.date | None = None
) -> tuple[int, int]:
    """(days late, paise per player): frozen on the team's exception, else the event's."""
    if exception := exception_for(event, team):
        return exception.late_days, exception.late_fee
    return calculate_late_penalty(
        event.player_registration_end_date,
        event.player_late_penalty,
        event.player_late_penalty_end_date,
        on=today,
    )


def exception_fee(event: Event, raised_on: datetime.date) -> tuple[int, int]:
    """(days, paise per player) an exception charges: the event's daily rate from
    its player deadline to the day the ticket was raised, past any penalty end."""
    days = max(0, (raised_on - event.player_registration_end_date).days)
    if not days or not event.player_late_penalty:
        return 0, 0
    return days, days * event.player_late_penalty
