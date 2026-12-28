import threading
from unittest import mock

from django.core.management import call_command
from django.db import OperationalError
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from server.management.commands.run_task_worker import Command
from server.task import schedule
from server.task.manager import TaskManager
from server.task.models import AGENT_TASK_TYPES, Task

COMMAND = "server.management.commands.run_task_worker"


class TestAgentTaskQueue(TestCase):
    def setUp(self) -> None:
        # The agent task is older, so an unfiltered fetch would take it first
        self.agent = TaskManager.add_task(Task.TaskType.TICKET_AGENT_REPLY, {"ticket_id": 1})
        self.email = TaskManager.add_task(Task.TaskType.SEND_EMAIL, {})

    def test_main_loop_skips_agent_tasks(self) -> None:
        self.assertEqual(self.email, TaskManager.get_next_task(exclude=AGENT_TASK_TYPES))
        self.assertIsNone(TaskManager.get_next_task(exclude=AGENT_TASK_TYPES))

    def test_agent_loop_takes_only_agent_tasks(self) -> None:
        self.assertEqual(self.agent, TaskManager.get_next_task(only=AGENT_TASK_TYPES))
        self.assertIsNone(TaskManager.get_next_task(only=AGENT_TASK_TYPES))

    def test_get_next_task_without_filters_unchanged(self) -> None:
        self.assertEqual(self.agent, TaskManager.get_next_task())
        self.assertEqual(self.email, TaskManager.get_next_task())

    def test_the_agent_task_has_a_handler(self) -> None:
        self.agent.run_task()
        self.assertEqual("skipped", self.agent.result["status"])


class TestInterruptedAgentTasks(TestCase):
    def start_thread(self) -> None:
        """Run the agent thread's start, ending at its first fetch."""
        with (
            mock.patch(f"{COMMAND}.close_old_connections"),
            mock.patch(f"{COMMAND}.TaskManager.get_next_task", side_effect=Stop),
            self.assertRaises(Stop),
        ):
            Command().run_agent_tasks(7)

    def test_only_interrupted_agent_tasks_are_failed(self) -> None:
        agent = Task.TaskType.TICKET_AGENT_REPLY
        interrupted = Task.objects.create(type=agent, started_at=timezone.now())
        waiting = Task.objects.create(type=agent)
        done = Task.objects.create(
            type=agent, started_at=timezone.now(), completed_at=timezone.now()
        )
        email = Task.objects.create(type=Task.TaskType.SEND_EMAIL, started_at=timezone.now())

        self.start_thread()

        for task in (interrupted, waiting, done, email):
            task.refresh_from_db()
        self.assertIsNotNone(interrupted.failed_at)
        self.assertIn("worker restarted", interrupted.error)
        self.assertEqual([None] * 3, [t.failed_at for t in (waiting, done, email)])
        self.assertIsNone(waiting.started_at)


class Stop(BaseException):
    """Ends the otherwise endless agent loop."""


class TestAgentThread(SimpleTestCase):
    def test_the_worker_starts_a_daemon_thread_for_agent_tasks(self) -> None:
        with (
            mock.patch(f"{COMMAND}.threading.Thread") as thread,
            mock.patch(f"{COMMAND}.close_old_connections"),
            mock.patch(f"{COMMAND}.TaskManager.get_next_task", return_value=None) as fetch,
            mock.patch(f"{COMMAND}.time.sleep", side_effect=KeyboardInterrupt),
            self.assertRaises(SystemExit) as stopped,
        ):
            call_command("run_task_worker", "--sleep-seconds", "7")

        self.assertEqual(0, stopped.exception.code)
        fetch.assert_called_once_with(exclude=AGENT_TASK_TYPES)
        agent, timetable = thread.call_args_list
        self.assertIs(True, agent.kwargs["daemon"])
        self.assertEqual((7,), agent.kwargs["args"])
        # The scheduled jobs, in this process rather than a second Django from cron
        self.assertIs(schedule.run_forever, timetable.kwargs["target"])
        self.assertIs(True, timetable.kwargs["daemon"])
        self.assertEqual([mock.call(), mock.call()], thread.return_value.start.call_args_list)

    def test_the_agent_loop_survives_errors_and_sleeps_when_idle(self) -> None:
        broken = mock.Mock()
        broken.run_task.side_effect = OperationalError("save failed")
        task = mock.Mock()
        turns = [OperationalError("server closed the connection"), broken, task, None, Stop()]
        with (
            # A database error at start is logged and the loop still runs
            mock.patch(f"{COMMAND}.Task.objects.filter", side_effect=OperationalError("down")),
            mock.patch(f"{COMMAND}.close_old_connections") as refresh,
            mock.patch(f"{COMMAND}.TaskManager.get_next_task", side_effect=turns) as fetch,
            mock.patch(f"{COMMAND}.time.sleep") as sleep,
            self.assertLogs(COMMAND, "ERROR"),
            self.assertRaises(Stop),
        ):
            Command().run_agent_tasks(7)

        task.run_task.assert_called_once_with()
        fetch.assert_called_with(only=AGENT_TASK_TYPES)
        self.assertEqual(len(turns), refresh.call_count)
        # After each failure and when idle, never a hot loop
        self.assertEqual([mock.call(7)] * 3, sleep.call_args_list)

    def test_the_thread_is_not_the_main_thread(self) -> None:
        ran_on: list[threading.Thread] = []
        ran = threading.Event()

        def agent_loop(command: Command, sleep_seconds: int) -> None:
            ran_on.append(threading.current_thread())
            ran.set()

        with (
            mock.patch.object(Command, "run_agent_tasks", agent_loop),
            mock.patch(f"{COMMAND}.schedule.run_forever"),
            mock.patch(f"{COMMAND}.close_old_connections"),
            mock.patch(f"{COMMAND}.TaskManager.get_next_task", return_value=None),
            mock.patch(f"{COMMAND}.time.sleep", side_effect=KeyboardInterrupt),
            self.assertRaises(SystemExit),
        ):
            call_command("run_task_worker")

        self.assertTrue(ran.wait(5))
        self.assertIsNot(ran_on[0], threading.main_thread())
