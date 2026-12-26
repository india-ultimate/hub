"""The reminder kinds and the rule that finds what is due for each."""

import datetime
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from server.reminders.run import Item

GROUPS = {
    "team_admin": "Team admin to-dos",
    "playing": "Getting ready to play",
    "match_day": "Scores and spirit on match days",
    "director": "Tournament director updates",
    "staff": "Staff daily to-do",
    "announcements": "Announcements",
}

PHRASES = {
    "team_admin": "team admin reminders",
    "playing": "player reminders",
    "match_day": "score and spirit reminders",
    "director": "tournament director updates",
    "staff": "staff daily to-do emails",
    "announcements": "announcement emails",
}

REASONS = {
    "team_admin": "You get this because you manage a team on India Ultimate Hub.",
    "playing": (
        "You get this because you, or a player you look after, are on a roster "
        "or a member on India Ultimate Hub."
    ),
    "match_day": "You get this because you can submit scores for your team.",
    "director": "You get this because you direct this tournament.",
    "staff": "You get this because you are Hub staff.",
}

KIND_LABELS = {
    "team_ready": "Team admin reminder",
    "roster_deadline": "Roster deadline reminder",
    "player_ready": "Player reminder",
    "director_ready": "Directors' readiness email",
    "score_due": "Score reminder",
    "director_scores": "Score problems for directors",
    "spirit_due": "Spirit score reminder",
    "staff_daily": "Staff daily to-do",
    "membership_ending": "Membership ending",
    "accreditation_expiring": "Accreditation expiring",
}


@dataclass(frozen=True)
class Kind:
    name: str
    group: str
    operational: bool
    quiet: bool
    subject: Callable[["list[Item]"], str]
    template: str
    # Collected for the director's Reminders panel.
    per_tournament: bool = True


KINDS: dict[str, Kind] = {}
RULES: dict[str, Callable[[datetime.datetime], "list[Item]"]] = {}


def register(kind: Kind, rule: Callable[[datetime.datetime], "list[Item]"]) -> None:
    KINDS[kind.name] = kind
    RULES[kind.name] = rule
