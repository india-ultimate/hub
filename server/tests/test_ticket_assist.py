import json
from typing import Any
from unittest import mock

from django.test import Client, TestCase, override_settings

from server.ai.models import AISuggestion
from server.core.models import User
from server.tests.test_ai import born_years_ago
from server.ticket.assist import ComposeOutput, compose_help
from server.ticket.models import TicketCategory

TEXT = "I paid for my membership but it still shows as unpaid"


def model_says(**fields: Any) -> Any:
    result = ComposeOutput(**{"category": None, **fields})
    row = AISuggestion.objects.create(
        kind="ticket_compose", model="m", status=AISuggestion.Status.OK
    )
    return mock.patch("server.ticket.assist.complete_json", return_value=(result, row))


@override_settings(AI_ENABLED=True, OPENCODE_GO_API_KEY="key")
class ComposeTests(TestCase):
    def setUp(self) -> None:
        self.user = User.objects.create_user(username="p", email="p@example.com")
        TicketCategory.objects.get_or_create(key="Payment", defaults={"name": "Payment"})
        TicketCategory.objects.update_or_create(
            key="retired-cat", defaults={"name": "Retired for test", "is_retired": True}
        )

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
                mock.patch("server.ticket.assist.complete_json") as complete,
            ):
                result = compose_help(user, text, "", private)
            self.assertFalse(result["available"])
            complete.assert_not_called()
        with (
            mock.patch("server.ticket.assist.allow", return_value=False),
            mock.patch("server.ticket.assist.complete_json") as complete,
        ):
            self.assertFalse(compose_help(self.user, TEXT, "", False)["available"])
        complete.assert_not_called()

    def test_compose_suggests_active_category_only(self) -> None:
        for key, expected in [("Payment", "Payment"), ("retired-cat", None), ("nope", None)]:
            with model_says(category=key):
                result = compose_help(self.user, TEXT, "", False)
            self.assertEqual(expected, result["category"])
            self.assertTrue(result["available"])


@override_settings(AI_ENABLED=True, OPENCODE_GO_API_KEY="key")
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
