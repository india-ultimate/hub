import datetime
import logging
import threading
from collections import Counter
from unittest import mock

from django.core.management import get_commands, load_command_class
from django.test import SimpleTestCase

from server.task import schedule

UTC = datetime.UTC
MIDNIGHT = datetime.datetime(2027, 1, 4, tzinfo=UTC)


def at(hour: int, minute: int, second: int = 0) -> datetime.datetime:
    return MIDNIGHT.replace(hour=hour, minute=minute, second=second)


class TestTimetable(SimpleTestCase):
    def test_it_is_what_cron_ran(self) -> None:
        self.assertEqual(
            {
                "videos while in play": (2, 0, [("sync_videos", "--if-in-play")]),
                "reminders": (15, 0, [("send_reminders", "--send")]),
                "videos": (60, 5, [("sync_videos",)]),
                "hourly": (
                    60,
                    10,
                    [("open_or_close_tournament_registrations",), ("check_task_queue",)],
                ),
                "daily": (
                    1440,
                    20,
                    [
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
                    ],
                ),
                "videos refresh": (1440, 41, [("sync_videos", "--refresh")]),
                "pending refunds": (15, 10, [("sync_razorpay_transactions", "--pending-refunds")]),
            },
            {job.name: (job.every, job.at, list(job.commands)) for job in schedule.JOBS},
        )

    def test_every_command_exists(self) -> None:
        known = get_commands()
        for job in schedule.JOBS:
            for command in job.commands:
                self.assertIn(command[0], known, job.name)

    def test_every_command_takes_its_flags(self) -> None:
        # A mistyped flag would otherwise only show as an error log in production
        known = get_commands()
        for job in schedule.JOBS:
            for name, *flags in job.commands:
                parser = load_command_class(known[name], name).create_parser("manage.py", name)
                parser.parse_args(flags)


def poll(
    last: dict[str, int], now: datetime.datetime, running: dict[str, threading.Thread]
) -> None:
    schedule.run_due(last, now, running)
    for thread in running.values():
        thread.join(5)


class TestRunDue(SimpleTestCase):
    def day(self, step_seconds: int = 20) -> list[tuple[datetime.datetime, tuple[str, ...]]]:
        """Each command the worker would run in one day, polling every `step_seconds`."""
        ran: list[tuple[datetime.datetime, tuple[str, ...]]] = []
        now = MIDNIGHT - datetime.timedelta(seconds=5)
        last = schedule.slots(now)
        running: dict[str, threading.Thread] = {}
        with (
            mock.patch.object(schedule, "close_old_connections"),
            mock.patch.object(
                schedule, "call_command", side_effect=lambda *c: ran.append((now, c))
            ),
        ):
            while now < MIDNIGHT + datetime.timedelta(days=1) - datetime.timedelta(seconds=5):
                now += datetime.timedelta(seconds=step_seconds)
                poll(last, now, running)
        return ran

    def test_each_job_runs_once_a_period_at_its_minute(self) -> None:
        ran = self.day()
        counts = Counter(command for _, command in ran)
        self.assertEqual(720, counts[("sync_videos", "--if-in-play")])
        self.assertEqual(96, counts[("send_reminders", "--send")])
        self.assertEqual(24, counts[("sync_videos",)])
        self.assertEqual(24, counts[("check_task_queue",)])
        self.assertEqual(1, counts[("cleartokens",)])
        self.assertEqual(1, counts[("sync_videos", "--refresh")])
        minutes = {command: {t.minute for t, c in ran if c == command} for _, command in ran}
        self.assertEqual({5}, minutes[("sync_videos",)])
        self.assertEqual({10}, minutes[("open_or_close_tournament_registrations",)])
        self.assertEqual({0, 15, 30, 45}, minutes[("send_reminders", "--send")])
        daily = [t for t, c in ran if c == ("cleartokens",)]
        self.assertEqual([(0, 20)], [(t.hour, t.minute) for t in daily])

    def test_nothing_runs_when_the_worker_starts(self) -> None:
        now = at(10, 10, 30)  # in the hourly job's minute
        with mock.patch.object(schedule, "call_command") as command:
            poll(schedule.slots(now), now, {})
        command.assert_not_called()

    def test_a_slow_job_is_not_made_up_for(self) -> None:
        # The poll after a twenty-minute sync: one run each, not ten
        last = schedule.slots(at(9, 0, 30))
        with (
            mock.patch.object(schedule, "close_old_connections"),
            mock.patch.object(schedule, "call_command") as command,
        ):
            poll(last, at(9, 20, 40), {})
        ran = [c.args for c in command.call_args_list]
        self.assertEqual(1, ran.count(("sync_videos", "--if-in-play")))
        self.assertEqual(1, ran.count(("send_reminders", "--send")))
        self.assertEqual(1, ran.count(("check_task_queue",)))

    def test_a_failing_command_does_not_stop_the_rest(self) -> None:
        last = schedule.slots(at(0, 19, 50))
        failed = RuntimeError("Razorpay is down")

        def run(*command: str) -> None:
            if command == ("invalidate_subscriptions",):
                raise failed

        with (
            mock.patch.object(schedule, "close_old_connections") as refresh,
            mock.patch.object(schedule, "call_command", side_effect=run) as command,
            self.assertLogs(schedule.__name__, "ERROR") as logs,
        ):
            poll(last, at(0, 20, 10), {})
        ran = [c.args for c in command.call_args_list]
        self.assertIn(("email_ticket_reminders",), ran)
        self.assertIn("invalidate_subscriptions", logs.output[0])
        # A fresh connection for each, as each cron process had
        self.assertEqual(len(ran), refresh.call_count)

    def test_a_hung_job_holds_up_only_itself(self) -> None:
        # Cron ran each job in its own process: a stuck HTTP call stalled only that one
        release = threading.Event()
        ran: list[tuple[str, ...]] = []

        def run(*command: str) -> None:
            ran.append(command)
            if command == ("invalidate_subscriptions",):
                release.wait(5)

        running: dict[str, threading.Thread] = {}
        last = schedule.slots(at(0, 19, 50))
        with (
            mock.patch.object(schedule, "close_old_connections"),
            mock.patch.object(schedule, "call_command", side_effect=run),
        ):
            schedule.run_due(last, at(0, 20, 10), running)
            # The daily run is stuck on its first command; the in-play sync still goes
            for minute in (22, 24):
                running["videos"].join(5)
                schedule.run_due(last, at(0, minute, 10), running)
            running["videos"].join(5)
            self.assertEqual(3, ran.count(("sync_videos", "--if-in-play")))
            self.assertNotIn(("email_ticket_reminders",), ran)
            release.set()
            running["daily"].join(5)
        self.assertIn(("email_ticket_reminders",), ran)

    def test_a_job_still_running_is_skipped_and_said_so(self) -> None:
        release = threading.Event()
        running: dict[str, threading.Thread] = {}
        last = schedule.slots(at(9, 59, 50))
        with (
            mock.patch.object(schedule, "close_old_connections"),
            mock.patch.object(schedule, "call_command", side_effect=lambda *c: release.wait(5)),
        ):
            schedule.run_due(last, at(10, 10, 10), running)
            # An hour stuck is a fault, so Sentry hears of it
            with self.assertLogs(schedule.__name__, "ERROR") as logs:
                schedule.run_due(last, at(11, 10, 10), running)
            release.set()
            for thread in running.values():
                thread.join(5)
        self.assertTrue(any("hourly" in line and "still" in line for line in logs.output))

    def test_a_video_sync_waits_for_another_still_going(self) -> None:
        # Cron's three video syncs shared one flock: never two against YouTube at once
        release = threading.Event()
        ran: list[tuple[str, ...]] = []

        def run(*command: str) -> None:
            ran.append(command)
            release.wait(5)

        running: dict[str, threading.Thread] = {}
        last = schedule.slots(at(0, 40, 50))
        last["videos while in play"] = schedule.JOBS[0].slot(at(0, 41, 10))
        with (
            mock.patch.object(schedule, "close_old_connections"),
            mock.patch.object(schedule, "call_command", side_effect=run),
        ):
            schedule.run_due(last, at(0, 41, 10), running)
            with self.assertLogs(schedule.__name__, "WARNING") as logs:
                schedule.run_due(last, at(0, 42, 10), running)
            release.set()
            for thread in running.values():
                thread.join(5)
        self.assertEqual([("sync_videos", "--refresh")], ran)
        self.assertTrue(any("videos while in play" in line for line in logs.output))

    def test_the_pending_refund_check_waits_for_the_nightly_sync(self) -> None:
        # Both settle the same refunds: one at a time, so a note goes out once
        release = threading.Event()
        ran: list[tuple[str, ...]] = []

        def run(*command: str) -> None:
            ran.append(command)
            release.wait(5)

        running: dict[str, threading.Thread] = {}
        last = schedule.slots(at(0, 19, 50))
        with (
            mock.patch.object(schedule, "close_old_connections"),
            mock.patch.object(schedule, "call_command", side_effect=run),
        ):
            schedule.run_due(last, at(0, 20, 10), running)
            with self.assertLogs(schedule.__name__, "WARNING") as logs:
                schedule.run_due(last, at(0, 25, 10), running)
            release.set()
            for thread in running.values():
                thread.join(5)
        self.assertNotIn(("sync_razorpay_transactions", "--pending-refunds"), ran)
        self.assertTrue(any("pending refunds" in line for line in logs.output))

    def test_the_hourly_video_sync_waits_quietly_for_the_in_play_one(self) -> None:
        # Not stuck itself, so not a fault: a warning, which Sentry doesn't get
        release = threading.Event()
        ran: list[tuple[str, ...]] = []

        def run(*command: str) -> None:
            ran.append(command)
            release.wait(5)

        running: dict[str, threading.Thread] = {}
        last = schedule.slots(at(10, 3, 50))
        with (
            mock.patch.object(schedule, "close_old_connections"),
            mock.patch.object(schedule, "call_command", side_effect=run),
        ):
            schedule.run_due(last, at(10, 4, 10), running)
            with self.assertLogs(schedule.__name__, "WARNING") as logs:
                schedule.run_due(last, at(10, 5, 10), running)
            release.set()
            for thread in running.values():
                thread.join(5)
        self.assertEqual([("sync_videos", "--if-in-play")], ran)
        self.assertEqual([logging.WARNING], [record.levelno for record in logs.records])

    def test_the_clock_stepping_back_runs_nothing_again(self) -> None:
        last = schedule.slots(at(10, 10, 30))
        with mock.patch.object(schedule, "call_command") as command:
            poll(last, at(10, 9, 50), {})
        command.assert_not_called()

    def test_each_command_starts_clean_and_the_job_closes_its_connection(self) -> None:
        # A job's thread ends, and its database connection must not outlive it
        with (
            mock.patch.object(schedule, "close_old_connections") as refresh,
            mock.patch.object(schedule, "forget_covers") as covers,
            mock.patch.object(schedule, "call_command"),
            mock.patch("server.task.schedule.connections.close_all") as close,
        ):
            # Only the hourly video sync is due at :05
            poll(schedule.slots(at(10, 4, 50)), at(10, 5, 10), {})
        refresh.assert_called_once_with()
        covers.assert_called_once_with()
        close.assert_called_once_with()


class Stop(BaseException):
    """Ends the otherwise endless loop."""


class TestRunForever(SimpleTestCase):
    def test_it_survives_errors_and_never_spins(self) -> None:
        with (
            mock.patch.object(schedule, "run_due", side_effect=[RuntimeError("db"), None, Stop()]),
            mock.patch("server.task.schedule.time.sleep") as sleep,
            self.assertLogs(schedule.__name__, "ERROR"),
            self.assertRaises(Stop),
        ):
            schedule.run_forever()
        self.assertEqual([mock.call(schedule.POLL_SECONDS)] * 2, sleep.call_args_list)
