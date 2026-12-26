"""Decide which match a YouTube video belongs to. Pure: no ORM, datetimes are naive IST."""

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from difflib import SequenceMatcher

LIVE_EARLY_MINS = 30  # stream may start this long before the match
LIVE_END_MARGIN_MINS = 15
MIN_TEAMS_FOR_VETO = 2
STOP_WORDS = {"ultimate", "club", "team", "the", "frisbee", "ufc", "uc"}


@dataclass(frozen=True)
class Slot:
    match_id: int
    tournament_id: int
    start: datetime | None
    duration_mins: int
    field_name: str
    team_1: str
    team_2: str


def field_number(text: str) -> int | None:
    m = re.search(r"\b(?:field|pitch|court)\s*:?\s*(\d+)", text, re.IGNORECASE)
    return int(m.group(1)) if m else None


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


SHORT_NAME_LEN = 4  # names this short must match as whole tokens, not bare substrings
MIN_FUZZY_HEAD = 5


def _exact(name: str, raw_title: str) -> bool:
    full = _norm(name)
    if not full:
        return False
    if len(full) <= SHORT_NAME_LEN:
        pattern = "(?<![a-z0-9])" + "[^a-z0-9]*".join(map(re.escape, full)) + "(?![a-z0-9])"
        return re.search(pattern, raw_title.lower()) is not None
    return full in _norm(raw_title)


def _mentioned(name: str, raw_title: str) -> bool:
    if _exact(name, raw_title):
        return True
    words = [
        w
        for w in re.split(r"\s+", name.lower())
        if _norm(w) not in STOP_WORDS and len(_norm(w)) > 1
    ]
    head = _norm("".join(words[:2]))
    if len(head) < MIN_FUZZY_HEAD:
        return False
    title = _norm(raw_title)
    longest = (
        SequenceMatcher(None, head, title, autojunk=False)
        .find_longest_match(0, len(head), 0, len(title))
        .size
    )
    return longest >= min(len(head), max(5, math.ceil(0.6 * len(head))))


def teams_in_title(title: str, names: Iterable[str]) -> set[str]:
    return {n for n in names if _mentioned(n, title)}


def candidates(title: str, start: datetime | None, is_live: bool, slots: list[Slot]) -> list[int]:
    slots = [s for s in slots if s.team_1 and s.team_2]
    all_names = {n for s in slots for n in (s.team_1, s.team_2)}
    named = teams_in_title(title, all_names)  # fuzzy: used only to veto
    exact = {n for n in all_names if _exact(n, title)}  # strict: used to link by names

    def time_ok(s: Slot) -> bool:
        if not (is_live and start and s.start):
            return False
        return (
            -LIVE_EARLY_MINS
            <= (start - s.start).total_seconds() / 60
            <= s.duration_mins - LIVE_END_MARGIN_MINS
        )

    def teams_ok(s: Slot) -> bool:  # a title naming other teams vetoes the slot
        pair = {s.team_1, s.team_2}
        if len(named) == 1:
            return bool(named & pair) or not (named & exact)
        return len(named) < MIN_TEAMS_FOR_VETO or pair <= named

    n = field_number(title)
    if is_live and n is not None:
        hits = [s for s in slots if field_number(s.field_name) == n and time_ok(s) and teams_ok(s)]
        if hits:
            return [s.match_id for s in hits]
    both = (
        [s for s in slots if {s.team_1, s.team_2} == exact]
        if len(exact) == MIN_TEAMS_FOR_VETO
        else []
    )
    if is_live:
        both = [s for s in both if time_ok(s)]
    return [s.match_id for s in both]
