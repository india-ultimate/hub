import re

from server.core.models import User
from server.guardians.access import wards_of

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"\+\d[\d\- ]*\d|\d+(?:[ \-]\d+)*")
MIN_PHONE_DIGITS = 7


def _phone(match: re.Match[str]) -> str:
    text = match.group()
    return "[phone]" if sum(c.isdigit() for c in text) >= MIN_PHONE_DIGITS else text


def mask(text: str) -> str:
    text = EMAIL.sub("[email]", text)
    return PHONE.sub(_phone, text)


def involves_minor(user: User) -> bool:
    player = getattr(user, "player_profile", None)
    return bool(player and player.is_minor) or wards_of(user).exists()
