from django.http import HttpRequest
from ninja import Router

from server.ai.client import enabled
from server.core.models import User

router = Router()


class AuthenticatedHttpRequest(HttpRequest):
    user: User


@router.get("/enabled", response={200: dict[str, bool]})
def ai_enabled(request: AuthenticatedHttpRequest) -> dict[str, bool]:
    """Whether the AI helpers are on, so the screens can hide them when they are not"""
    return {"enabled": enabled()}
