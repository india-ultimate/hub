"""Changing a minor's guardian: the guardian page and the ticket card both come here."""

import logging
from collections.abc import Callable

from django.db import transaction

from server.core.accounts import find_login_user, resolve_login_user
from server.core.models import Guardianship, Player, User
from server.guardians import emails
from server.guardians.access import minor_cutoff

logger = logging.getLogger(__name__)


class GuardianRefused(Exception):  # noqa: N818 — a refusal, with the reason to show
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def guardian_problem(player: Player, email: str) -> str:
    """Why `email` can't be `player`'s guardian, or ""."""
    if "@" not in email:
        return "Enter a valid email address"
    existing = find_login_user(email)
    if existing is None:
        return ""
    if existing.pk == player.user_id:
        return f"That's {player.user.first_name}'s own account. A guardian needs their own email."
    if Player.objects.filter(user=existing, date_of_birth__gt=minor_cutoff()).exists():
        return "A guardian must be 18 or older. Please use a parent or another adult."
    return ""


def set_guardian(
    player: Player,
    email: str,
    relation: str,
    by: User,
    *,
    first_name: str = "",
    last_name: str = "",
    phone: str = "",
    throttled: Callable[[], bool] = lambda: False,
) -> Guardianship:
    """Make `email` `player`'s guardian and email the new and the old one.
    `throttled` is asked only for a real change of guardian. Raises GuardianRefused."""
    email = email.strip().lower()
    if problem := guardian_problem(player, email):
        raise GuardianRefused(problem)
    existing = find_login_user(email)
    current = Guardianship.objects.filter(player=player).select_related("user").first()
    if current is not None and existing is not None and current.user_id == existing.pk:
        current.relation = relation
        current.save(update_fields=["relation"])
        return current
    if throttled():
        raise GuardianRefused(
            "You've changed your guardian several times. Try again in an hour.", status=429
        )
    with transaction.atomic():
        user = resolve_login_user(email, first_name=first_name, last_name=last_name, phone=phone)
        old = current.user if current is not None else None
        g, _ = Guardianship.objects.update_or_create(
            player=player, defaults={"user": user, "relation": relation, "link_sent_at": None}
        )
    try:
        emails.send_link(g, by=by)
    except Exception:
        logger.exception("Couldn't email the new guardian of player %s", player.pk)
    if old is not None:
        try:
            emails.send_changed(old, g, by=by)
        except Exception:
            logger.exception("Couldn't tell the old guardian of player %s", player.pk)
    return g
