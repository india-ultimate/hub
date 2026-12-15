import datetime
import itertools
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from django.db.models.signals import post_save
from django.utils import timezone

from server.core.models import Team, User
from server.series.models import Series
from server.tournament.models import Event

COMMON_WORDS = frozenset(
    [
        "will",
        "may",
        "june",
        "mark",
        "hope",
        "grace",
        "joy",
        "rose",
        "bill",
        "max",
        "ray",
        "art",
        "dawn",
        "faith",
        "sky",
        "india",
        "ultimate",
        "hub",
        "open",
        "team",
        "spirit",
        "pool",
        "round",
        "final",
        "mixed",
        "women",
        "men",
        "game",
        "match",
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
        "january",
        "february",
        "march",
        "april",
        "july",
        "august",
        "september",
        "october",
        "november",
        "december",
    ]
)
NAME_CACHE_SECONDS = 600
MIN_NAME_LENGTH = 3
MIN_LOWERCASE_NAME_LENGTH = 5
MIN_USERNAME_LENGTH = 4
MAX_PHRASE_WORDS = 6

WORD = re.compile(r"[^\W\d_]+")
USERNAME = re.compile(r"[\w.+-]+")
NAME_GAP = frozenset(" \t\n'\u2019-")
PLACEHOLDER = re.compile(r"⟦([A-Z]+)_(\d+)⟧")
MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?"
    r"|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
ORDINAL = r"(?:st|nd|rd|th)?"
DATE = re.compile(
    rf"\b(?:\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}[-/.]\d{{1,2}}[-/.](?:\d{{4}}|\d{{2}})"
    rf"|\d{{1,2}}{ORDINAL} {MONTH}\.? \d{{4}}|{MONTH}\.? \d{{1,2}}{ORDINAL}, \d{{4}})\b",
    re.IGNORECASE,
)
# A date is personal data only as a date of birth, so recent dates stay readable
DATE_MASK_AFTER_YEARS = 5
# Order matters: a link or date must be taken before the digit runs inside it
PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("LINK", re.compile(r"https?://[^\s<>\"')\]]*[^\s<>\"')\].,;:!?]")),
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*")),
    ("ID", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("ID", re.compile(r"\b(?:pay|order|rfnd|sub|cust|plan|inv)_[A-Za-z0-9]{10,}\b")),
    ("DATE", DATE),
    ("PHONE", re.compile(r"\+?\(?\d(?:[ -]?\)?[ -]?\(?\d){6,}\)?")),
]


MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
YEAR = re.compile(r"\d{4}")


def _parse_date(text: str) -> datetime.date | None:
    this_year = timezone.localdate().year
    numbers = [int(n) for n in re.findall(r"\d+", text)]
    words = re.findall(r"[A-Za-z]+", text)
    try:
        if words:
            month = 1 + MONTHS.index(next(w[:3].lower() for w in words if w[:3].lower() in MONTHS))
            day, year = numbers[0], numbers[-1]
        elif YEAR.match(text):
            year, month, day = numbers
        else:
            day, month, year = numbers
            if not YEAR.fullmatch(text[-4:]):  # two-digit year: 20YY unless that is in the future
                year = 2000 + year if 2000 + year <= this_year else 1900 + year
        return datetime.date(year, month, day)
    except (ValueError, StopIteration, IndexError):
        return None


def _is_recent_date(text: str) -> bool:
    found = _parse_date(text)
    this_year = timezone.localdate().year
    return found is not None and this_year - DATE_MASK_AFTER_YEARS < found.year <= this_year + 1


def _masks(kind: str, text: str) -> bool:
    if kind == "DATE":
        return not _is_recent_date(text)
    if kind == "PHONE":  # digits of a recent date also look like a phone number
        return not (DATE.fullmatch(text) and _is_recent_date(text))
    return True


@dataclass(frozen=True)
class NameIndex:
    full: frozenset[tuple[str, ...]]
    single: frozenset[str]
    exempt: frozenset[tuple[str, ...]]
    usernames: frozenset[str]


_cache: tuple[float, NameIndex] | None = None


def _words(text: str) -> tuple[str, ...]:
    return tuple(w.lower() for w in WORD.findall(text))


def forget_names() -> None:
    global _cache  # noqa: PLW0603
    _cache = None


def _add_person(full: set[tuple[str, ...]], single: set[str], first: str, last: str) -> None:
    words = _words(f"{first} {last}")
    if first and last:
        full.add(words)
    single.update(word for word in words if len(word) >= MIN_NAME_LENGTH)


def _usernames(names: Iterable[str]) -> frozenset[str]:
    lowered = {name.lower() for name in names if len(name) >= MIN_USERNAME_LENGTH}
    return frozenset(lowered - COMMON_WORDS)


def name_index() -> NameIndex:
    global _cache  # noqa: PLW0603
    if _cache and time.monotonic() - _cache[0] < NAME_CACHE_SECONDS:
        return _cache[1]
    full: set[tuple[str, ...]] = set()
    single: set[str] = set()
    for first, last in User.objects.values_list("first_name", "last_name"):
        _add_person(full, single, first, last)
    exempt = {
        _words(name)
        for names in (
            Team.objects.values_list("name", flat=True),
            Event.objects.values_list("title", flat=True),
            Series.objects.values_list("name", flat=True),
        )
        for name in names
    }
    index = NameIndex(
        frozenset(full - {()}),
        frozenset(single - COMMON_WORDS),
        frozenset(phrase for phrase in exempt if len(phrase) > 1),
        _usernames(User.objects.values_list("username", flat=True)),
    )
    _cache = (time.monotonic(), index)
    return index


def _phrase_at(
    text: str, tokens: list[re.Match[str]], i: int, *known: frozenset[tuple[str, ...]]
) -> int:
    """Number of words of the longest phrase starting at token i, or 0."""
    for size in range(min(MAX_PHRASE_WORDS, len(tokens) - i), 0, -1):
        span = tokens[i : i + size]
        if any(not set(text[a.end() : b.start()]) <= NAME_GAP for a, b in itertools.pairwise(span)):
            continue
        if any(tuple(m.group().lower() for m in span) in phrases for phrases in known):
            return size
    return 0


def _outside_placeholders(text: str) -> list[str]:
    return PLACEHOLDER.split(text)[::3]


class Sanitizer:
    def __init__(self, people: Iterable[User | None] = ()) -> None:
        self._issued: dict[str, str] = {}
        self._by_value: dict[tuple[str, str], str] = {}
        full: set[tuple[str, ...]] = set()
        single: set[str] = set()
        usernames: list[str] = []
        for person in people:
            if person:
                _add_person(full, single, person.first_name, person.last_name)
                usernames.append(person.username)
        self._full = frozenset(full)
        self._single = frozenset(single - COMMON_WORDS)
        self._usernames = _usernames(usernames)

    def _placeholder(self, kind: str, original: str) -> str:
        key = (kind, original)
        if key not in self._by_value:
            number = sum(1 for k, _ in self._by_value if k == kind) + 1
            self._by_value[key] = f"⟦{kind}_{number}⟧"
            self._issued[self._by_value[key]] = original
        return self._by_value[key]

    def _name_spans(self, text: str) -> list[tuple[int, int]]:
        index = name_index()
        singles = index.single | self._single
        tokens = list(WORD.finditer(text))
        spans, i = [], 0
        while i < len(tokens):
            size = _phrase_at(text, tokens, i, index.full, self._full)
            if not size:
                skip = _phrase_at(text, tokens, i, index.exempt)
                if skip:
                    i += skip
                    continue
                word = tokens[i].group()
                known = word.lower() in singles
                size = int(known and (word[0].isupper() or len(word) >= MIN_LOWERCASE_NAME_LENGTH))
            if size:
                spans.append((tokens[i].start(), tokens[i + size - 1].end()))
            i += size or 1
        return spans

    def _username_spans(self, text: str) -> list[tuple[int, int]]:
        known = name_index().usernames | self._usernames
        spans = []
        for match in USERNAME.finditer(text):
            token = match.group().rstrip(".+-")
            if token.lower() in known:
                spans.append((match.start(), match.start() + len(token)))
        return spans

    def _protect_plain(self, text: str) -> str:
        found = [(*span, "USER") for span in self._username_spans(text)]
        found += [(*span, "PERSON") for span in self._name_spans(text)]
        out, last = [], 0
        for start, end, kind in sorted(found):
            if start < last:
                continue
            out += [text[last:start], self._placeholder(kind, text[start:end])]
            last = end
        return "".join([*out, text[last:]])

    def protect(self, text: str) -> str:
        # A typed placeholder must never restore to a real value
        text = text.replace("\u27e6", "[").replace("\u27e7", "]")
        for kind, pattern in PATTERNS:
            text = pattern.sub(
                lambda m, kind=kind: (  # type: ignore[misc]
                    self._placeholder(kind, m.group()) if _masks(kind, m.group()) else m.group()
                ),
                text,
            )
        pieces, last = [], 0
        for match in PLACEHOLDER.finditer(text):
            pieces += [self._protect_plain(text[last : match.start()]), match.group()]
            last = match.end()
        return "".join([*pieces, self._protect_plain(text[last:])])

    def restore(self, text: str) -> str:
        return PLACEHOLDER.sub(lambda m: self._issued.get(m.group(), ""), text)

    def _walk(self, obj: Any, fn: Any) -> Any:
        if isinstance(obj, str):
            return fn(obj)
        if isinstance(obj, dict):
            return {key: self._walk(value, fn) for key, value in obj.items()}
        if isinstance(obj, list):
            return [self._walk(value, fn) for value in obj]
        return obj

    def protect_data(self, obj: Any) -> Any:
        return self._walk(obj, self.protect)

    def restore_data(self, obj: Any) -> Any:
        return self._walk(obj, self.restore)

    def leaks(self, text: str) -> list[str]:
        kinds = [
            kind
            for kind, pattern in PATTERNS
            if any(_masks(kind, m.group()) for m in pattern.finditer(text))
        ]
        for part in _outside_placeholders(text):
            if self._name_spans(part):
                kinds.append("PERSON")
            if self._username_spans(part):
                kinds.append("USER")
        return sorted(set(kinds))


def _forget_on_user_save(**_: Any) -> None:
    forget_names()


def connect() -> None:
    post_save.connect(_forget_on_user_save, sender=User, dispatch_uid="ai_forget_names")
