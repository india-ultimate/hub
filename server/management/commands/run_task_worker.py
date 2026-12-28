"""
Management command to run the task queue worker.

Usage:
    python manage.py run_task_worker [--sleep-seconds 5]
"""

import logging
import sys
import threading
import time
from typing import Any

from django.core.management.base import BaseCommand, CommandParser
from django.db import close_old_connections
from django.utils import timezone

from server.cache import store
from server.cache.net import forget_covers
from server.task import schedule
from server.task.manager import TaskManager
from server.task.models import AGENT_TASK_TYPES, Task

log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Run the background task queue worker"

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--sleep-seconds",
            type=int,
            default=30,
            help="Number of seconds to sleep when queue is empty (default: 30)",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        sleep_seconds = options["sleep_seconds"]

        self.stdout.write(self.style.SUCCESS("Started task queue worker 🏗️"))
        self.stdout.write(f"Sleep interval when idle: {sleep_seconds} seconds")

        try:
            threading.Thread(
                target=self.run_agent_tasks, args=(sleep_seconds,), daemon=True
            ).start()
            # What cron ran, here: a cron job was a second Django the machine had no room for
            threading.Thread(target=schedule.run_forever, daemon=True).start()
            while True:
                # Applies CONN_MAX_AGE and CONN_HEALTH_CHECKS, as a request would.
                close_old_connections()
                forget_covers()
                store.heal()
                task = TaskManager.get_next_task(exclude=AGENT_TASK_TYPES)

                if not task:
                    current_time = timezone.now().strftime("%Y-%m-%d %H:%M:%S %Z")
                    self.stdout.write(
                        f"{current_time}: No tasks in queue. Sleeping for {sleep_seconds} seconds 💤"
                    )
                    time.sleep(sleep_seconds)
                    continue

                # Run the task
                task.run_task()

        except KeyboardInterrupt:
            self.stdout.write(self.style.WARNING("\nStopping task queue worker..."))
            sys.exit(0)

    def run_agent_tasks(self, sleep_seconds: int) -> None:
        try:
            # Only this thread runs agent tasks, so any still open was cut off
            Task.objects.filter(
                type__in=AGENT_TASK_TYPES,
                started_at__isnull=False,
                completed_at=None,
                failed_at=None,
            ).update(failed_at=timezone.now(), error="The worker restarted while this task ran")
        except Exception:
            log.exception("Could not fail interrupted agent tasks")
        while True:
            try:
                close_old_connections()
                forget_covers()
                task = TaskManager.get_next_task(only=AGENT_TASK_TYPES)
                if task:
                    task.run_task()
                    continue
            except Exception:  # This thread is never restarted, so it must not die
                log.exception("Agent task loop failed")
            time.sleep(sleep_seconds)
