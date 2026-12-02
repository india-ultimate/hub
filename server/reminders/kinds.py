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
