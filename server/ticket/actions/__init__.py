"""Staff action cards: one class per kind of change, registered in base.ACTIONS.

Each kinds module is imported here, so importing anything from this package
fills ACTIONS.
"""

from server.ticket.actions import (  # noqa: F401
    membership,
    money,
    people,
    requests,
    roles,
    roster,
    roster_exception,
    series,
    team_registration_exception,
    teams,
)
