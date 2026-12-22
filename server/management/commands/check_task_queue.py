from datetime import timedelta
from typing import Any

import sentry_sdk
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q
from django.utils.timezone import now

from server.task.models import AGENT_TASK_TYPES, Task

PENDING_AFTER = timedelta(minutes=15)
# Agent tasks run one at a time, minutes each, so a burst queues for a while
AGENT_PENDING_AFTER = timedelta(hours=2)
RUNNING_AFTER = timedelta(minutes=30)
OLDEST = 5


class Command(BaseCommand):
    help = "Report tasks that wait too long to start or run too long; exits 1 if any"

    def handle(self, *args: Any, **options: Any) -> None:
        open_tasks = Task.objects.filter(completed_at=None, failed_at=None)
        agent = Q(type__in=AGENT_TASK_TYPES)
        overdue = Q(~agent, created_at__lt=now() - PENDING_AFTER) | Q(
            agent, created_at__lt=now() - AGENT_PENDING_AFTER
        )
        found = {
            "pending": open_tasks.filter(overdue, started_at=None),
            "running": open_tasks.filter(started_at__lt=now() - RUNNING_AFTER),
        }
        # Ids and counts only: a task's data can hold email addresses.
        parts = [
            f"{rows.count()} {state} (oldest ids {list(rows.order_by('created_at').values_list('id', flat=True)[:OLDEST])})"
            for state, rows in found.items()
            if rows.exists()
        ]
        if not parts:
            return
        message = "Task queue stalled: " + "; ".join(parts)
        sentry_sdk.capture_message(message, fingerprint=["task-queue-stalled"])
        raise CommandError(message)
