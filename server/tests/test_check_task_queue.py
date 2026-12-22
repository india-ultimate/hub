import datetime
from io import StringIO
from typing import Any
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils.timezone import now

from server.task.models import Task

MINUTE = datetime.timedelta(minutes=1)


def make_task(type: str = Task.TaskType.SEND_EMAIL, **times: Any) -> Task:
    task = Task.objects.create(type=type, data={"to": "secret@example.com"})
    Task.objects.filter(pk=task.pk).update(**times)
    return task


class TestCheckTaskQueue(TestCase):
    def run_command(self) -> mock.MagicMock:
        with mock.patch("sentry_sdk.capture_message") as capture:
            call_command("check_task_queue", stdout=StringIO())
        return capture

    def test_recent_and_finished_tasks_are_fine(self) -> None:
        make_task()
        make_task(
            created_at=now() - 60 * MINUTE, started_at=now() - 59 * MINUTE, completed_at=now()
        )
        make_task(created_at=now() - 60 * MINUTE, failed_at=now())
        make_task(created_at=now() - 60 * MINUTE, started_at=now() - 10 * MINUTE)
        self.run_command().assert_not_called()

    def test_a_task_pending_for_20_minutes_is_reported_by_id_only(self) -> None:
        task = make_task(created_at=now() - 20 * MINUTE)
        with (
            mock.patch("sentry_sdk.capture_message") as capture,
            self.assertRaises(CommandError),
        ):
            call_command("check_task_queue", stdout=StringIO())
        capture.assert_called_once()
        message = capture.call_args.args[0]
        self.assertIn(str(task.pk), message)
        self.assertIn("1 pending", message)
        self.assertNotIn("secret", message)

    def test_a_task_running_for_40_minutes_is_reported(self) -> None:
        task = make_task(created_at=now() - 50 * MINUTE, started_at=now() - 40 * MINUTE)
        with (
            mock.patch("sentry_sdk.capture_message") as capture,
            self.assertRaises(CommandError),
        ):
            call_command("check_task_queue", stdout=StringIO())
        capture.assert_called_once()
        self.assertIn("1 running", capture.call_args.args[0])
        self.assertIn(str(task.pk), capture.call_args.args[0])

    def test_an_agent_task_may_wait_longer_than_an_email(self) -> None:
        agent = Task.TaskType.TICKET_AGENT_REPLY
        make_task(agent, created_at=now() - 20 * MINUTE)
        self.run_command().assert_not_called()

        email = make_task(created_at=now() - 20 * MINUTE)
        with (
            mock.patch("sentry_sdk.capture_message") as capture,
            self.assertRaises(CommandError),
        ):
            call_command("check_task_queue", stdout=StringIO())
        self.assertIn(f"1 pending (oldest ids [{email.pk}])", capture.call_args.args[0])

    def test_an_agent_task_pending_for_over_2_hours_is_reported(self) -> None:
        task = make_task(Task.TaskType.TICKET_AGENT_REPLY, created_at=now() - 121 * MINUTE)
        with (
            mock.patch("sentry_sdk.capture_message") as capture,
            self.assertRaises(CommandError),
        ):
            call_command("check_task_queue", stdout=StringIO())
        self.assertIn(f"1 pending (oldest ids [{task.pk}])", capture.call_args.args[0])

    def test_no_task_is_changed(self) -> None:
        task = make_task(created_at=now() - 20 * MINUTE)
        with mock.patch("sentry_sdk.capture_message"), self.assertRaises(CommandError):
            call_command("check_task_queue", stdout=StringIO())
        task.refresh_from_db()
        self.assertIsNone(task.started_at)
