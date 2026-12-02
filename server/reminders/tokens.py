"""Unsubscribe links: signed, so they need no login, and they never expire."""

from django.core import signing

from server.core.models import User

SALT = "reminder-unsubscribe"


def mint(user: User, group: str) -> str:
    return signing.dumps([user.pk, group], salt=SALT)


def read(token: str) -> tuple[int, str] | None:
    try:
        user_id, group = signing.loads(token, salt=SALT)
    except (signing.BadSignature, ValueError, TypeError):
        return None
    return user_id, group
