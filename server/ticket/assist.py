from typing import Any

from pydantic import BaseModel, ConfigDict

from server.ai.client import AIUnavailable, complete_json, enabled
from server.ai.limits import allow
from server.ai.models import AISuggestion
from server.ai.privacy import involves_minor
from server.core.models import User
from server.ticket.models import TicketCategory

MIN_TEXT_LENGTH = 30
TIMEOUT = 8
UNAVAILABLE: dict[str, Any] = {
    "available": False,
    "suggestion_id": None,
    "category": None,
}


class ComposeOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str | None


SYSTEM = (
    "You help a player who is writing a help ticket for India Ultimate. "
    "Choose a category key only from the given list, or null."
)


def _active_categories() -> dict[str, str]:
    return {c.key: c.name for c in TicketCategory.objects.filter(is_retired=False)}


def compose_help(user: User, title: str, description: str, is_private: bool) -> dict[str, Any]:
    if (
        is_private
        or len(f"{title} {description}".strip()) < MIN_TEXT_LENGTH
        or not enabled()
        or involves_minor(user)
        or not allow(user, AISuggestion.Kind.TICKET_COMPOSE)
    ):
        return dict(UNAVAILABLE)
    categories = _active_categories()
    listed = "\n".join(f"{key}: {name}" for key, name in categories.items())
    prompt = f"Categories:\n{listed}\n\nThe player's draft ticket:\nTitle: {title}\n{description}"
    try:
        result, row = complete_json(
            kind=AISuggestion.Kind.TICKET_COMPOSE,
            user=user,
            ticket=None,
            system=SYSTEM,
            prompt=prompt,
            output=ComposeOutput,
            timeout=TIMEOUT,
        )
    except AIUnavailable:
        return dict(UNAVAILABLE)
    category = result.category if result.category in categories else None
    if category:
        row.category = category
        row.save(update_fields=["category"])
    return {"available": True, "suggestion_id": row.id, "category": category}
