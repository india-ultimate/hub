"""Email each person a digest of the help tickets still waiting for a reply."""

from typing import Any

from django.core.management.base import BaseCommand

from server.task.helpers import queue_emails
from server.ticket.reminders import build_digest, overdue_by_recipient


class Command(BaseCommand):
    help = "Queue one digest per person of help tickets with no reply from a handler."

    def handle(self, *args: Any, **options: Any) -> None:
        messages = [
            build_digest(user, overdue)
            for user, overdue in overdue_by_recipient().items()
            if user.email
        ]
        if not messages:
            self.stdout.write("No tickets are overdue.")
            return
        queue_emails(messages)
        self.stdout.write(self.style.SUCCESS(f"Queued {len(messages)} emails"))
