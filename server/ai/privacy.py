from server.ai.sanitize import WORD
from server.core.models import User
from server.guardians.access import wards_of


def is_minor(user: User) -> bool:
    player = getattr(user, "player_profile", None)
    return bool(player and player.is_minor)


def involves_minor(user: User) -> bool:
    return is_minor(user) or wards_of(user).exists()


# Words a guardian uses for their child, in English and Hindi
KIN = {"son", "sons", "daughter", "daughters", "child", "children", "kid", "kids", "ward", "wards"}
KIN |= {"beta", "beti", "bete", "bachcha", "bachche", "bacha"}
# WORD splits Devanagari at its vowel signs, so these are found as text
KIN_DEVANAGARI = ("बेटा", "बेटी", "बेटे", "बच्चा", "बच्चे", "बच्ची", "बच्चों", "बेटों", "बेटि")
# Shorter words of a first name, like "Jo", turn up in too much other text
NAME_WORD_LENGTH = 3


def names_ward(user: User, text: str) -> bool:
    """Whether `text` may be about one of `user`'s under-18 wards: it names one by
    email or by a word of their first name, or says "son", "daughter" and the like.
    A surname is the family's, and a short word names no one."""
    wards = list(wards_of(user).select_related("player__user"))
    if not wards:
        return False
    lowered = text.casefold()
    words = {word.casefold() for word in WORD.findall(text)}
    if words & KIN or any(word in text for word in KIN_DEVANAGARI):
        return True
    for guardianship in wards:
        ward = guardianship.player.user
        first = {
            word.casefold()
            for word in WORD.findall(ward.first_name)
            if len(word) >= NAME_WORD_LENGTH
        }
        # A ward with no address of their own has a name slug in its place
        if ("@" in ward.email and ward.email.casefold() in lowered) or first & words:
            return True
    return False
