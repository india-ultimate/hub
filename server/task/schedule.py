"""The worker's timetable, run on a thread of the worker itself.

Cron started a whole Django process for each job, beside the worker's own, on a
machine with room for one: when two met, the machine ran out of memory and every
queued email and AI run waited until it recovered. Here each run gets a thread of
its own, as each got a process: a stuck job holds up only itself, and never runs
beside itself, as flock kept it before. The video syncs share one lock, as they
shared one flock.
"""

import datetime
import logging
import threading
import time
from dataclasses import dataclass

from django.core.management import call_command
from django.db import close_old_connections, connections
from django.utils import timezone

from server.cache.net import forget_covers

log = logging.getLogger(__name__)

POLL_SECONDS = 20
HOUR = 60  # minutes


@dataclass(frozen=True)
class Job:
    name: str
    every: int  # minutes
    at: int  # minutes into each period, counted in UTC
    commands: tuple[tuple[str, ...], ...]
    lock: str = ""  # jobs with the same lock never run at once; by default, its name

    def slot(self, now: datetime.datetime) -> int:
        return (int(now.timestamp()) // 60 - self.at) // self.every


JOBS = (
    Job("videos while in play", 2, 0, (("sync_videos", "--if-in-play"),), lock="videos"),
    Job("reminders", 15, 0, (("send_reminders", "--send"),)),
    Job("videos", HOUR, 5, (("sync_videos",),), lock="videos"),
    Job("hourly", HOUR, 10, (("open_or_close_tournament_registrations",), ("check_task_queue",))),
    Job(
        "daily",
        24 * HOUR,
        20,
        (
            ("invalidate_subscriptions",),
            ("invalidate_accreditations",),
            ("remove_expired_college_ids",),
            ("calculate_player_points",),
            ("cleanup_old_tasks",),
            ("cleanup_abandoned_form_responses",),
            ("sync_razorpay_transactions",),
            ("cleanup_mcp_nonces",),
            ("cleartokens",),
            ("email_ticket_reminders",),
        ),
    ),
    Job("videos refresh", 24 * HOUR, 41, (("sync_videos", "--refresh"),), lock="videos"),
    # Settles the same refunds as the nightly sync, so never alongside it
    Job(
        "pending refunds",
        15,
        10,
        (("sync_razorpay_transactions", "--pending-refunds"),),
        lock="daily",
    ),
)


def slots(now: datetime.datetime) -> dict[str, int]:
    """Each job's current period: what a worker starting now counts as already run."""
    return {job.name: job.slot(now) for job in JOBS}


def run_job(job: Job) -> None:
    try:
        for command in job.commands:
            try:
                # Clean, as each cron process started
                close_old_connections()
                forget_covers()
                call_command(*command)
            except (Exception, SystemExit):  # The next command, and the next run, still go
                log.exception("Scheduled command %s failed", " ".join(command))
    finally:
        # The thread ends here, and its connection must not outlive it
        connections.close_all()


def run_due(
    last: dict[str, int], now: datetime.datetime, running: dict[str, threading.Thread]
) -> None:
    """Start each job whose period has turned since `last`, once, however many turned."""
    for job in JOBS:
        slot = job.slot(now)
        if slot <= last[job.name]:  # also when the clock steps back
            continue
        last[job.name] = slot
        lock = job.lock or job.name
        if (previous := running.get(lock)) and previous.is_alive():
            # A job stuck on itself an hour or more is a fault Sentry should hear of
            stuck = job.every >= HOUR and previous.name == f"job: {job.name}"
            level = logging.ERROR if stuck else logging.WARNING
            log.log(level, "Skipped the %s job: %s is still going", job.name, previous.name)
            continue
        running[lock] = thread = threading.Thread(
            target=run_job, args=(job,), name=f"job: {job.name}", daemon=True
        )
        thread.start()


def run_forever() -> None:
    last = slots(timezone.now())
    running: dict[str, threading.Thread] = {}
    while True:
        try:
            run_due(last, timezone.now(), running)
        except Exception:  # This thread is never restarted, so it must not die
            log.exception("Scheduled jobs failed")
        time.sleep(POLL_SECONDS)
