"""What an AI agent's answer must pass before any of it is stored.

Everything here reads protected text, with placeholders in place of personal values.
A problem goes back to the model, so it never quotes a source.
"""

import datetime
import re
import unicodedata
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

from server.ai.sanitize import DATE, MONTH, MONTHS, ORDINAL, PATTERNS, PLACEHOLDER
from server.ticket.agent.guide import GuideSection
from server.ticket.agent.tools import Lookup

MAX_WORDS = 180
MAX_CHARS = 2000
INDIC = range(0x0900, 0x0E00)
JOINERS = "\u200c\u200d"

EMAIL = dict(PATTERNS)["EMAIL"]
# The reply is posted on the asker's ticket, so it never sends them to write one
NEW_TICKET = re.compile(
    r"\b(?:(?:rais|creat|mak|fil|writ)(?:e|es|ing)|(?:open|start)(?:s|ing)?|submit(?:s|ting)?)\b"
    r"(?: (?:a|an|another|new|separate|private|your own),?)+ (?:help )?ticket\b|keep this private",
    re.IGNORECASE,
)
# Hub's buttons that ask the team in a new ticket or request, rather than change anything
TEAM_BUTTON = re.compile(
    r"\b(?:request (?:a )?late (?:change|entry)|request help|ask our team|ask organi[sz]ers)\b",
    re.IGNORECASE,
)
# File names end like domains do.
LINK = re.compile(
    r"://|http|www\.|⟦LINK_|\]\(|[\w-]\.(?!(?:pdf|jpe?g|png|docx?|xlsx?|csv)\b)[^\W\d_]{2,}\b",
    re.IGNORECASE,
)
DOMAIN = re.compile(r"(?<![\w@.+-])(?:[\w-]+\.)+[^\W\d_]{2,}\b")
# A whole run that could be an address, so that no part of a longer one passes alone.
TOKEN = re.compile(r"[^\s<>()\[\],;\"'!।]+")

ISO_DATE = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
TIME = re.compile(
    r"(?<![\d:.,])(?:(?P<hour>\d{1,2})(?:[:.](?P<minute>\d{2}))?\s*(?P<half>[ap])(?:\.m\.|m\b)"
    r"|(?P<hour24>\d{1,2}):(?P<minute24>\d{2})"
    # An offset only after seconds: in "09:00-10:00" the dash starts a second time.
    r"(?::\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)?(?![\d:]))",
    re.IGNORECASE,
)
CLOCK = r"\d{1,2}(?:[:.]\d{2})?"
HALF = r"([ap])(?:\.m\.|m\b)"
# "9 to 10 am": one am or pm for both ends.
TIME_RANGE = re.compile(
    rf"(?<![\d:.,])({CLOCK})\s*(?:[-\u2013\u2014]| to | से )\s*({CLOCK})\s*{HALF}", re.IGNORECASE
)
UNTIL = r"(?:[-\u2013\u2014]| to | से )"
NAMED_DATE = re.compile(
    rf"\b(?:(?P<day>\d{{1,2}}){ORDINAL}(?:{UNTIL}(?P<last>\d{{1,2}}){ORDINAL})?"
    rf"(?: of)? (?P<month>{MONTH})\b\.?"
    rf"|(?P<month_first>{MONTH})\b\.? (?P<day_after>\d{{1,2}}){ORDINAL}"
    rf"(?:{UNTIL}(?P<last_after>\d{{1,2}}){ORDINAL})?(?![\w]|[.,:]\d))"
    r"(?:,? (?P<year>\d{4})\b)?",
    re.IGNORECASE,
)
MONTH_YEAR = re.compile(rf"\b({MONTH})\b\.?,? (\d{{4}})\b", re.IGNORECASE)
YEAR = re.compile(r"(?:19|20)\d\d")
# Two short numbers joined by a dash: a score, or a range that reads like one.
SCORE = re.compile(r"(?<![\d.,/:-])(\d{1,2})\s*[-\u2013]\s*(\d{1,2})(?![\d/:-]|[.,]\d)")
SCORE_KEYS = re.compile(r'"score_team_1": (\d+), "score_team_2": (\d+)')
SPACED = re.compile(r"\d\s+\d{3}(?!\d)|\d,\s+0\d\d(?!\d)")
GROUPED = re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})(?:\.\d+)?")
CURRENCY = r"(?:₹|\bRs(?![a-z])\.?|\bINR(?![a-z])|\brupees?\b|रुपये|रुपए|रु\.?)"
AFTER_AMOUNT = r"(?:/-|(?:rupees?|INR|Rs)(?![a-z])|रुपये|रुपए|रुपया)"
AMOUNT = r"\d(?:[\d,]*\d)?(?:\.\d+)?"
MAGNITUDE = (
    r"(?:\s*(?:thousand|million|lakh|lac|crore|cr|k)s?(?![a-z])|\s*(?:लाख|करोड़|हज़ार|हजार))"
)
BETWEEN = r"(?:\s*[-\u2013\u2014]\s*| to | से )"
# A currency mark on either side of a range covers both ends.
MARKED_RANGE, RANGE_MARKED = (
    re.compile(unicodedata.normalize("NFKC", pattern), re.IGNORECASE)
    for pattern in (
        (
            rf"{CURRENCY}\s*(?P<low>{AMOUNT})(?P<low_unit>{MAGNITUDE})?(?:\s*/-)?{BETWEEN}"
            rf"(?:{CURRENCY}\s*)?(?P<high>{AMOUNT})(?P<high_unit>{MAGNITUDE})?"
        ),
        # Starts only where a number does, so a long run is scanned once.
        (
            rf"(?<![\d,.])(?P<low>{AMOUNT})(?P<low_unit>{MAGNITUDE})?{BETWEEN}"
            rf"(?P<high>{AMOUNT})(?P<high_unit>{MAGNITUDE})?(?=\s*{AFTER_AMOUNT})"
        ),
    )
)
NUMBER = re.compile(
    unicodedata.normalize(
        "NFKC",
        r"(?P<before>(?:₹|\bRs(?![a-z])|\bINR(?![a-z])|\brupees?\b|रुपये|रुपए|रु)[.:]?\s*)?"
        r"(?P<number>\d[\d,.:/-]*\d|\d)"
        r"(?:\s*(?P<unit>(?:thousand|million|lakh|lac|crore|cr|k)s?(?![a-z])|लाख|करोड़|हज़ार|हजार))?"
        r"(?P<after>\s*(?:/-|(?:rupees?|INR|Rs)(?![a-z]|\.?\s*\d)|रुपये|रुपए|रुपया))?",
    ),
    re.IGNORECASE,
)
SAME_UNIT = {"lac": "lakh", "cr": "crore", unicodedata.normalize("NFKC", "हज़ार"): "हजार"}
HINDI_MONTHS = (
    ("January", "जनवरी"),
    ("February", "फरवरी|फ़रवरी"),
    ("March", "मार्च"),
    ("April", "अप्रैल|अप्रेल|एप्रिल"),
    ("May", "मई"),
    ("June", "जून"),
    ("July", "जुलाई"),
    ("August", "अगस्त"),
    ("September", "सितंबर|सितम्बर"),
    ("October", "अक्तूबर|अक्टूबर"),
    ("November", "नवंबर|नवम्बर"),
    ("December", "दिसंबर|दिसम्बर"),
)
# A whole word: neither side may go on in a Devanagari letter or vowel sign.
DEVANAGARI = r"[\u0900-\u0963\u0970-\u097f]"
HINDI_MONTH = re.compile(
    unicodedata.normalize(
        "NFKC",
        rf"(?<!{DEVANAGARI})(?:"
        + "|".join(f"(?P<{english}>{hindi})" for english, hindi in HINDI_MONTHS)
        + rf")(?!{DEVANAGARI})",
    )
)
LIST_MARKER = re.compile(r"^\s*\d{1,2}[.)]\s")

# A date, time, score, number or amount of money that a text states.
Claim = tuple[str, Any]


class Sentence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    sources: list[str]

    @field_validator("sources")
    @classmethod
    def _without_hash(cls, sources: list[str]) -> list[str]:
        # Rule 9 says a guide id comes after # in its heading, so models often copy the #
        return [source.removeprefix("#") for source in sources]


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    public: list[Sentence]
    private: list[Sentence]


def _day(year: str | None, month: int, day: str) -> tuple[int | None, int, int] | None:
    try:
        # 2000 is a leap year, so 29 February passes when no year is given.
        datetime.date(int(year or 2000), month, int(day))
    except ValueError:
        return None
    return int(year) if year else None, month, int(day)


def _plain(number: str) -> str:
    def part(match: re.Match[str]) -> str:
        text = match.group()
        if GROUPED.fullmatch(text):
            text = text.replace(",", "")
        return text.split(".")[0] if re.fullmatch(r"\d+\.0+", text) else text

    return re.sub(r"[^:/-]+", part, number)


def _english_month(match: re.Match[str]) -> str:
    before = match.string[max(match.start() - 1, 0) : match.start()]
    return f" {match.lastgroup}" if before.isdecimal() else str(match.lastgroup)


def _split_time_range(match: re.Match[str]) -> str:
    start, end, half = match[1], match[2], match[3].lower()
    # "11-1 pm" starts before noon.
    first, last = (int(re.split("[:.]", clock)[0]) % 12 for clock in (start, end))
    other = "p" if half == "a" else "a"
    return f"{start} {other if first > last else half}m and {end} {half}m"


def _both_marked(match: re.Match[str]) -> str:
    low_unit = match["low_unit"] or match["high_unit"] or ""
    return f"₹{match['low']}{low_unit} ₹{match['high']}{match['high_unit'] or ''}"


def _times(match: re.Match[str]) -> list[Claim]:
    hour = int(match["hour"] or match["hour24"])
    minute = int(match["minute"] or match["minute24"] or 0)
    half = (match["half"] or "").lower()
    # A 12-hour clock has no 0 and nothing past 12.
    if half and hour not in range(1, 13):
        return [("time", None)]
    if half:
        hour = hour % 12 + (12 if half == "p" else 0)
    try:
        return [("time", datetime.time(hour, minute))]
    except ValueError:
        return [("time", None)]


def _named_dates(match: re.Match[str]) -> list[Claim]:
    month = MONTHS.index((match["month"] or match["month_first"])[:3].lower()) + 1
    days = (match["day"] or match["day_after"], match["last"] or match["last_after"])
    return [("date", _day(match["year"], month, day)) for day in days if day]


def _month_year(match: re.Match[str]) -> list[Claim]:
    month = MONTHS.index(match[1][:3].lower()) + 1
    return [("date", (int(match[2]), month, None))]


def _numeric_date(match: re.Match[str]) -> list[Claim]:
    # Day first, as written in India. A two-digit year is a guess, so it isn't read.
    parts = re.fullmatch(r"(\d+)\D(\d+)\D(\d{4})", match.group())
    return [("date", _day(parts[3], int(parts[2]), parts[1]) if parts else None)]


def _scores(first: str, second: str) -> Claim:
    return "score", (int(first), int(second))


# In this order: each takes its digits out of the text before the next one looks.
READERS: tuple[tuple[re.Pattern[str], Callable[[re.Match[str]], list[Claim]]], ...] = (
    (ISO_DATE, lambda m: [("date", _day(m[1], int(m[2]), m[3]))]),
    (TIME, _times),
    (NAMED_DATE, _named_dates),
    (MONTH_YEAR, _month_year),
    (DATE, _numeric_date),
    (SCORE, lambda m: [_scores(m[1], m[2])]),
)


def _read(text: str) -> list[Claim]:
    claims: list[Claim] = []
    # Read as the English names, so every date form below works for them too.
    text = HINDI_MONTH.sub(_english_month, text)
    text = TIME_RANGE.sub(_split_time_range, text)
    for pattern, reader in READERS:

        def take(match: re.Match[str], reader: Callable[..., list[Claim]] = reader) -> str:
            claims.extend(reader(match))
            return " "

        # Dates and times are out by now, so what is left beside a mark is money.
        if pattern is SCORE:
            text = RANGE_MARKED.sub(_both_marked, MARKED_RANGE.sub(_both_marked, text))
        text = pattern.sub(take, text)
    if SPACED.search(text):
        claims.append(("grouping", None))
    for match in NUMBER.finditer(text):
        unit = (match["unit"] or "").lower().removesuffix("s")
        kind = "money" if match["before"] or match["after"] else "number"
        claims.append((kind, (_plain(match["number"]), SAME_UNIT.get(unit, unit))))
    return claims


def _facts(text: str) -> set[Claim]:
    """What a source supports."""
    text = PLACEHOLDER.sub(" ", _normal(text))
    # In prose "3-5" is a range, and supports only itself. A score counts, either way
    # round, only from a match's own two fields.
    facts = {
        ("range" if kind == "score" else kind, value)
        for kind, value in _read(text)
        if value is not None
    }
    facts |= {("score", tuple(sorted(map(int, pair)))) for pair in SCORE_KEYS.findall(text)}
    return facts


def _supported(claim: Claim, facts: set[Claim]) -> bool:
    kind, value = claim
    if claim in facts and value is not None:
        return True
    if value is None:
        return False
    if kind == "score":
        return ("range", value) in facts or ("score", tuple(sorted(value))) in facts
    if kind == "number":
        number, unit = value
        return ("money", value) in facts or bool(
            not unit
            and YEAR.fullmatch(number)
            and any(k == "date" and v[0] == int(number) for k, v in facts)
        )
    if kind != "date":
        return False
    year, month, day = value
    return any(
        k == "date"
        and v[1] == month
        and (v[0] == year if day is None else v[2] == day and year in (None, v[0]))
        for k, v in facts
    )


def _problem_with(claim: Claim) -> str:
    kind, value = claim
    if kind in ("number", "money"):
        return f"the number {value[0]} {value[1]}".rstrip()
    return {"score": "a score or range", "grouping": "a badly grouped number"}.get(
        kind, f"a {kind}"
    )


def _indic(char: str) -> bool:
    return ord(char) in INDIC


def _hidden(text: str) -> bool:
    """Whether text has characters a reader can't see. Indic scripts need the joiners."""
    return any(
        unicodedata.category(char) in ("Cc", "Cf")
        and char not in "\n\t"
        and not (
            char in JOINERS
            and 0 < i < len(text) - 1
            and _indic(text[i - 1])
            and _indic(text[i + 1])
        )
        for i, char in enumerate(text)
    )


def _normal(text: str) -> str:
    return "".join(
        str(unicodedata.decimal(char)) if char.isdecimal() else char
        for char in unicodedata.normalize("NFKC", text)
    )


def _without_guide_addresses(text: str, cited: list[Lookup | GuideSection]) -> str:
    """text without the addresses and domains a cited guide section itself gives."""
    allowed = {
        address.lower()
        for source in cited
        if isinstance(source, GuideSection)
        for pattern in (EMAIL, DOMAIN)
        for address in pattern.findall(source.text)
    }

    def blank(match: re.Match[str]) -> str:
        token = match.group().rstrip(".:?")
        return " " if token.lower() in allowed else match.group()

    return TOKEN.sub(blank, text)


def check_answer(
    answer: Answer,
    sources: dict[str, Lookup | GuideSection],
    personal_placeholders: set[str],
    leaks: Callable[[str, list[str]], list[str]] | None = None,
) -> list[str]:
    """What is wrong with the answer, in the order checked. Nothing means it may be posted."""
    parts = (("Public", answer.public), ("Private", answer.private))
    # Before any pattern runs over it.
    if sum(len(s.text) for _, sentences in parts for s in sentences) > MAX_CHARS:
        return [f"The answer is over {MAX_CHARS:,} characters across both parts."]
    known = {
        key: source
        for key, source in sources.items()
        if isinstance(source, GuideSection) or source.ok
    }
    rows = [
        (
            part,
            f"{part} sentence {number}",
            sentence,
            _normal(sentence.text),
            [key for key in dict.fromkeys(sentence.sources) if key in known],
        )
        for part, sentences in parts
        for number, sentence in enumerate(sentences, 1)
    ]
    problems = [
        f"{where} has a hidden or control character."
        for _, where, sentence, _, _ in rows
        if _hidden(sentence.text)
    ]
    for _, where, sentence, _, _ in rows:
        if not sentence.sources:
            problems.append(f"{where} cites no source.")
        problems += [
            f"{where} cites an unknown source, {key}."
            for key in sentence.sources
            if key not in known
        ]
    facts = {key: _facts(known[key].text) for key in {k for *_, keys in rows for k in keys}}
    for _, where, _, text, keys in rows:
        cited_facts: set[Claim] = set().union(*(facts[key] for key in keys))
        problems += [
            f"{where} has {_problem_with(claim)}, which is not in the sources it cites."
            for claim in _read(LIST_MARKER.sub("", PLACEHOLDER.sub(" ", text)))
            if not _supported(claim, cited_facts)
        ]
    # From here on, addresses the guide itself gives are not links or personal details.
    plain = [
        (part, where, _without_guide_addresses(text, [known[key] for key in keys]), keys)
        for part, where, _, text, keys in rows
    ]
    problems += [
        f"{where} has a link or an email address, which is not allowed."
        for _, where, text, _ in plain
        if LINK.search(text) or EMAIL.search(text)
    ]
    problems += [
        f"{where} tells the asker to raise a ticket or tick Keep this private, but they are "
        "already on their ticket and the team replies there."
        for _, where, sentence, _, _ in rows
        if NEW_TICKET.search(sentence.text)
    ]
    problems += [
        f"{where} sends the asker to a button that asks the team, but they are already on their "
        "ticket and the team replies there."
        for _, where, sentence, _, _ in rows
        if TEAM_BUTTON.search(sentence.text)
    ]
    problems += [
        f"{where} cites a personal source, which only the private part may use."
        for part, where, _, keys in plain
        if part == "Public" and any(getattr(known[k], "kind", "") == "personal" for k in keys)
    ]
    if leaks:
        problems += [
            f"{where} has a name or personal detail, which the public part must never have."
            for part, where, text, keys in plain
            if part == "Public" and leaks(text, keys)
        ]
    problems += [
        f"{where} has a placeholder, which the public part must never have."
        for part, where, _, text, _ in rows
        if part == "Public" and ("⟦" in text or "⟧" in text)
    ]
    for part, where, _, text, _ in rows:
        if part == "Private":
            used = {match.group() for match in PLACEHOLDER.finditer(text)}
            left = PLACEHOLDER.sub("", text)
            if used - personal_placeholders or "⟦" in left or "⟧" in left:
                problems.append(
                    f"{where} has a placeholder that is not from the asker's own lookups."
                )
    words = sum(len(text.split()) for *_, text, _ in rows)
    if words > MAX_WORDS:
        problems.append(f"The answer is over {MAX_WORDS} words across both parts.")
    if not words:
        problems.append("The answer is empty in both parts.")
    return problems
