import re

from server.core.models import User
from server.guardians.access import wards_of

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"\+\d[\d\- ]*\d|\d+(?:[ \-]\d+)*")
MIN_PHONE_DIGITS = 7
_DAY = r"(?:0?[1-9]|[12]\d|3[01])"
_MONTH = r"(?:0?[1-9]|1[0-2])"
_YEAR = r"(?:19|20)\d{2}"
DATE = re.compile(rf"{_YEAR}-{_MONTH}-{_DAY}|{_DAY}-{_MONTH}-{_YEAR}")
STRAY_TOKEN = re.compile(r"⟦\d+⟧")


def _phone(match: re.Match[str]) -> str:
    text = match.group()
    return "[phone]" if sum(c.isdigit() for c in text) >= MIN_PHONE_DIGITS else text


def mask(text: str) -> str:
    text = EMAIL.sub("[email]", text)
    return PHONE.sub(_phone, text)


def protect(text: str) -> tuple[str, dict[str, str]]:
    """Swap each email and phone number for a ⟦n⟧ token the model passes through."""
    tokens: dict[str, str] = {}

    def swap(match: re.Match[str]) -> str:
        found = match.group()
        if DATE.fullmatch(found) or (
            sum(c.isdigit() for c in found) < MIN_PHONE_DIGITS and "@" not in found
        ):
            return found
        key = next((k for k, v in tokens.items() if v == found), f"⟦{len(tokens) + 1}⟧")
        tokens[key] = found
        return key

    return PHONE.sub(swap, EMAIL.sub(swap, text)), tokens


def restore(text: str, tokens: dict[str, str]) -> str:
    for key, value in tokens.items():
        text = text.replace(key, value)
    return STRAY_TOKEN.sub("", text)


def involves_minor(user: User) -> bool:
    player = getattr(user, "player_profile", None)
    return bool(player and player.is_minor) or wards_of(user).exists()
