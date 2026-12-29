"""Decide which match a YouTube video belongs to. Pure: no ORM, datetimes are naive IST."""

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from difflib import SequenceMatcher

LIVE_EARLY_MINS = 30  # stream may start this long before the match
LIVE_END_MARGIN_MINS = 15
STREAM_TAIL_MINS = 10  # a game starting this close to a stream's end is not in it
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
    event: str = ""  # the tournament's event title


def field_number(text: str) -> int | None:
    m = re.search(r"\b(?:field|pitch|court)\s*:?\s*(\d+)", text, re.IGNORECASE)
    return int(m.group(1)) if m else None


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


DIVISION_WORDS = re.compile(r"\b(?:opens?|women'?s?|mixed)\b", re.IGNORECASE)


def _key(name: str) -> str:
    """A team's name without its division: "Kerala Opens" and "Kerala (Women)" are Kerala."""
    bare = DIVISION_WORDS.sub("", name.replace("\u2019", "'"))
    return bare if _norm(bare) else name


def _clean(title: str) -> str:
    """Drop the division suffix titles add to state teams: "TAMILNADU-O (A)" is Tamil Nadu A."""
    return re.sub(r"(?<=[a-z])-[ow]\b", "", title, flags=re.IGNORECASE)


EVENT_STOP_WORDS = {"live", "day", "the", "and", "ultimate", "frisbee"}
TYPE_WORDS = {"OPN": "open", "WMN": "women", "MXD": "mixed"}


def _stems(text: str) -> set[str]:
    words = re.findall(r"[a-z]+", re.sub(r"['\u2019`]", "", text.lower()))
    return {
        w[:-1] if len(w) > 3 and w.endswith("s") else w  # noqa: PLR2004 "Opens", "Nationals"
        for w in words
        if len(w) > 2 and w not in EVENT_STOP_WORDS  # noqa: PLR2004
    }


def best_tournaments(
    title: str, events: dict[int, tuple[str, str]], team_names: Iterable[str] = ()
) -> list[int]:
    """Same-date tournaments (id: event title, type) the title shares the most words with.

    The teams the title names don't count: "Chennai Heat" is no hint of the Chennai
    League. Their division words do: "Kerala (Women)" still says Women's.
    """
    words = _stems(title) - {w for n in team_names for w in _stems(_key(n))}
    score = {
        t: len(words & (_stems(name) | {TYPE_WORDS.get(kind, "")}))
        for t, (name, kind) in events.items()
    }
    top = max(score.values(), default=0)
    return [t for t in events if score[t] == top or not top]


SHORT_NAME_LEN = 4  # names this short must match as whole tokens, not bare substrings
MIN_FUZZY_HEAD = 5


def _exact(name: str, raw_title: str, strip: bool = True) -> bool:
    full = _norm(_key(name) if strip else name)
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


def _exact_names(title: str, names: set[str], strip: bool = True) -> set[str]:
    """Names in the title, longest first: "Karnataka B" doesn't also count as Karnataka."""
    rest, found = title, set()
    by_key: dict[str, set[str]] = {}
    for n in names:
        by_key.setdefault(_norm(_key(n) if strip else n), set()).add(n)
    for key in sorted(by_key, key=len, reverse=True):
        hits = {n for n in by_key[key] if _exact(n, rest, strip)}
        if hits and len(key) > SHORT_NAME_LEN:
            rest = re.sub("[^a-z0-9]*".join(map(re.escape, key)), " ", rest.lower())
        found |= hits
    if strip and len(found) > MIN_TEAMS_FOR_VETO:  # "Goa" also found Goa Opens
        return _exact_names(title, found, strip=False)
    return found


def teams_in_title(title: str, names: Iterable[str]) -> set[str]:
    return {n for n in names if _mentioned(n, title)}


def _without_host(title: str, names: Iterable[str]) -> str:
    """The title less "hosted by <team>": a host isn't playing, unless named elsewhere."""
    host = re.search(r"\bhosted by\b\W*", title, re.IGNORECASE)
    if not host:
        return title
    rest = title[host.end() :].lower()
    spans = [
        m.end()
        for n in names
        if _norm(n)
        and (m := re.match("[^a-z0-9]*".join(map(re.escape, _norm(n))) + "(?![a-z0-9])", rest))
    ]
    return title[: host.start()] + title[host.end() + max(spans) :] if spans else title


def _title_teams(title: str, slots: list[Slot]) -> tuple[set[str], set[str]]:
    """Teams the title names: fuzzy (used only to veto), and strict (used to link by names)."""
    all_names = {n for s in slots for n in (s.team_1, s.team_2)}
    title = _without_host(_clean(title), all_names)
    return teams_in_title(title, all_names), _exact_names(title, all_names)


def _teams_ok(s: Slot, named: set[str], exact: set[str]) -> bool:
    """A title naming other teams vetoes the slot."""
    pair = {s.team_1, s.team_2}
    if len(named) == 1:
        return bool(named & pair) or not (named & exact)
    return len(named) < MIN_TEAMS_FOR_VETO or pair <= named


def _named_tournament(title: str, slots: list[Slot]) -> int | None:
    """The tournament whose event the title names; the longest name wins, so "South West
    Regionals" beats "West Regionals". None when it names none, or two equally."""
    events = {s.tournament_id: _norm(s.event) for s in slots if _norm(s.event)}
    fits = {t: e for t, e in events.items() if e in _norm(title)}
    longest = max(map(len, fits.values()), default=0)
    best = [t for t, e in fits.items() if len(e) == longest]
    return best[0] if len(best) == 1 else None


def _same_event(title: str, slots: list[Slot], hits: list[Slot]) -> list[Slot]:
    """Hits of the event the title names; two events on one weekend can each have a Field 1."""
    named = _named_tournament(title, slots)
    if named is not None:
        return [s for s in hits if s.tournament_id == named]
    return hits if len({s.tournament_id for s in hits}) <= 1 else []


def field_games(
    title: str, start: datetime, end: datetime, slots: list[Slot]
) -> list[tuple[int, int]]:
    """Games a finished stream of one whole field shows: (match id, seconds in where it starts).

    Only the event the title names, if it names one; if not, only one tournament's games.
    """
    n = field_number(title)
    if n is None:
        return []
    every = slots
    slots = [s for s in slots if s.team_1 and s.team_2]
    named, exact = _title_teams(title, slots)
    first = start - timedelta(minutes=LIVE_EARLY_MINS)
    last = end - timedelta(minutes=STREAM_TAIL_MINS)
    hits = [
        s
        for s in slots
        if s.start
        and first <= s.start <= last
        and field_number(s.field_name) == n
        and _teams_ok(s, named, exact)
    ]
    hits = _same_event(title, every, hits)
    return sorted(
        ((s.match_id, max(0, int((s.start - start).total_seconds()))) for s in hits if s.start),
        key=lambda game: (game[1], game[0]),
    )


def candidates(title: str, start: datetime | None, is_live: bool, slots: list[Slot]) -> list[int]:
    title = _clean(title)
    every = slots
    slots = [s for s in slots if s.team_1 and s.team_2]
    named, exact = _title_teams(title, slots)

    def time_ok(s: Slot) -> bool:
        if not (is_live and start and s.start):
            return False
        return (
            -LIVE_EARLY_MINS
            <= (start - s.start).total_seconds() / 60
            <= s.duration_mins - LIVE_END_MARGIN_MINS
        )

    n = field_number(title)
    if is_live and n is not None:
        hits = [
            s
            for s in slots
            if field_number(s.field_name) == n and time_ok(s) and _teams_ok(s, named, exact)
        ]
        hits = _same_event(title, every, hits)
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


def pick(
    title: str,
    start: datetime | None,
    is_live: bool,
    events: dict[int, tuple[str, str]],
    slots: list[Slot],
    rejected: set[int],
) -> tuple[int | None, int | None, bool]:
    """The video's match, its tournament, and whether several matches fit.

    Among same-date tournaments (id: title, type).

    The tournaments the title names are tried first, then all of them, so a title's
    words never lose a match that every tournament together would find.
    """
    names = {n for s in slots for n in (s.team_1, s.team_2) if n}
    named = teams_in_title(_clean(title), names) | _exact_names(_clean(title), names)
    best = best_tournaments(title, events, named)

    def find(tournaments: Iterable[int]) -> list[int]:
        # Rejections drop out after matching: a rejected field hit doesn't fall back to
        # name hits, but with fits [A, B] and A rejected, the video links to B.
        mine = [s for s in slots if s.tournament_id in set(tournaments)]
        return [m for m in candidates(title, start, is_live, mine) if m not in rejected]

    found = find(best)
    if len(found) != 1 and len(best) < len(events):
        found = find(events)
    if len(found) == 1:
        return found[0], next(s.tournament_id for s in slots if s.match_id == found[0]), False
    return None, best[0] if len(best) == 1 else None, len(found) > 1
