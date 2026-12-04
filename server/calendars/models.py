"""The private token behind each person's subscribable calendar feed."""

import secrets

from django.db import models
from django_prometheus.models import ExportModelOperationsMixin

from server.core.models import User


def new_token() -> str:
    return secrets.token_urlsafe(24)


class CalendarFeed(ExportModelOperationsMixin("calendar_feed"), models.Model):  # type: ignore[misc]
    """The token in a person's feed URL: whoever holds it can read their calendar."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="calendar_feed")
    token = models.CharField(max_length=64, unique=True, default=new_token)
    created_at = models.DateTimeField(auto_now_add=True)

    @classmethod
    def for_user(cls, user: User) -> "CalendarFeed":
        return cls.objects.get_or_create(user=user)[0]

    @classmethod
    def reset(cls, user: User) -> "CalendarFeed":
        return cls.objects.update_or_create(user=user, defaults={"token": new_token()})[0]
