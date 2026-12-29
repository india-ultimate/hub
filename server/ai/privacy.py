from server.ai.sanitize import WORD
from server.core.models import User
from server.guardians.access import wards_of


def is_minor(user: User) -> bool:
    player = getattr(user, "player_profile", None)
    return bool(player and player.is_minor)


def involves_minor(user: User) -> bool:
    return is_minor(user) or wards_of(user).exists()


def names_ward(user: User, text: str) -> bool:
    """Whether `text` names one of `user`'s under-18 wards: their email, or every
    word of their first name. A surname alone is the family's, not the child's."""
    lowered = text.casefold()
    words = {word.casefold() for word in WORD.findall(text)}
    for guardianship in wards_of(user).select_related("player__user"):
        ward = guardianship.player.user
        first = {word.casefold() for word in WORD.findall(ward.first_name)}
        if (ward.email and ward.email.casefold() in lowered) or (first and first <= words):
            return True
    return False
