from django.conf import settings
from django.db.models import QuerySet
from django.utils import timezone

from server.ai.models import AISuggestion
from server.core.models import User

USER_DAILY_LIMITS = {
    AISuggestion.Kind.TICKET_COMPOSE: 40,
    AISuggestion.Kind.TICKET_REPLY: 100,
    AISuggestion.Kind.ANNOUNCEMENT_DRAFT: 20,
    AISuggestion.Kind.ANNOUNCEMENT_HINDI: 20,
}


def _today() -> QuerySet[AISuggestion]:
    start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    return AISuggestion.objects.filter(created_at__gte=start)


def over_global_limit() -> bool:
    return _today().count() >= settings.AI_DAILY_LIMIT


def allow(user: User, kind: str) -> bool:
    if over_global_limit():
        return False
    limit = USER_DAILY_LIMITS.get(AISuggestion.Kind(kind))
    return limit is None or _today().filter(user=user, kind=kind).count() < limit
