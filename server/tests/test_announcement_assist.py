from typing import Any
from unittest import mock

from django.test import TestCase, override_settings

from server.ai.client import AIUnavailable
from server.ai.models import AISuggestion
from server.ai.privacy import protect, restore
from server.core.models import User
from server.tests.test_ai import born_years_ago

NOTES = "Zonals are on 4 January at the club. Write to a@b.in with questions."
DRAFT = "/api/announcements/assist/draft"
HINDI = "/api/announcements/assist/hindi"


def model_says(kind: str, **fields: Any) -> Any:
    row = AISuggestion.objects.create(kind=kind, model="m", status=AISuggestion.Status.OK)
    return mock.patch("server.announcements.assist.complete", return_value=(fields, row))


@override_settings(AI_ENABLED=True, OPENROUTER_API_KEY="key")
class AssistTests(TestCase):
    def setUp(self) -> None:
        self.poster = User.objects.create_user(username="p", email="p@example.com", is_staff=True)
        self.outsider = User.objects.create_user(username="o", email="o@example.com")
        self.client.force_login(self.poster)

    def draft(self, notes: str = NOTES) -> Any:
        return self.client.post(DRAFT, {"notes": notes, "type": "competitions"}, "application/json")

    def test_protect_round_trips_contacts(self) -> None:
        text = "Mail a@b.in or +91 98765 43210"
        protected, tokens = protect(text)
        self.assertEqual("Mail ⟦1⟧ or ⟦2⟧", protected)
        self.assertEqual({"⟦1⟧": "a@b.in", "⟦2⟧": "+91 98765 43210"}, tokens)
        self.assertEqual(text, restore(protected, tokens))

    def test_protect_leaves_short_numbers_and_reuses_tokens(self) -> None:
        protected, tokens = protect("Fee 1500. a@b.in or a@b.in")
        self.assertEqual("Fee 1500. ⟦1⟧ or ⟦1⟧", protected)
        self.assertEqual({"⟦1⟧": "a@b.in"}, tokens)

    def test_protect_leaves_dates_alone(self) -> None:
        text = "On 2026-03-14, 14-03-2026 or 14/03/2026 call 98765 43210 or a@b.in"
        protected, tokens = protect(text)
        self.assertEqual("On 2026-03-14, 14-03-2026 or 14/03/2026 call ⟦2⟧ or ⟦1⟧", protected)
        self.assertEqual(text, restore(protected, tokens))

    def test_protect_masks_numbers_that_only_look_like_dates(self) -> None:
        protected, tokens = protect("Call 98-76-5432 or 1234-56-78")
        self.assertEqual("Call ⟦1⟧ or ⟦2⟧", protected)
        self.assertEqual({"⟦1⟧": "98-76-5432", "⟦2⟧": "1234-56-78"}, tokens)

    def test_dropped_and_unknown_tokens_leave_clean_output(self) -> None:
        with model_says("announcement_draft", title="Hello ⟦9⟧", html="<p>Call ⟦9⟧ now</p>"):
            body = self.draft().json()
        self.assertEqual("Hello", body["title"])
        self.assertNotIn("⟦", body["html"])

    def test_draft_requires_poster(self) -> None:
        self.client.force_login(self.outsider)
        with mock.patch("server.announcements.assist.complete") as complete:
            self.assertEqual(403, self.draft().status_code)
            self.assertEqual(
                403, self.client.post(HINDI, {"html": "<p>Hi</p>"}, "application/json").status_code
            )
        complete.assert_not_called()
        self.client.force_login(self.poster)
        with model_says("announcement_draft", title="T", html="<p>x</p>"):
            self.assertEqual(200, self.draft().status_code)
        with model_says("announcement_hindi", html="<p>x</p>"):
            response = self.client.post(HINDI, {"html": "<p>Hi</p>"}, "application/json")
        self.assertEqual(200, response.status_code)

    def test_draft_rejects_bad_sizes(self) -> None:
        self.assertEqual(422, self.draft("short").status_code)
        self.assertEqual(422, self.draft("x" * 2001).status_code)
        self.assertEqual(
            422, self.client.post(HINDI, {"html": "x" * 20001}, "application/json").status_code
        )

    def test_draft_unavailable_reasons(self) -> None:
        minor = User.objects.create_user(username="m", email="m@example.com", is_staff=True)
        born_years_ago(minor, 15)
        capped = User.objects.create_user(username="c", email="c@example.com", is_staff=True)
        AISuggestion.objects.bulk_create(
            [AISuggestion(user=capped, kind="announcement_draft", status="ok")] * 20
        )
        cases = [
            (self.poster, {"AI_ENABLED": False}, "off"),
            (minor, {}, "minor"),
            (capped, {}, "limit"),
        ]
        for user, overrides, reason in cases:
            self.client.force_login(user)
            with (
                override_settings(**overrides),
                mock.patch("server.announcements.assist.complete") as complete,
            ):
                body = self.draft().json()
            complete.assert_not_called()
            self.assertEqual(
                {"available": False, "reason": reason, "suggestion_id": None}.items(),
                {k: body[k] for k in ("available", "reason", "suggestion_id")}.items(),
            )
        self.client.force_login(self.poster)
        with mock.patch("server.announcements.assist.complete", side_effect=AIUnavailable):
            self.assertEqual("failed", self.draft().json()["reason"])

    def test_draft_keeps_contacts_and_cleans_html(self) -> None:
        with model_says(
            "announcement_draft", title="T" * 300, html="<p>Write to ⟦1⟧</p><script>x</script>"
        ) as complete:
            body = self.draft().json()
        prompt = complete.call_args.kwargs["prompt"]
        self.assertIn("⟦1⟧", prompt)
        self.assertNotIn("a@b.in", prompt)
        self.assertIsNone(complete.call_args.kwargs["ticket"])
        self.assertTrue(body["available"])
        self.assertEqual("<p>Write to a@b.in</p>", body["html"])
        self.assertEqual(200, len(body["title"]))
        self.assertEqual(body["suggestion_id"], AISuggestion.objects.get().id)

    def test_hindi_keeps_tokens_and_links(self) -> None:
        html = '<p>Write to a@b.in or <a href="https://x.in/a?b=1">link</a></p>'
        with model_says(
            "announcement_hindi", html='<p>⟦1⟧ <a href="https://x.in/a?b=1">लिंक</a></p>'
        ) as complete:
            body = self.client.post(HINDI, {"html": html}, "application/json").json()
        self.assertNotIn("a@b.in", complete.call_args.kwargs["prompt"])
        self.assertIn("https://x.in/a?b=1", complete.call_args.kwargs["prompt"])
        self.assertIn('href="https://x.in/a?b=1"', body["html"])
        self.assertIn("a@b.in", body["html"])
        self.assertNotIn("⟦", body["html"])
