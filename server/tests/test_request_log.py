from typing import TYPE_CHECKING
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, SuspiciousOperation
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.test import Client, RequestFactory, TestCase

from server.core.models import Team
from server.middleware import RequestLogMiddleware, request_message
from server.tests.base import create_event
from server.tournament.models import Match, Tournament

if TYPE_CHECKING:
    from django.test.client import _MonkeyPatchedWSGIResponse


def run(request: HttpRequest, response: HttpResponse) -> HttpResponse:
    return RequestLogMiddleware(lambda _: response)(request)


class RequestLogTest(TestCase):
    def setUp(self) -> None:
        self.user = get_user_model().objects.create_user(
            username="staff@example.com", email="staff@example.com", is_staff=True
        )
        self.factory = RequestFactory()

    def test_signed_in_refusal_logs_account_and_reason(self) -> None:
        tournament = Tournament.objects.create(event=create_event("Nationals"))
        match = Match.objects.create(
            tournament=tournament,
            team_1=Team.objects.create(name="A"),
            team_2=Team.objects.create(name="B"),
            status=Match.Status.SCHEDULED,
            sequence_number=1,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
        )
        self.client.force_login(self.user)

        with self.assertLogs("server.requests", "WARNING") as logs:
            response = self.client.post(
                f"/api/match/{match.id}/stats",
                data={"initial_possession_team_id": match.team_1_id},
                content_type="application/json",
            )

        self.assertEqual(response.status_code, 401)
        [line] = logs.output
        self.assertIn("refused status=401", line)
        self.assertIn(f"user={self.user.pk}", line)
        self.assertIn(f"method=POST path=/api/match/{match.id}/stats", line)
        self.assertIn(
            'message="Only tournament volunteers can start stats. Ask a tournament director to add you as a volunteer."',
            line,
        )
        self.assertNotIn("staff@example.com", line)

    def test_token_in_path_not_logged(self) -> None:
        self.client.force_login(self.user)
        with self.assertLogs("server.requests", "WARNING") as logs:
            response = self.client.get("/api/guardians/link/s3cretlinktoken")
        self.assertEqual(response.status_code, 404)
        [line] = logs.output
        self.assertNotIn("s3cretlinktoken", line)
        self.assertIn("path=/api/guardians/link/<token> ", line)

    def test_signed_out_4xx_not_logged(self) -> None:
        with self.assertNoLogs("server.requests"):
            response = self.client.get("/api/me")
        self.assertEqual(response.status_code, 401)

    def test_signed_out_5xx_logged(self) -> None:
        request = self.factory.get("/api/thing")
        request.user = AnonymousUser()
        with self.assertLogs("server.requests", "WARNING") as logs:
            run(request, HttpResponse(status=500))
        [line] = logs.output
        self.assertIn("failed status=500 user=- method=GET path=/api/thing", line)

    def test_query_string_dropped(self) -> None:
        request = self.factory.get("/api/players?email=someone@example.com")
        request.user = self.user
        with self.assertLogs("server.requests", "WARNING") as logs:
            run(request, JsonResponse({"message": "No"}, status=403))
        [line] = logs.output
        self.assertIn("path=/api/players ", line)
        self.assertNotIn("someone@example.com", line)

    def test_path_cannot_add_a_line(self) -> None:
        request = self.factory.get("/api/x%0Afailed%20status=500")
        request.user = self.user
        with self.assertLogs("server.requests", "WARNING") as logs:
            run(request, JsonResponse({"message": "No"}, status=403))
        [line] = logs.output
        self.assertNotIn("\n", line)
        self.assertIn("path=/api/x\\nfailed status=500 ", line)

    def test_message_stays_one_line(self) -> None:
        text = request_message(JsonResponse({"message": 'a\nb "c"'}, status=400))
        self.assertEqual(text, 'a\\nb \\"c\\"')
        long = request_message(JsonResponse({"message": "x" * 400}, status=400))
        self.assertEqual(long, "x" * 300)

    def test_422_detail_joined(self) -> None:
        body = {
            "detail": [
                {"loc": ["body", "details", "name"], "msg": "field required"},
                {"loc": ["query", "x"], "msg": "bad"},
            ]
        }
        self.assertEqual(
            request_message(JsonResponse(body, status=422)), "name: field required; x: bad"
        )

    def test_non_json_has_no_message(self) -> None:
        self.assertIsNone(request_message(HttpResponse("<html>", status=502)))

    def test_anonymous_request_adds_no_query(self) -> None:
        with self.assertNumQueries(0):
            response = self.client.get("/no-such-page-at-all/")
        self.assertEqual(response.status_code, 404)

    def test_sentry_user_is_id_only(self) -> None:
        self.client.force_login(self.user)
        with patch("server.middleware.sentry_sdk.set_user") as set_user:
            self.client.get("/api/me")
        set_user.assert_called_once_with({"id": self.user.pk})


class ApiCrashTest(TestCase):
    def setUp(self) -> None:
        self.user = get_user_model().objects.create_user(username="c@example.com")
        self.client.force_login(self.user)

    def crash(self, event_id: str | None) -> "_MonkeyPatchedWSGIResponse":
        with (
            patch("server.api.Event.objects.get", side_effect=RuntimeError("db secret")),
            patch("server.api.sentry_sdk.capture_exception", return_value=event_id),
            self.assertLogs("server.api", "WARNING"),
        ):
            return self.client.get("/api/me/access?tournament_slug=x")

    def test_api_crash_returns_message_with_reference(self) -> None:
        response = self.crash("abc123")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(
            response.json(),
            {"message": "Something went wrong on Hub's side. We've been told. Reference: abc123"},
        )
        self.assertNotIn(b"db secret", response.content)

    def test_api_crash_without_sentry_has_no_reference(self) -> None:
        response = self.crash(None)
        self.assertEqual(
            response.json()["message"], "Something went wrong on Hub's side. We've been told."
        )

    def test_client_errors_raised_in_django_keep_their_status(self) -> None:
        for exc, status in [(SuspiciousOperation("x"), 400), (PermissionDenied(), 403)]:
            with patch("server.api.Event.objects.get", side_effect=exc):
                response = self.client.get("/api/me/access?tournament_slug=x")
            self.assertEqual(response.status_code, status)
            self.assertIn("message", response.json())

    def test_csrf_refusal_says_reload(self) -> None:
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        bodies = {"/api/match/1/stats": {}, "/api/login": {"username": "u", "password": "p"}}
        for path, body in bodies.items():
            response = client.post(path, data=body, content_type="application/json")
            self.assertEqual(response.status_code, 403, path)
            self.assertEqual(
                response.json()["message"],
                "Your session needs a refresh. Reload the page and try again.",
            )

    def test_validation_errors_still_422(self) -> None:
        response = self.client.post(
            "/api/match/1/stats", data={"initial_ratio": 5}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 422)
        self.assertIn("detail", response.json())


class StartStatsTwiceTest(TestCase):
    def test_second_start_says_stats_already_started(self) -> None:
        volunteer = get_user_model().objects.create_user(username="v@example.com")
        tournament = Tournament.objects.create(event=create_event("Nationals"))
        tournament.volunteers.add(volunteer)
        match = Match.objects.create(
            tournament=tournament,
            team_1=Team.objects.create(name="A"),
            team_2=Team.objects.create(name="B"),
            status=Match.Status.SCHEDULED,
            sequence_number=1,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
        )
        self.client.force_login(volunteer)

        def start() -> "_MonkeyPatchedWSGIResponse":
            return self.client.post(
                f"/api/match/{match.id}/stats",
                data={"initial_possession_team_id": match.team_1_id, "initial_ratio": "MALE"},
                content_type="application/json",
            )

        first = start()
        self.assertEqual(first.status_code, 200, first.content)
        again = start()
        self.assertEqual(again.status_code, 400)
        self.assertEqual(
            again.json()["message"],
            "Stats for this match have already started. Close this and tap Edit Stats.",
        )
