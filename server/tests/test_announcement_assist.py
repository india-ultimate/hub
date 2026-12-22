from typing import Any
from unittest import mock

from django.test import TestCase, override_settings

from server.ai.client import AIUnavailable
from server.ai.models import AISuggestion
from server.announcements.assist import CheckOutput
from server.core.models import User
from server.tests.test_ai import born_years_ago

TITLE = "Zonals"
BODY = "<p>Zonals are on 4 January &amp; open to all. CLICK HERE to register.</p>"
CHECK = "/api/announcements/assist/check"


def model_says(kind: str, **fields: Any) -> Any:
    row = AISuggestion.objects.create(kind=kind, model="m", status=AISuggestion.Status.OK)
    return mock.patch(
        "server.announcements.assist.complete_json",
        return_value=(CheckOutput(**fields), row),
    )


def tip(quote: str, problem: str = "Problem.", fix: str = "Fix.") -> dict[str, str]:
    return {"quote": quote, "problem": problem, "fix": fix}


@override_settings(AI_ENABLED=True, OPENCODE_GO_API_KEY="key")
class AssistTests(TestCase):
    def setUp(self) -> None:
        self.poster = User.objects.create_user(username="p", email="p@example.com", is_staff=True)
        self.outsider = User.objects.create_user(username="o", email="o@example.com")
        self.client.force_login(self.poster)

    def check(self, title: str = TITLE, html: str = BODY) -> Any:
        return self.client.post(CHECK, {"title": title, "html": html}, "application/json")

    def test_check_requires_poster(self) -> None:
        self.client.force_login(self.outsider)
        with mock.patch("server.announcements.assist.complete_json") as complete:
            self.assertEqual(403, self.check().status_code)
        complete.assert_not_called()
        self.client.force_login(self.poster)
        with model_says("announcement_check", suggestions=[]):
            self.assertEqual(200, self.check().status_code)

    def test_check_rejects_bad_sizes(self) -> None:
        self.assertEqual(422, self.check(html="").status_code)
        self.assertEqual(422, self.check(title="t" * 201).status_code)
        self.assertEqual(422, self.check(html="x" * 60001).status_code)
        with mock.patch("server.announcements.assist.complete_json") as complete:
            body = self.check(html="<p>" + "a" * 8001 + "</p>").json()
        complete.assert_not_called()
        self.assertEqual((False, "too_long"), (body["available"], body["reason"]))

    def test_check_unavailable_reasons(self) -> None:
        minor = User.objects.create_user(username="m", email="m@example.com", is_staff=True)
        born_years_ago(minor, 15)
        capped = User.objects.create_user(username="c", email="c@example.com", is_staff=True)
        AISuggestion.objects.bulk_create(
            [AISuggestion(user=capped, kind="announcement_check", status="ok")] * 20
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
                mock.patch("server.announcements.assist.complete_json") as complete,
            ):
                body = self.check().json()
            complete.assert_not_called()
            self.assertEqual(
                {"available": False, "reason": reason, "suggestion_id": None}.items(),
                {k: body[k] for k in ("available", "reason", "suggestion_id")}.items(),
            )
        self.client.force_login(self.poster)
        with mock.patch("server.announcements.assist.complete_json", side_effect=AIUnavailable):
            self.assertEqual("failed", self.check().json()["reason"])

    def test_check_sends_title_and_body(self) -> None:
        with model_says("announcement_check", suggestions=[]) as complete:
            body = self.check().json()
        kwargs = complete.call_args.kwargs
        self.assertIsNone(kwargs["ticket"])
        self.assertIn("Title: Zonals", kwargs["prompt"])
        self.assertIn(BODY, kwargs["prompt"])
        self.assertEqual(
            {
                "available": True,
                "reason": None,
                "suggestion_id": AISuggestion.objects.get().id,
                "suggestions": [],
            },
            body,
        )

    def test_check_keeps_only_suggestions_that_quote_the_announcement(self) -> None:
        suggestions = [
            tip("CLICK  HERE", "Link text says nothing.", "Name where the link goes."),
            tip("", "No venue.", "Add the venue."),
            tip("4 January & open", "x" * 400, "y" * 400),
            tip("Zonals", "Short headline.", "Say what and when."),
            tip("registration closes Friday", "Made up.", "Nothing."),
            tip("Zonals are on", "  ", "Blank problem."),
            tip("to register", "Six.", "Too many."),
            tip("open to all", "Seven.", "Too many."),
        ]
        with model_says("announcement_check", suggestions=suggestions):
            body = self.check().json()
        self.assertEqual(
            [
                tip("CLICK HERE", "Link text says nothing.", "Name where the link goes."),
                tip("", "No venue.", "Add the venue."),
                tip("4 January & open", "x" * 300, "y" * 300),
                tip("Zonals", "Short headline.", "Say what and when."),
                tip("to register", "Six.", "Too many."),
            ],
            body["suggestions"],
        )

    def test_check_drops_a_quote_too_short_to_point_at_anything(self) -> None:
        with model_says("announcement_check", suggestions=[tip("a"), tip("on"), tip("Zon")]):
            body = self.check().json()
        self.assertEqual(["Zon"], [s["quote"] for s in body["suggestions"]])

    def test_check_tells_busy_and_blocked_from_failed(self) -> None:
        for message, reason in (
            ("busy", "busy"),
            ("blocked_pii", "blocked"),
            ("model returned 500", "failed"),
        ):
            with mock.patch(
                "server.announcements.assist.complete_json", side_effect=AIUnavailable(message)
            ):
                self.assertEqual(reason, self.check().json()["reason"])

    def test_check_matches_quotes_across_blocks_and_entities(self) -> None:
        html = "<p>Fees &amp; dates</p><ul><li>Fee 500</li><li>Date 14 March</li></ul>a<br>b"
        suggestions = [
            tip("Fee 500 Date 14 March"),
            tip("Fees &amp; dates"),
            tip("a b"),
            tip("Fee 500Date"),
        ]
        with model_says("announcement_check", suggestions=suggestions):
            body = self.check(html=html).json()
        self.assertEqual(
            ["Fee 500 Date 14 March", "Fees & dates", "a b"],
            [s["quote"] for s in body["suggestions"]],
        )

    def test_check_fails_when_every_quote_is_made_up(self) -> None:
        with model_says("announcement_check", suggestions=[tip("Not in the text")]):
            body = self.check().json()
        self.assertEqual((False, "failed"), (body["available"], body["reason"]))

    def test_check_accepts_heavy_markup(self) -> None:
        html = '<p class="x">' + "a" * 100 + "</p>" * 1 + '<table class="y"></table>' * 2000
        with model_says("announcement_check", suggestions=[]):
            self.assertEqual(200, self.check(html=html).status_code)
