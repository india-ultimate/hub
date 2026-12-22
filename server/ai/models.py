from django.db import models

from server.core.models import User
from server.ticket.models import Ticket


class AISuggestion(models.Model):
    class Kind(models.TextChoices):
        TICKET_COMPOSE = "ticket_compose"
        TICKET_TRIAGE = "ticket_triage"
        TICKET_REPLY = "ticket_reply"
        ANNOUNCEMENT_CHECK = "announcement_check"
        TICKET_AGENT = "ticket_agent"
        TICKET_AGENT_CHECK = "ticket_agent_check"
        TICKET_AGENT_REPLAY = "ticket_agent_replay"

    class Status(models.TextChoices):
        OK = "ok"
        FAILED = "failed"
        BLOCKED = "blocked"

    user = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    ticket = models.ForeignKey(Ticket, null=True, on_delete=models.CASCADE, related_name="+")
    model = models.CharField(max_length=100)
    prompt_tokens = models.IntegerField(default=0)
    completion_tokens = models.IntegerField(default=0)
    latency_ms = models.IntegerField(default=0)
    allowance = models.FloatField(default=0)
    status = models.CharField(max_length=10, choices=Status.choices)
    # The ticket category it suggested, so a ticket created with it can tell it was taken
    category = models.CharField(max_length=100, blank=True, default="")
    used = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [models.Index(fields=["user", "kind", "created_at"])]
