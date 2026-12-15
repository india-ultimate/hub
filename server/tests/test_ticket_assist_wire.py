import json
import re
from typing import Any
from unittest import mock

from django.test import override_settings

from server.core.models import User
from server.tests.test_ai import FakeNetwork, reply
from server.ticket.assist import compose_help, draft_reply, run_triage
from server.ticket.models import Ticket, TicketCategory, TicketMessage

PRIVATE_BITS = ("Rahul Sharma", "rahul@example.com", "98765 43210")


def sent_body(post: mock.Mock) -> str:
    return json.dumps(post.call_args.kwargs["json"], ensure_ascii=False)


def model_names_the_person(post: mock.Mock, **fields: Any) -> None:
    """The fake model answers with the first person placeholder it was sent."""

    def respond(url: str, **kwargs: Any) -> mock.Mock:
        body = json.dumps(kwargs["json"], ensure_ascii=False)
        placeholder = re.search(r"⟦PERSON_\d+⟧", body)
        if not placeholder:
            raise AssertionError("no person placeholder was sent")
        return reply(json.dumps(fields, ensure_ascii=False).replace("{who}", placeholder.group()))

    post.side_effect = respond


def rahul() -> User:
    return User.objects.create_user(
        username="r", email="rahul@example.com", first_name="Rahul", last_name="Sharma"
    )


@override_settings(AI_ENABLED=True, OPENCODE_GO_API_KEY="key")
class ComposeWireTests(FakeNetwork):
    def test_nothing_private_is_sent(self) -> None:
        user = rahul()
        TicketCategory.objects.get_or_create(key="Payment", defaults={"name": "Payment"})
        self.post.return_value = reply(json.dumps({"category": "Payment"}))
        result = compose_help(
            user,
            "Rahul Sharma membership unpaid",
            "Mail rahul@example.com or call +91 98765 43210, membership unpaid",
            False,
        )
        body = sent_body(self.post)
        for bit in PRIVATE_BITS:
            self.assertNotIn(bit, body)
        self.assertEqual("Payment", result["category"])


@override_settings(AI_ENABLED=True, OPENCODE_GO_API_KEY="key")
class TriageWireTests(FakeNetwork):
    def test_nothing_private_is_sent_and_the_name_comes_back(self) -> None:
        ticket = Ticket.objects.create(
            title="Rahul Sharma cannot pay",
            description="Mail rahul@example.com or call +91 98765 43210",
            created_by=rahul(),
        )
        model_names_the_person(
            self.post, summary="{who} cannot pay", language="en", translation="", category=None
        )
        run_triage({"ticket_id": ticket.id})
        body = sent_body(self.post)
        for bit in PRIVATE_BITS:
            self.assertNotIn(bit, body)
        self.assertEqual("Rahul Sharma cannot pay", ticket.triage.summary)


@override_settings(AI_ENABLED=True, OPENCODE_GO_API_KEY="key")
class ReplyWireTests(FakeNetwork):
    def test_nothing_private_is_sent_and_a_name_comes_back(self) -> None:
        ticket = Ticket.objects.create(
            title="Rahul Sharma cannot pay",
            description="Mail rahul@example.com or call +91 98765 43210",
            created_by=rahul(),
        )
        priya = User.objects.create_user(
            username="p", email="priya@example.com", first_name="Priya", last_name="Nair"
        )
        TicketMessage.objects.create(
            ticket=ticket, sender=priya, message="Priya Nair here, priya@example.com"
        )
        staff = User.objects.create_user(username="s", email="s@example.com", is_staff=True)
        model_names_the_person(self.post, draft="Hi {who}, we will check.")
        result = draft_reply(staff, ticket)
        body = sent_body(self.post)
        for bit in (*PRIVATE_BITS, "Priya Nair", "priya@example.com"):
            self.assertNotIn(bit, body)
        self.assertIn(
            result["draft"], ("Hi Rahul Sharma, we will check.", "Hi Priya Nair, we will check.")
        )
