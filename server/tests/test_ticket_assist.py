import json
from typing import Any
from unittest import mock

from django.test import Client, TestCase, override_settings

from server.ai.models import AISuggestion
from server.core.models import Guardianship, User
from server.tests.test_ai import born_years_ago
from server.ticket.assist import compose_help
from server.ticket.models import Ticket, TicketCategory, TicketMessage

TEXT = "I paid for my membership but it still shows as unpaid"


def model_says(**fields: Any) -> Any:
    result = {"category": None, "answer": None, "source_ticket_id": None, **fields}
    row = AISuggestion.objects.create(
        kind="ticket_compose", model="m", status=AISuggestion.Status.OK
    )
    return mock.patch("server.ticket.assist.complete", return_value=(result, row))


@override_settings(AI_ENABLED=True, OPENROUTER_API_KEY="key")
class ComposeTests(TestCase):
    def setUp(self) -> None:
        self.user = User.objects.create_user(username="p", email="p@example.com")
        self.staff = User.objects.create_user(username="s", email="s@example.com", is_staff=True)
        TicketCategory.objects.get_or_create(key="Payment", defaults={"name": "Payment"})
        TicketCategory.objects.update_or_create(
            key="retired-cat", defaults={"name": "Retired for test", "is_retired": True}
        )

    def resolved(self, title: str, is_private: bool = False, status: str = "RES") -> Ticket:
        ticket = Ticket.objects.create(
            title=title,
            description="membership unpaid",
            created_by=self.user,
            status=status,
            is_private=is_private,
        )
        TicketMessage.objects.create(ticket=ticket, sender=self.staff, message="Fixed it")
        return ticket

    def test_compose_unavailable_cases(self) -> None:
        minor = User.objects.create_user(username="m", email="m@example.com")
        born_years_ago(minor, 15)
        cases = [
            (self.user, TEXT, True, {"AI_ENABLED": True}),
            (self.user, TEXT, False, {"AI_ENABLED": False}),
            (minor, TEXT, False, {}),
            (self.user, "too short", False, {}),
        ]
        for user, text, private, settings in cases:
            with (
                override_settings(**settings),
                mock.patch("server.ticket.assist.complete") as complete,
            ):
                result = compose_help(user, text, "", private)
            self.assertFalse(result["available"])
            complete.assert_not_called()
        with (
            mock.patch("server.ticket.assist.allow", return_value=False),
            mock.patch("server.ticket.assist.complete") as complete,
        ):
            self.assertFalse(compose_help(self.user, TEXT, "", False)["available"])
        complete.assert_not_called()

    def test_compose_suggests_active_category_only(self) -> None:
        for key, expected in [("Payment", "Payment"), ("retired-cat", None), ("nope", None)]:
            with model_says(category=key):
                result = compose_help(self.user, TEXT, "", False)
            self.assertEqual(expected, result["category"])
            self.assertTrue(result["available"])

    def test_compose_answer_must_cite_a_given_ticket(self) -> None:
        first = self.resolved("Membership unpaid")
        self.resolved("Membership unpaid again")
        private = self.resolved("Membership unpaid private", is_private=True)
        open_ticket = self.resolved("Membership unpaid open", status="OPN")
        with model_says(answer="Wait a day.", source_ticket_id=first.id):
            result = compose_help(self.user, TEXT, "", False)
        self.assertEqual(("Wait a day.", first.id), (result["answer"], result["source_ticket_id"]))
        for bad in (99999, private.id, open_ticket.id):
            with model_says(answer="Wait a day.", source_ticket_id=bad):
                result = compose_help(self.user, TEXT, "", False)
            self.assertEqual((None, None), (result["answer"], result["source_ticket_id"]))

    def test_compose_never_uses_private_or_open_tickets_as_sources(self) -> None:
        self.resolved("Membership unpaid public")
        self.resolved("Membership unpaid private", is_private=True)
        self.resolved("Membership unpaid open", status="OPN")
        with model_says() as patched:
            compose_help(self.user, TEXT, "", False)
        prompt = patched.call_args.kwargs["prompt"]
        self.assertIn("Membership unpaid public", prompt)
        self.assertNotIn("private", prompt.split("The player's draft")[0])
        self.assertNotIn("Membership unpaid open", prompt)

    def test_compose_leaves_out_tickets_of_minors_and_guardians(self) -> None:
        kid = User.objects.create_user(username="k", email="k@example.com")
        born_years_ago(kid, 15)
        parent = User.objects.create_user(username="pa", email="pa@example.com")
        Guardianship.objects.create(user=parent, player=kid.player_profile, relation="MO")
        for who, title in [(kid, "Kid membership unpaid"), (parent, "Parent membership unpaid")]:
            ticket = Ticket.objects.create(
                title=title, description="membership unpaid", created_by=who, status="RES"
            )
            TicketMessage.objects.create(ticket=ticket, sender=self.staff, message="Asha is fixed")
        self.resolved("Membership unpaid public")
        with model_says() as patched:
            compose_help(self.user, TEXT, "", False)
        prompt = patched.call_args.kwargs["prompt"]
        self.assertIn("Membership unpaid public", prompt)
        self.assertNotIn("Kid membership", prompt)
        self.assertNotIn("Parent membership", prompt)
        self.assertNotIn("Asha is fixed", prompt)

    def test_compose_blank_answer_is_none(self) -> None:
        first = self.resolved("Membership unpaid")
        with model_says(answer="  \n ", source_ticket_id=first.id):
            result = compose_help(self.user, TEXT, "", False)
        self.assertEqual((None, None), (result["answer"], result["source_ticket_id"]))

    def test_compose_only_quotes_handler_replies(self) -> None:
        ticket = self.resolved("Membership unpaid public")
        TicketMessage.objects.create(ticket=ticket, sender=self.user, message="Thanks a lot")
        TicketMessage.objects.create(
            ticket=ticket, sender=self.staff, message="Deleted reply", is_deleted=True
        )
        with model_says() as patched:
            compose_help(self.user, TEXT, "", False)
        prompt = patched.call_args.kwargs["prompt"]
        self.assertIn("Fixed it", prompt)
        self.assertNotIn("Thanks a lot", prompt)
        self.assertNotIn("Deleted reply", prompt)

    def test_compose_prompt_is_masked(self) -> None:
        self.resolved("Membership unpaid public")
        with model_says() as patched:
            compose_help(self.user, TEXT, "write to me at secret@example.com", False)
        self.assertNotIn("secret@example.com", patched.call_args.kwargs["prompt"])


@override_settings(AI_ENABLED=True, OPENROUTER_API_KEY="key")
class CreateMarksUsedTests(TestCase):
    def setUp(self) -> None:
        self.user = User.objects.create_user(username="p", email="p@example.com")
        self.other = User.objects.create_user(username="o", email="o@example.com")
        TicketCategory.objects.get_or_create(key="Payment", defaults={"name": "Payment"})
        TicketCategory.objects.get_or_create(key="Other", defaults={"name": "Other"})

    def suggestion(self, user: User) -> AISuggestion:
        return AISuggestion.objects.create(
            user=user, kind="ticket_compose", model="m", status="ok", category="Payment"
        )

    def create(self, suggestion: AISuggestion, category: str) -> None:
        client = Client()
        client.force_login(self.user)
        body = {
            "title": "Help",
            "description": "Please",
            "category": category,
            "ai_suggestion_id": suggestion.id,
        }
        response = client.post(
            "/api/ticket/", data=json.dumps(body), content_type="application/json"
        )
        self.assertEqual(201, response.status_code)
        suggestion.refresh_from_db()

    def test_create_marks_suggestion_used(self) -> None:
        taken, changed, theirs = (
            self.suggestion(self.user),
            self.suggestion(self.user),
            self.suggestion(self.other),
        )
        self.create(taken, "Payment")
        self.create(changed, "Other")
        self.create(theirs, "Payment")
        self.assertEqual([True, False, False], [taken.used, changed.used, theirs.used])

    def test_compose_endpoint(self) -> None:
        client = Client()
        client.force_login(self.user)
        with model_says(category="Payment"):
            response = client.post(
                "/api/ticket/assist/compose",
                data=json.dumps({"title": TEXT, "description": ""}),
                content_type="application/json",
            )
        self.assertEqual(200, response.status_code)
        self.assertEqual("Payment", response.json()["category"])
