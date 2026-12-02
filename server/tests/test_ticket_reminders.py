import datetime
from typing import Any
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings

from server.committee.models import Committee, Role
from server.core.models import User
from server.task.models import Task
from server.ticket.models import Ticket, TicketMessage
from server.utils import today

# A Thursday
THURSDAY = datetime.date(2026, 12, 3)


def make_user(username: str, is_staff: bool = False) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", is_staff=is_staff
    )


def at(day: datetime.date) -> datetime.datetime:
    return datetime.datetime(day.year, day.month, day.day, 12, tzinfo=datetime.UTC)


class ReminderTestCase(TestCase):
    def setUp(self) -> None:
        self.creator = make_user("creator")
        self.staff = make_user("staff", is_staff=True)
        self.handler = make_user("handler")
        Role.objects.create(
            committee=Committee.objects.get(slug="competitions"),
            user=self.handler,
            title="Member",
            start_date=today() - datetime.timedelta(days=30),
        )

    def ticket(self, created: datetime.date, **fields: Any) -> Ticket:
        fields.setdefault("category_id", "Competitions")
        ticket = Ticket.objects.create(
            title=f"Ticket from {created}", description="-", created_by=self.creator, **fields
        )
        Ticket.objects.filter(pk=ticket.pk).update(created_at=at(created))
        return ticket

    def message(self, ticket: Ticket, sender: User, day: datetime.date) -> None:
        message = TicketMessage.objects.create(ticket=ticket, sender=sender, message="Hi")
        TicketMessage.objects.filter(pk=message.pk).update(created_at=at(day))

    def run_on(self, day: datetime.date) -> list[Task]:
        Task.objects.all().delete()
        with mock.patch("server.ticket.reminders.today", return_value=day):
            call_command("email_ticket_reminders")
        return list(Task.objects.filter(type=Task.TaskType.SEND_EMAIL))

    def recipients(self, tasks: list[Task]) -> list[str]:
        return sorted(address for task in tasks for address in task.data["to"])


class TestWhoIsReminded(ReminderTestCase):
    def test_three_business_days_is_overdue_two_is_not(self) -> None:
        self.ticket(THURSDAY - datetime.timedelta(days=3)).assignees.add(self.handler)

        self.assertEqual([], self.run_on(THURSDAY - datetime.timedelta(days=1)))
        self.assertEqual(["handler@example.com"], self.recipients(self.run_on(THURSDAY)))

    def test_weekends_do_not_count(self) -> None:
        friday = datetime.date(2026, 12, 4)
        self.ticket(friday).assignees.add(self.handler)

        self.assertEqual([], self.run_on(datetime.date(2026, 12, 8)))  # Tuesday: 2 days
        self.assertEqual(1, len(self.run_on(datetime.date(2026, 12, 9))))  # Wednesday: 3

    @override_settings(TICKET_REPLY_REMINDER_DAYS=1)
    def test_the_setting_changes_the_threshold(self) -> None:
        self.ticket(THURSDAY - datetime.timedelta(days=1)).assignees.add(self.handler)
        self.assertEqual(1, len(self.run_on(THURSDAY)))

    def test_a_handlers_reply_resets_the_clock(self) -> None:
        ticket = self.ticket(datetime.date(2026, 11, 23))
        ticket.assignees.add(self.handler)
        self.message(ticket, self.handler, datetime.date(2026, 12, 2))
        self.assertEqual([], self.run_on(THURSDAY))

    def test_a_creators_message_counts_from_that_message(self) -> None:
        ticket = self.ticket(datetime.date(2026, 11, 23))
        ticket.assignees.add(self.handler)
        self.message(ticket, self.handler, datetime.date(2026, 11, 24))
        self.message(ticket, self.creator, datetime.date(2026, 11, 30))
        self.assertEqual(1, len(self.run_on(THURSDAY)))
        self.assertEqual([], self.run_on(datetime.date(2026, 12, 2)))

    def test_a_handler_who_raised_the_ticket_does_not_answer_it(self) -> None:
        ticket = self.ticket(datetime.date(2026, 11, 23))
        ticket.created_by = self.staff
        ticket.save()
        ticket.assignees.add(self.handler)
        self.message(ticket, self.staff, datetime.date(2026, 11, 24))
        self.assertEqual(["handler@example.com"], self.recipients(self.run_on(THURSDAY)))

    def test_an_inactive_assignee_is_not_reminded(self) -> None:
        self.handler.is_active = False
        self.handler.save()
        self.ticket(datetime.date(2026, 11, 23)).assignees.add(self.handler)
        self.assertEqual(["staff@example.com"], self.recipients(self.run_on(THURSDAY)))

    def test_resolved_tickets_are_left_out(self) -> None:
        ticket = self.ticket(datetime.date(2026, 11, 23), status=Ticket.Status.RESOLVED)
        ticket.assignees.add(self.handler)
        self.assertEqual([], self.run_on(THURSDAY))

    def test_without_assignees_the_digest_goes_to_staff(self) -> None:
        self.ticket(datetime.date(2026, 11, 23))
        self.assertEqual(["staff@example.com"], self.recipients(self.run_on(THURSDAY)))

    def test_one_email_per_recipient_listing_every_ticket(self) -> None:
        for day in (23, 24):
            self.ticket(datetime.date(2026, 11, day)).assignees.add(self.handler)

        tasks = self.run_on(THURSDAY)

        self.assertEqual(1, len(tasks))
        body = tasks[0].data["body"]
        self.assertIn("Ticket from 2026-11-23", body)
        self.assertIn("Ticket from 2026-11-24", body)

    def test_a_private_ticket_never_goes_to_someone_who_cannot_open_it(self) -> None:
        outsider = make_user("outsider")
        ticket = self.ticket(datetime.date(2026, 11, 23), is_private=True)
        ticket.assignees.add(outsider, self.handler)

        self.assertEqual(["handler@example.com"], self.recipients(self.run_on(THURSDAY)))

    def test_nothing_overdue_sends_nothing(self) -> None:
        self.assertEqual([], self.run_on(THURSDAY))
