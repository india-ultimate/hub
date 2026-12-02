import re

from server.core.models import StatesUTs

CITY_ALIASES: dict[str, str] = {
    "bangalore": "bengaluru",
    "banglore": "bengaluru",
    "bombay": "mumbai",
    "madras": "chennai",
    "gurgaon": "gurugram",
    "new delhi": "delhi",
    "delhi ncr": "delhi",
    "trivandrum": "thiruvananthapuram",
    "mysore": "mysuru",
    "mangalore": "mangaluru",
    "panjim": "panaji",
    "pondicherry": "puducherry",
    "pondy": "puducherry",
    "cochin": "kochi",
}

CITY_SEPARATOR = re.compile(r"[,/]|\s-\s")

_PLACEHOLDERS = {
    "n/a",
    "na",
    "none",
    "nil",
    "null",
    "-",
    "tbd",
    "pan india",
    "pick up team",
    "pickup",
}
_STATE_AND_CITY = {"delhi", "chandigarh", "puducherry"}
_STATE_LABELS = {str(label).lower(): code for code, label in StatesUTs.choices}


def normalise_city(raw: str | None) -> str | None:
    if not raw or " ".join(raw.lower().split()) in _PLACEHOLDERS:
        return None
    text = CITY_SEPARATOR.split(re.sub(r"\(.*?\)", " ", raw), maxsplit=1)[0]
    key = " ".join(text.lower().split())
    if not key or key in _PLACEHOLDERS or len(set(key.replace(" ", ""))) == 1:
        return None
    if key in CITY_ALIASES:
        return CITY_ALIASES[key]
    if key in _STATE_LABELS and key not in _STATE_AND_CITY:
        return None
    return key


def city_label(key: str) -> str:
    return key.title()


def state_code_for(text: str) -> str | None:
    return _STATE_LABELS.get(text.strip().lower())


def clean_team_city(city: str | None, state_ut: str | None) -> tuple[str | None, str | None]:
    key = normalise_city(city)
    if city and not key and not state_ut:
        state_ut = state_code_for(CITY_SEPARATOR.split(city, maxsplit=1)[0])
    return (city_label(key) if key else None), state_ut
