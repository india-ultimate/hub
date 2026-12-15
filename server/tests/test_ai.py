import datetime
from typing import Any
from unittest import mock

import httpx
from dateutil.relativedelta import relativedelta
from django.test import TestCase, override_settings
from django.utils import timezone

from server.ai.client import AIUnavailable, complete, enabled
from server.ai.limits import allow
from server.ai.models import AISuggestion
from server.ai.privacy import involves_minor, mask
from server.core.models import Guardianship, Player, User

SCHEMA = {
    "type": "object",
    "properties": {"summary": {"type": "string"}},
    "required": ["summary"],
    "additionalProperties": False,
}
ON = override_settings(AI_ENABLED=True, OPENROUTER_API_KEY="key")


def call() -> tuple[dict[str, Any], AISuggestion]:
    return complete(
        kind="ticket_triage",
        user=None,
        ticket=None,
        system="s",
        prompt="p",
        schema_name="n",
        schema=SCHEMA,
        timeout=5,
    )


def reply(content: str, status: int = 200) -> mock.Mock:
    response = mock.Mock(status_code=status)
    response.json.return_value = {
        "choices": [{"message": {"content": content}}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7},
    }
    return response


def born_years_ago(user: User, years: int) -> Player:
    dob = timezone.now().date() - relativedelta(years=years, days=-1)
    return Player.objects.create(user=user, date_of_birth=dob)


class ClientTests(TestCase):
    def test_disabled_without_key_or_flag(self) -> None:
        for flag, key in [(False, "key"), (True, "")]:
            with (
                override_settings(AI_ENABLED=flag, OPENROUTER_API_KEY=key),
                mock.patch("httpx.post") as post,
            ):
                self.assertFalse(enabled())
                with self.assertRaises(AIUnavailable):
                    call()
                post.assert_not_called()

    @ON
    def test_request_requires_zero_retention(self) -> None:
        with mock.patch("httpx.post", return_value=reply('{"summary": "x"}')) as post:
            result, row = call()
        sent = post.call_args.kwargs
        self.assertEqual(
            sent["json"]["provider"],
            {"zdr": True, "data_collection": "deny", "require_parameters": True},
        )
        self.assertEqual(sent["json"]["model"], "anthropic/claude-haiku-5.5")
        self.assertEqual(sent["json"]["response_format"]["type"], "json_schema")
        self.assertEqual(sent["headers"]["X-OpenRouter-Title"], "India Ultimate Hub")
        self.assertEqual(result, {"summary": "x"})
        self.assertEqual((row.status, row.prompt_tokens, row.completion_tokens), ("ok", 11, 7))

    @ON
    def test_timeout_logs_failed_and_raises(self) -> None:
        with (
            mock.patch("httpx.post", side_effect=httpx.TimeoutException("slow")),
            self.assertRaises(AIUnavailable),
        ):
            call()
        self.assertEqual(list(AISuggestion.objects.values_list("status", flat=True)), ["failed"])

    @ON
    def test_non_200_and_bad_json_raise(self) -> None:
        for response in [reply("{}", 500), reply("not json"), reply("{}")]:
            with (
                mock.patch("httpx.post", return_value=response),
                self.assertRaises(AIUnavailable),
            ):
                call()
        self.assertEqual(AISuggestion.objects.filter(status="failed").count(), 3)

    @ON
    def test_odd_provider_json_raises_and_logs(self) -> None:
        not_an_object = mock.Mock(status_code=200)
        not_an_object.json.return_value = ["nope"]
        null_tokens = reply('{"summary": "x"}')
        null_tokens.json.return_value["usage"] = {"prompt_tokens": None}
        with mock.patch("httpx.post", return_value=not_an_object), self.assertRaises(AIUnavailable):
            call()
        with mock.patch("httpx.post", return_value=null_tokens):
            result, row = call()
        self.assertEqual(({"summary": "x"}, 0), (result, row.prompt_tokens))
        self.assertEqual(AISuggestion.objects.filter(status="failed").count(), 1)


class PrivacyTests(TestCase):
    def test_mask(self) -> None:
        self.assertEqual(
            mask("mail a.b@x.in or +91 98765 43210, txn 123456789012"),
            "mail [email] or [phone], txn [phone]",
        )

    def test_mask_bare_digit_runs(self) -> None:
        self.assertEqual(mask("call 1234567 or 12345678"), "call [phone] or [phone]")
        self.assertEqual(mask("room 123456 floor 12"), "room 123456 floor 12")

    def test_minor_gate(self) -> None:
        minor = User.objects.create_user(username="minor", email="m@example.com")
        born_years_ago(minor, 15)
        adult = User.objects.create_user(username="adult", email="a@example.com")
        born_years_ago(adult, 30)
        nobody = User.objects.create_user(username="nobody", email="n@example.com")
        parent = User.objects.create_user(username="parent", email="p@example.com")
        Guardianship.objects.create(user=parent, player=minor.player_profile, relation="MO")
        self.assertTrue(involves_minor(minor))
        self.assertFalse(involves_minor(adult))
        self.assertFalse(involves_minor(nobody))
        self.assertTrue(involves_minor(parent))


class LimitTests(TestCase):
    def test_caps(self) -> None:
        user = User.objects.create_user(username="u", email="u@example.com")
        for _ in range(40):
            AISuggestion.objects.create(user=user, kind="ticket_compose", status="ok")
        self.assertFalse(allow(user, "ticket_compose"))
        self.assertTrue(allow(user, "ticket_reply"))
        AISuggestion.objects.update(created_at=timezone.now() - datetime.timedelta(days=1))
        self.assertTrue(allow(user, "ticket_compose"))

    @override_settings(AI_DAILY_LIMIT=1)
    def test_global_cap(self) -> None:
        user = User.objects.create_user(username="u", email="u@example.com")
        AISuggestion.objects.create(kind="ticket_triage", status="ok")
        self.assertFalse(allow(user, "ticket_compose"))


class ApiTests(TestCase):
    def test_enabled_flag(self) -> None:
        user = User.objects.create_user(username="u", email="u@example.com")
        self.client.force_login(user)
        for flag, key in [(True, "key"), (False, "key"), (True, "")]:
            with override_settings(AI_ENABLED=flag, OPENROUTER_API_KEY=key):
                self.assertEqual(
                    {"enabled": flag and bool(key)}, self.client.get("/api/ai/enabled").json()
                )

    def test_only_the_owner_marks_a_suggestion_used(self) -> None:
        owner = User.objects.create_user(username="o", email="o@example.com")
        other = User.objects.create_user(username="x", email="x@example.com")
        row = AISuggestion.objects.create(user=owner, kind="ticket_compose", status="ok")
        url = f"/api/ai/suggestions/{row.id}/used"
        self.client.force_login(other)
        self.assertEqual(404, self.client.post(url).status_code)
        self.assertEqual(404, self.client.post("/api/ai/suggestions/99999/used").status_code)
        row.refresh_from_db()
        self.assertFalse(row.used)
        self.client.force_login(owner)
        self.assertEqual(204, self.client.post(url).status_code)
        row.refresh_from_db()
        self.assertTrue(row.used)

    def test_the_owner_marks_announcement_suggestions_used(self) -> None:
        owner = User.objects.create_user(username="o3", email="o3@example.com")
        self.client.force_login(owner)
        for kind in (AISuggestion.Kind.ANNOUNCEMENT_DRAFT, AISuggestion.Kind.ANNOUNCEMENT_HINDI):
            row = AISuggestion.objects.create(user=owner, kind=kind, status="ok")
            self.assertEqual(
                204, self.client.post(f"/api/ai/suggestions/{row.id}/used").status_code
            )
            row.refresh_from_db()
            self.assertTrue(row.used)

    def test_only_client_applied_kinds_can_be_marked_used(self) -> None:
        owner = User.objects.create_user(username="o2", email="o2@example.com")
        self.client.force_login(owner)
        for kind in (AISuggestion.Kind.TICKET_TRIAGE, AISuggestion.Kind.TICKET_REPLY):
            row = AISuggestion.objects.create(user=owner, kind=kind, status="ok")
            self.assertEqual(
                404, self.client.post(f"/api/ai/suggestions/{row.id}/used").status_code
            )
            row.refresh_from_db()
            self.assertFalse(row.used)
