import datetime

from django.conf import settings
from django.db import IntegrityError, transaction
from django.test import TestCase

from server.core.models import Team
from server.registration.models import RosterWindowException
from server.tests.test_eligibility import make_event
from server.tests.test_ticket_api import make_user
from server.ticket.models import Ticket, TicketAction, TicketQuestion


class TicketActionModelTests(TestCase):
    def setUp(self) -> None:
        self.ticket = Ticket.objects.create(
            title="Help", description="Please", created_by=make_user("asker")
        )

    def test_actions_order_by_creation(self) -> None:
        first = TicketAction.objects.create(ticket=self.ticket, kind="a")
        second = TicketAction.objects.create(ticket=self.ticket, kind="b")
        self.assertEqual([first, second], list(self.ticket.actions.all()))

    def test_one_exception_per_team_and_event(self) -> None:
        event = make_event("Nationals", "2026-10-01", "2026-10-03")
        team = Team.objects.create(name="Hawks")
        until = datetime.date(2026, 9, 1)
        RosterWindowException.objects.create(event=event, team=team, until=until)
        with self.assertRaises(IntegrityError), transaction.atomic():
            RosterWindowException.objects.create(event=event, team=team, until=until)

    def test_defaults(self) -> None:
        action = TicketAction.objects.create(ticket=self.ticket, kind="a")
        self.assertEqual("pending", action.status)
        self.assertEqual([], action.result)
        question = TicketQuestion.objects.create(ticket=self.ticket)
        self.assertEqual("pending", question.status)
        self.assertEqual({}, question.answers)

    def test_setting_defaults_off(self) -> None:
        self.assertEqual("off", settings.TICKET_ACTIONS_MODE)
