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
}

PHRASES = {
    "team_admin": "team admin reminders",
    "playing": "get-ready-to-play reminders",
    "match_day": "score and spirit reminders",
    "director": "tournament director updates",
    "staff": "staff daily to-do emails",
}

KIND_LABELS = {
    "team_ready": "Team admin reminder",
    "player_ready": "Player reminder",
    "director_ready": "Directors' readiness email",
    "score_due": "Submit-score reminders",
    "director_scores": "Score problems to directors",
    "spirit_due": "Spirit score reminders",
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


KINDS: dict[str, Kind] = {}
RULES: dict[str, Callable[[datetime.datetime], "list[Item]"]] = {}


def register(kind: Kind, rule: Callable[[datetime.datetime], "list[Item]"]) -> None:
    KINDS[kind.name] = kind
    RULES[kind.name] = rule
