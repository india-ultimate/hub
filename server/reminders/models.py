"""What reminders have gone out, who opted out, and which tournaments are paused."""

from django.db import models
from django_prometheus.models import ExportModelOperationsMixin

from server.core.models import User
from server.tournament.models import Tournament


class ReminderSent(ExportModelOperationsMixin("reminder_sent"), models.Model):  # type: ignore[misc]
    """One reminder step sent to one person for one subject. Once each."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="reminders_sent")
    kind = models.CharField(max_length=40)
    key = models.CharField(max_length=80)
    step = models.CharField(max_length=20)
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "kind", "key", "step")
        indexes = [models.Index(fields=["user", "sent_at"])]


class ReminderOptOut(ExportModelOperationsMixin("reminder_opt_out"), models.Model):  # type: ignore[misc]
    """A person who turned off one group of non-operational reminders."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="reminder_opt_outs")
    group = models.CharField(max_length=20)

    class Meta:
        unique_together = ("user", "group")


class PausedTournament(ExportModelOperationsMixin("paused_tournament"), models.Model):  # type: ignore[misc]
    """A tournament whose reminders are switched off."""

    tournament = models.OneToOneField(
        Tournament, on_delete=models.CASCADE, related_name="reminders_paused"
    )
    paused_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="paused_reminders"
    )
    paused_at = models.DateTimeField(auto_now_add=True)
