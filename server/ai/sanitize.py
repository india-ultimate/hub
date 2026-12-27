import datetime
import itertools
import re
import time
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from django.db.models import Max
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
FIRST_NAMES = frozenset(
    {*("will", "may", "june", "mark", "hope", "grace", "joy", "rose", "bill", "max", "ray")}
    | {*("art", "dawn", "faith", "sky", "april", "august")}
)
NAME_CACHE_SECONDS = 600
MIN_NAME_LENGTH = 3
MIN_LOWERCASE_NAME_LENGTH = 5
MIN_USERNAME_LENGTH = 4
MAX_PHRASE_WORDS = 6

WORD = re.compile(r"[^\W\d_]+")
USERNAME = re.compile(r"[\w.+-]+")
NAME_GAP = frozenset(" \t\n'\u2019-")
LATIN = "A-Za-z\u00c0-\u024f"
# Joiners hold Devanagari and emoji together, so only go between Latin letters
INVISIBLE = re.compile("[\u200b\u2060\ufeff\u00ad]")
LATIN_JOINER = re.compile(rf"(?<=[{LATIN}])[\u200c\u200d]+(?=[{LATIN}])")
SPACE = re.compile(r"&nbsp;|\u00a0", re.IGNORECASE)
# A name that follows a phrase which introduces one, for people who have no account
KIN = "son|daughter|child|kid|ward|brother|sister|friend|wife|husband|father|mother|dad|mom|mum"
ROMAN_KIN = "naam|beta|bete|bhai|beti|behen|bahen|dost|patni|pita|maa|mata"
HINDI_KIN = "बेटे|बेटा|बेटी|भाई|बहन|पत्नी|पिता|माँ|मां|माता|दोस्त"
LETTER = r"[^\W\d_]"
DEVANAGARI = "\u0900-\u0963\u0966-\u097f"
NAME_WORD = rf"(?:(?:[A-Z]\.)+|[A-Z]{LETTER}*(?:['\u2019-]{LETTER}+)*)"
TITLE = r"(?:(?i:mr|mrs|ms|miss|dr|prof|shri|smt|sri)\.?[ \t]+)?"
AFTER_CUE = r"(?:[ \t]*[:\u2013\u2014-][ \t]*|\s+)[\"'\u201c\u2018(\[]*"
ROMAN_WORD = rf"{LETTER}+"
HINDI_WORD = f"[{DEVANAGARI}\u200c\u200d]+"


def _cue_words(word: str) -> str:
    return rf"({word}(?:[ \t]+{word}){{0,3}})"


# The first group of each is the name; _cue_spans cuts it at the first word that is no name
CUES = [
    re.compile(
        rf"(?i:\b(?:(?:my|his|her)(?:[ \t]+full)?[ \t]+name(?:[ \t]+is)?|myself"
        rf"|i[ \t]+am|i['\u2019]m"
        rf"|my[ \t]+(?:{KIN}|coach|captain)(?:['\u2019]s[ \t]+name[ \t]+is|[ \t]+is)?))"
        rf"{AFTER_CUE}{TITLE}{_cue_words(NAME_WORD)}"
    ),
    re.compile(
        rf"(?i:\bmer[aei][ \t]+(?:{ROMAN_KIN})(?:[ \t]+k[aie][ \t]+naam)?(?:[ \t]+hai)?)"
        rf"{AFTER_CUE}{_cue_words(ROMAN_WORD)}"
    ),
    re.compile(
        rf"(?i:\bmain)[ \t]+({ROMAN_WORD}(?:[ \t]+{ROMAN_WORD}){{0,2}}?)(?=[ \t]+(?i:hoon|hun)\b)"
    ),
    re.compile(
        rf"(?<![{DEVANAGARI}])(?:मेरा|मेरी|मेरे|उसका|उसकी|उनका|उनकी)[ \t]+नाम(?:[ \t]+है)?"
        rf"{AFTER_CUE}{_cue_words(HINDI_WORD)}"
    ),
    re.compile(
        rf"(?<![{DEVANAGARI}])(?:मेरा|मेरी|मेरे)[ \t]+(?:{HINDI_KIN})"
        rf"(?:[ \t]+(?:का|की|के)[ \t]+नाम)?(?:[ \t]+है)?"
        rf"{AFTER_CUE}{_cue_words(HINDI_WORD)}"
    ),
]
# Words a cue never masks: verbs and particles, roles, and words that name no one.
# Names that are also words (Will, Grace) are not here, so they stay masked.
FILLER = frozenset(
    {
        *("है", "हैं", "हूँ", "हूं", "का", "की", "के", "को", "से", "ने", "में", "भी", "और", "नहीं"),
        *("था", "थी", "थे", "हो", "पर", "पे", "तक", "तो", "ही"),
        *("hai", "hoon", "hun", "hu", "aur", "ka", "ki", "ke", "ko", "se", "ne", "mein", "bhi"),
        *("nahi", "nahin", "tha", "thi", "hain", "par", "pe", "to", "toh", "ya", "ye", "yeh", "wo"),
        *("galat", "sahi", "theek", "change", "update", "add", "remove", "team", "list", "bimar"),
        *("captain", "manager", "coach", "unable", "not", "from", "with", "the", "a", "an", "is"),
        *("mr", "mrs", "ms", "miss", "dr", "prof", "shri", "smt", "sri"),
    }
) | (COMMON_WORDS - FIRST_NAMES)
FILLER_PREFIXES = (
    *("बदल", "सुधार", "जोड़", "हटा", "अपडेट", "एडिट", "लिख", "दर्ज", "दिख", "गलत", "सही", "ठीक"),
    *("करना", "करें", "चाहिए", "टीम", "लिस्ट", "बीमार", "खेल", "badal", "sudhar", "khel"),
)
# A tag or character reference: the parts of markup that are not text
MARKUP = re.compile(r"(<[^<>]*>|&#?\w+;)")
PLACEHOLDER = re.compile(r"⟦([A-Z]+)_(\d+)⟧")
MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?"
    r"|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
ORDINAL = r"(?:st|nd|rd|th)?"
DATE = re.compile(
    rf"\b(?:\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}[-/.]\d{{1,2}}[-/.](?:\d{{4}}|\d{{2}})"
    rf"|\d{{1,2}}{ORDINAL} {MONTH}\.? \d{{4}}|{MONTH}\.? \d{{1,2}}{ORDINAL}, \d{{4}}"
    # Other spellings, unless digits touch them: taking these would strand part of a phone
    rf"|(?<![\d)][ -])(?:\d{{1,2}}{ORDINAL}(?: of)? {MONTH}\.?,? \d{{4}}"
    rf"|\d{{1,2}}-{MONTH}-\d{{4}}|{MONTH}\.? \d{{1,2}}{ORDINAL} (?:19|20)\d\d)"
    rf"(?![ -]?\(?\d))\b",
    re.IGNORECASE,
)
# A date is personal data only as a date of birth, so recent dates stay readable
DATE_MASK_AFTER_YEARS = 5
# Phones written with dots, only in the usual groupings so amounts and versions stay
DOTTED_PHONE = (
    r"(?<!\d)(?<!\d[.,])(?:\+\d{1,3}[ .-]?)?"
    r"(?:\d{5}[ .-]\d{5}"
    r"|\(?0\d{2,4}\)?[ .-]\d{3,4}[ .-]\d{4}"
    r"|(?:\(\d{3}\)[ .-]?|\d{3}[ .-])\d{3}[ .-]\d{4}"
    r"|\d{4}[ .-]\d{3}[ .-]\d{3})"
    r"(?!\d|[.,]\d)"
)
NEXT_DIGIT = r"[ -]?\)?[ -]?\(?\d"
# A dotted number or seven digits and up, then every digit that follows, so neither
# cuts the other short. A last group may follow a dot, unless a number starts there.
PHONE = (
    rf"(?:{DOTTED_PHONE}(?:{NEXT_DIGIT})*|\+?\(?\d(?:{NEXT_DIGIT}){{6,}})"
    rf"\)?(?:\.\d{{4,5}}(?!\d|{NEXT_DIGIT}))?"
)
# Order matters: a link or date must be taken before the digit runs inside it
PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("LINK", re.compile(r"https?://[^\s<>\"')\]]*[^\s<>\"')\].,;:!?]")),
    # Starts only where a word does, and takes joined addresses whole: linear on any text
    ("EMAIL", re.compile(r"(?<![\w.+-])[\w.+-]+@(?=[\w-])[\w.+@-]*[\w-]")),
    ("ID", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("ID", re.compile(r"\b(?:pay|order|rfnd|sub|cust|plan|inv)_[A-Za-z0-9]{10,}\b")),
    ("DATE", DATE),
    ("PHONE", re.compile(PHONE)),
]


MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
YEAR = re.compile(r"\d{4}")
# A season written as one year and the next, such as 2026-2027
SEASON = re.compile(r"((?:19|20)\d\d)-((?:19|20)\d\d)")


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


def _is_season(text: str) -> bool:
    years = SEASON.fullmatch(text)
    return years is not None and int(years[2]) == int(years[1]) + 1


def _masks(kind: str, text: str) -> bool:
    if kind == "DATE":
        return not _is_recent_date(text)
    if kind == "PHONE":  # digits of a recent date or a season also look like a phone number
        return not (DATE.fullmatch(text) and _is_recent_date(text)) and not _is_season(text)
    return True


@dataclass(frozen=True)
class NameIndex:
    full: frozenset[tuple[str, ...]]
    single: frozenset[str]
    exempt: frozenset[tuple[str, ...]]
    usernames: frozenset[str]


_cache: tuple[float, int | None, NameIndex] | None = None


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
    newest = User.objects.aggregate(Max("id"))["id__max"]
    if _cache and time.monotonic() - _cache[0] < NAME_CACHE_SECONDS and _cache[1] == newest:
        return _cache[2]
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
    _cache = (time.monotonic(), newest, index)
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


def _clean(text: str) -> str:
    return LATIN_JOINER.sub("", INVISIBLE.sub("", SPACE.sub(" ", text)))


def _is_filler(word: str) -> bool:
    word = unicodedata.normalize("NFC", word).strip(".").replace("\u200c", "").replace("\u200d", "")
    word = word.lower()
    return word in FILLER or word.startswith(FILLER_PREFIXES)


def _cue_spans(text: str) -> list[tuple[int, int]]:
    spans = []
    for pattern in CUES:
        for match in pattern.finditer(text):
            end = None
            for word in re.finditer(r"\S+", match.group(1)):
                if _is_filler(word.group()):
                    break
                end = match.start(1) + word.end()
            if end:
                spans.append((match.start(1), end))
    return spans


def _outside_placeholders(text: str) -> list[str]:
    return PLACEHOLDER.split(text)[::3]


class Sanitizer:
    def __init__(self, people: Iterable[User | None] = ()) -> None:
        self._issued: dict[str, str] = {}
        self._by_value: dict[tuple[str, str], str] = {}
        self._counts: dict[str, int] = {}
        self._known: tuple[frozenset[str], frozenset[str]] | None = None
        self._full: frozenset[tuple[str, ...]] = frozenset()
        self._single: frozenset[str] = frozenset()
        self._usernames: frozenset[str] = frozenset()
        self._names: NameIndex | None = None
        self.add(people)

    def add(self, people: Iterable[User | None]) -> None:
        """Also mask these people's names from here on."""
        full: set[tuple[str, ...]] = set()
        single: set[str] = set()
        usernames: list[str] = []
        for person in people:
            if person:
                _add_person(full, single, person.first_name, person.last_name)
                usernames.append(person.username)
        self._full |= full
        self._single |= single - COMMON_WORDS
        self._usernames |= _usernames(usernames)
        self._known = None

    @property
    def issued(self) -> dict[str, str]:
        """Each placeholder issued so far and the value it stands for."""
        return dict(self._issued)

    def _index(self) -> NameIndex:
        if self._names is None:
            self._names = name_index()
        return self._names

    def _known_words(self) -> tuple[frozenset[str], frozenset[str]]:
        if self._known is None:
            index = self._index()
            self._known = (index.single | self._single, index.usernames | self._usernames)
        return self._known

    def _placeholder(self, kind: str, original: str) -> str:
        key = (kind, original)
        if key not in self._by_value:
            self._counts[kind] = self._counts.get(kind, 0) + 1
            self._by_value[key] = f"⟦{kind}_{self._counts[kind]}⟧"
            self._issued[self._by_value[key]] = original
        return self._by_value[key]

    def _name_spans(self, text: str) -> list[tuple[int, int]]:
        index = self._index()
        singles = self._known_words()[0]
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
        return spans + _cue_spans(text)

    def _username_spans(self, text: str) -> list[tuple[int, int]]:
        known = self._known_words()[1]
        spans = []
        for match in USERNAME.finditer(text):
            token = match.group().rstrip(".+-")
            if token.lower() in known:
                spans.append((match.start(), match.start() + len(token)))
        return spans

    def _protect_plain(self, text: str) -> str:
        found = [(*span, "USER") for span in self._username_spans(text)]
        found += [(*span, "PERSON") for span in self._name_spans(text)]
        merged: list[list[Any]] = []
        # Spans that overlap share one placeholder, so no tail of a longer name is left readable.
        for start, end, kind in sorted(found, key=lambda span: (span[0], -span[1])):
            if merged and start < merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end, kind])
        out, last = [], 0
        for start, end, kind in merged:
            out += [text[last:start], self._placeholder(kind, text[start:end])]
            last = end
        return "".join([*out, text[last:]])

    def protect(self, text: str, markup: bool = False) -> str:
        text = _clean(text)
        if markup:
            parts = MARKUP.split(text)
            return "".join(p if i % 2 else self.protect(p) for i, p in enumerate(parts))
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

    def leaks(self, text: str, markup: bool = False) -> list[str]:
        text = _clean(text)
        if markup:
            text = "\n".join(MARKUP.split(text)[::2])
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
