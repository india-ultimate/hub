"""Staff action cards: one class per kind of change, registered in base.ACTIONS.

Each kinds module is imported here, so importing anything from this package
fills ACTIONS.
"""

from server.ticket.actions import money, requests, roster, roster_exception  # noqa: F401
