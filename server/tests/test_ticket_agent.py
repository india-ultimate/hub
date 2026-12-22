from django.conf import settings
from django.db import IntegrityError, transaction
from django.test import TestCase

from server.core.models import User
from server.duplicates.players.merge import merge_accounts
from server.ticket.models import Ticket, TicketAIReply


def make_user(email: str) -> User:
    return User.objects.create(username=email, email=email, first_name="Asha", last_name="Rao")


class TestTicketAIReply(TestCase):
    def setUp(self) -> None:
        self.asker = make_user("asker@x.com")
        self.ticket = Ticket.objects.create(title="T", description="d", created_by=self.asker)

    def test_ai_reply_defaults_to_empty_parts(self) -> None:
        reply = TicketAIReply.objects.create(ticket=self.ticket, mode=TicketAIReply.Mode.SHADOW)
        reply.refresh_from_db()
        self.assertEqual("", reply.public_text)
        self.assertEqual("", reply.private_text)
        self.assertEqual([], reply.sources)

    def test_one_ai_reply_per_ticket(self) -> None:
        TicketAIReply.objects.create(ticket=self.ticket, mode=TicketAIReply.Mode.SHADOW)
        with self.assertRaises(IntegrityError), transaction.atomic():
            TicketAIReply.objects.create(ticket=self.ticket, mode=TicketAIReply.Mode.LIVE)

    def test_merging_the_rating_account_keeps_the_rating(self) -> None:
        primary = make_user("primary@x.com")
        duplicate = make_user("dup@x.com")
        reply = TicketAIReply.objects.create(
            ticket=self.ticket,
            mode=TicketAIReply.Mode.LIVE,
            rating=TicketAIReply.Rating.WRONG,
            rated_by=duplicate,
        )

        merge_accounts(primary, [duplicate], dry_run=False)

        reply.refresh_from_db()
        self.assertEqual(TicketAIReply.Rating.WRONG, reply.rating)
        self.assertEqual(primary, reply.rated_by)

    def test_agent_settings_defaults(self) -> None:
        self.assertEqual("off", settings.TICKET_AGENT_MODE)
        self.assertEqual("claude-haiku-5-5", settings.TICKET_AGENT_MODEL)
        self.assertEqual(40, settings.TICKET_AGENT_DAILY_LIMIT)
