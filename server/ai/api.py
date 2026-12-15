from django.http import HttpRequest
from ninja import Router

from server.ai.client import enabled
from server.ai.models import AISuggestion
from server.core.models import User
from server.types import message_response

router = Router()

# Kinds the client reports as taken; the server marks the other kinds itself
CLIENT_USED_KINDS = (
    AISuggestion.Kind.TICKET_COMPOSE,
    AISuggestion.Kind.ANNOUNCEMENT_DRAFT,
    AISuggestion.Kind.ANNOUNCEMENT_HINDI,
)


class AuthenticatedHttpRequest(HttpRequest):
    user: User


@router.get("/enabled", response={200: dict[str, bool]})
def ai_enabled(request: AuthenticatedHttpRequest) -> dict[str, bool]:
    """Whether the AI helpers are on, so the screens can hide them when they are not"""
    return {"enabled": enabled()}


@router.post("/suggestions/{suggestion_id}/used", response={204: None, 404: message_response})
def mark_used(
    request: AuthenticatedHttpRequest, suggestion_id: int
) -> tuple[int, dict[str, str] | None]:
    """The person took a suggestion that was made for them"""
    found = AISuggestion.objects.filter(
        id=suggestion_id, user=request.user, kind__in=CLIENT_USED_KINDS
    ).update(used=True)
    return (204, None) if found else (404, {"message": "Suggestion not found"})
