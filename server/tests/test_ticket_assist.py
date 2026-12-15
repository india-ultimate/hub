import datetime
import json
from typing import Any
from unittest import mock

from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from server.ai.client import AIUnavailable
from server.ai.models import AISuggestion
from server.core.models import Guardianship, Team, User
from server.registration.models import RosterEntry
from server.season.models import Season
from server.subscription.models import Subscription
from server.task.models import Task
from server.tests.test_ai import born_years_ago
from server.ticket.assist import compose_help, run_triage
from server.ticket.models import Ticket, TicketCategory, TicketMessage, TicketTriage
from server.tournament.models import Event, Registration
from server.transaction.models import RazorpayTransaction
from server.utils import today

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


def triage_says(**fields: Any) -> Any:
    result = {
        "summary": "Unpaid membership",
        "language": "en",
        "translation": "",
        "category": None,
        **fields,
    }
    row = AISuggestion.objects.create(
        kind="ticket_triage", model="m", status=AISuggestion.Status.OK
    )
    return mock.patch("server.ticket.assist.complete", return_value=(result, row))


@override_settings(AI_ENABLED=True, OPENROUTER_API_KEY="key")
class TriageTests(TestCase):
    def setUp(self) -> None:
        self.user = User.objects.create_user(username="p", email="p@example.com")
        self.other = User.objects.create_user(username="o", email="o@example.com")
        self.staff = User.objects.create_user(username="s", email="s@example.com", is_staff=True)
        TicketCategory.objects.get_or_create(key="Payment", defaults={"name": "Payment"})
        TicketCategory.objects.get_or_create(key="Other", defaults={"name": "Other"})
        TicketCategory.objects.update_or_create(
            key="retired-cat", defaults={"name": "Retired for test", "is_retired": True}
        )

    def api(self, user: User, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        client = Client()
        client.force_login(user)
        return getattr(client, method)(
            f"/api/ticket/{path}",
            data=json.dumps(body) if body is not None else None,
            content_type="application/json",
        )

    def create(self, user: User, **extra: Any) -> Any:
        body = {"title": "Help", "description": "Please", **extra}
        with self.captureOnCommitCallbacks(execute=True):
            return self.api(user, "post", "", body)

    def tasks(self) -> list[Task]:
        return list(Task.objects.filter(type="TICKET_TRIAGE"))

    def test_public_ticket_creation_queues_triage(self) -> None:
        response = self.create(self.user)
        self.assertEqual(201, response.status_code)
        self.assertEqual([{"ticket_id": response.json()["id"]}], [t.data for t in self.tasks()])

    def test_triage_not_queued_when_gated(self) -> None:
        minor = User.objects.create_user(username="m", email="m@example.com")
        born_years_ago(minor, 15)
        self.create(self.user, is_private=True)
        self.create(minor)
        with override_settings(AI_ENABLED=False):
            self.create(self.user)
        self.assertEqual([], self.tasks())

    def test_ticket_creation_survives_ai_outage(self) -> None:
        response = self.create(self.user)
        self.assertEqual(201, response.status_code)
        task = self.tasks()[0]
        with mock.patch("server.ticket.assist.complete", side_effect=AIUnavailable("down")):
            task.run_task()
        task.refresh_from_db()
        self.assertIsNotNone(task.failed_at)
        self.assertFalse(TicketTriage.objects.exists())

    def ticket(self, **extra: Any) -> Ticket:
        return Ticket.objects.create(
            title="Help", description="Please", created_by=self.user, **extra
        )

    def test_run_triage_stores_summary_translation(self) -> None:
        ticket = self.ticket()
        cases = [
            (
                {"language": "hi", "translation": "My payment failed", "category": "Payment"},
                "My payment failed",
                "Payment",
            ),
            ({"language": "en", "translation": "Same text"}, "", None),
            ({"category": "nope"}, "", None),
            ({"category": "retired-cat"}, "", None),
        ]
        for fields, translation, category in cases:
            with triage_says(**fields):
                result = run_triage({"ticket_id": ticket.id})
            self.assertEqual({"ticket_id": ticket.id, "status": "ok"}, result)
            triage = TicketTriage.objects.get(ticket=ticket)
            self.assertEqual((translation, category), (triage.translation, triage.category))
            self.assertIsNotNone(triage.suggestion)
        self.assertEqual(1, TicketTriage.objects.count())

    def test_run_triage_skips_closed_gates(self) -> None:
        private, public = self.ticket(is_private=True), self.ticket()
        with mock.patch("server.ticket.assist.complete") as complete:
            self.assertEqual("skipped", run_triage({"ticket_id": private.id})["status"])
            with override_settings(AI_ENABLED=False):
                self.assertEqual("skipped", run_triage({"ticket_id": public.id})["status"])
            self.assertEqual("skipped", run_triage({"ticket_id": 0})["status"])
        complete.assert_not_called()

    def test_run_triage_prompt_is_masked_and_attributed(self) -> None:
        ticket = Ticket.objects.create(
            title="Mail a@b.com", description="Call +91 98765 43210", created_by=self.user
        )
        with triage_says() as patched:
            run_triage({"ticket_id": ticket.id})
        kwargs = patched.call_args.kwargs
        self.assertNotIn("a@b.com", kwargs["prompt"])
        self.assertNotIn("98765", kwargs["prompt"])
        self.assertEqual((self.user, ticket), (kwargs["user"], kwargs["ticket"]))

    def test_triage_visible_only_to_handlers(self) -> None:
        ticket = self.ticket()
        TicketTriage.objects.create(
            ticket=ticket, summary="Short", language="en", category="Payment"
        )
        for user, expected in [(self.staff, "Short"), (self.user, None), (self.other, None)]:
            detail = self.api(user, "get", str(ticket.id)).json()
            listed = self.api(user, "get", "").json()["items"][0]
            for payload in (detail, listed):
                got = payload["triage"]
                self.assertEqual(expected, got and got["summary"])
        self.assertEqual(
            "Payment", self.api(self.staff, "get", str(ticket.id)).json()["triage"]["category_name"]
        )

    def test_creator_edit_requeues_triage(self) -> None:
        ticket = self.ticket()
        with self.captureOnCommitCallbacks(execute=True):
            self.api(self.user, "put", str(ticket.id), {"description": "Changed"})
            self.api(self.staff, "put", str(ticket.id), {"status": "PRG"})
            self.api(self.user, "put", str(ticket.id), {"description": "Changed again"})
        self.assertEqual(2, len(self.tasks()))

    def test_applying_suggested_category_marks_used(self) -> None:
        ticket = self.ticket()
        row = AISuggestion.objects.create(kind="ticket_triage", model="m", status="ok")
        TicketTriage.objects.create(
            ticket=ticket, summary="s", language="en", category="Payment", suggestion=row
        )
        self.api(self.staff, "put", str(ticket.id), {"category": "Other"})
        row.refresh_from_db()
        self.assertFalse(row.used)
        self.api(self.staff, "put", str(ticket.id), {"category": "Payment"})
        row.refresh_from_db()
        self.assertTrue(row.used)

    def test_list_query_count_ignores_triaged_ticket_count(self) -> None:
        keys = ["Payment", "Other", "Payment", "Other", "Payment"]

        def queries_with(count: int) -> int:
            Ticket.objects.all().delete()
            for key in keys[:count]:
                TicketTriage.objects.create(
                    ticket=self.ticket(), summary="s", language="en", category=key
                )
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(200, self.api(self.staff, "get", "").status_code)
            return len(queries)

        self.assertEqual(queries_with(2), queries_with(5))


def reply_says(draft: str = "Hi, we will check.") -> Any:
    row = AISuggestion.objects.create(kind="ticket_reply", model="m", status=AISuggestion.Status.OK)
    return mock.patch("server.ticket.assist.complete", return_value=({"draft": draft}, row))


@override_settings(AI_ENABLED=True, OPENROUTER_API_KEY="key")
class ReplyTests(TestCase):
    def setUp(self) -> None:
        self.user = User.objects.create_user(
            username="p@example.com", email="p@example.com", first_name="Asha"
        )
        self.other = User.objects.create_user(username="o", email="o@example.com")
        self.staff = User.objects.create_user(username="s", email="s@example.com", is_staff=True)
        TicketCategory.objects.get_or_create(key="Payment", defaults={"name": "Payment"})
        self.ticket = Ticket.objects.create(
            title="Unpaid", description="Paid but unpaid", created_by=self.user
        )

    def reply(self, user: User, ticket: Ticket | None = None) -> Any:
        client = Client()
        client.force_login(user)
        return client.post(f"/api/ticket/{(ticket or self.ticket).id}/assist/reply")

    def test_reply_requires_handler(self) -> None:
        with reply_says():
            self.assertEqual(404, self.reply(self.other, self.private()).status_code)
            self.assertEqual(403, self.reply(self.other).status_code)
            self.assertEqual(403, self.reply(self.user).status_code)
            response = self.reply(self.staff)
        self.assertEqual(200, response.status_code)
        self.assertEqual("Hi, we will check.", response.json()["draft"])
        row = AISuggestion.objects.get(id=response.json()["suggestion_id"])
        self.assertEqual("ticket_reply", row.kind)

    def private(self) -> Ticket:
        return Ticket.objects.create(
            title="P", description="d", created_by=self.user, is_private=True
        )

    def test_reply_unavailable_for_private_and_minor(self) -> None:
        kid = User.objects.create_user(username="k", email="k@example.com")
        born_years_ago(kid, 15)
        kid_ticket = Ticket.objects.create(title="K", description="d", created_by=kid)
        cases = [(self.private(), "private"), (kid_ticket, "minor")]
        for ticket, reason in cases:
            with mock.patch("server.ticket.assist.complete") as complete:
                body = self.reply(self.staff, ticket).json()
            self.assertEqual({"available": False, "reason": reason}, _slim(body))
            complete.assert_not_called()
        with override_settings(AI_ENABLED=False), mock.patch("server.ticket.assist.complete") as c:
            self.assertEqual("off", self.reply(self.staff).json()["reason"])
        c.assert_not_called()
        with (
            mock.patch("server.ticket.assist.allow", return_value=False),
            mock.patch("server.ticket.assist.complete") as complete,
        ):
            self.assertEqual("limit", self.reply(self.staff).json()["reason"])
        complete.assert_not_called()

    def test_reply_prompt_has_facts_thread_and_sources(self) -> None:
        player = born_years_ago(self.user, 30)
        player.phone = "+91 98765 43210"
        player.save()
        season = Season.objects.get(name="Season 2026-2027")
        Subscription.objects.create(
            player=player,
            season=season,
            start_date=season.start_date,
            end_date=season.end_date,
        )
        day = today() + datetime.timedelta(days=30)
        event = Event.objects.create(
            title="Nationals",
            start_date=day,
            end_date=day,
            team_registration_start_date=day,
            team_registration_end_date=day,
            player_registration_start_date=day,
            player_registration_end_date=day,
            location="Pune",
        )
        RosterEntry.objects.create(
            event=event, team=Team.objects.create(name="Kites"), player=player
        )
        Registration.objects.create(
            event=event, team=Team.objects.create(name="Hawks"), player=player
        )
        RazorpayTransaction.objects.create(
            order_id="order_1",
            amount=74950,
            currency="INR",
            user=self.user,
            status="completed",
            type="annual-subscription",
        )
        TicketMessage.objects.create(
            ticket=self.ticket, sender=self.user, message="Mail me at asha@example.com"
        )
        TicketMessage.objects.create(
            ticket=self.ticket, sender=self.user, message="deleted-note-zq", is_deleted=True
        )
        old = Ticket.objects.create(
            title="Unpaid membership",
            description="Paid but unpaid",
            created_by=self.other,
            status="RES",
        )
        TicketMessage.objects.create(ticket=old, sender=self.staff, message="Sorted it out")
        with reply_says() as patched:
            self.reply(self.staff)
        kwargs = patched.call_args.kwargs
        prompt = kwargs["prompt"]
        self.assertIn("Membership", prompt)
        self.assertIn("₹749.50", prompt)
        self.assertIn("Completed", prompt)
        self.assertIn("Kites", prompt)
        self.assertIn("On the roster of Hawks for Nationals", prompt)
        self.assertIn("Mail me at", prompt)
        self.assertNotIn("deleted-note-zq", prompt)
        self.assertIn("Sorted it out", prompt)
        for secret in ("asha@example.com", "p@example.com", "98765"):
            self.assertNotIn(secret, prompt)
        self.assertEqual((self.staff, self.ticket), (kwargs["user"], kwargs["ticket"]))
        self.assertEqual("ticket_reply", kwargs["kind"])

    def test_reply_thread_is_capped(self) -> None:
        for number in range(15):
            TicketMessage.objects.create(
                ticket=self.ticket, sender=self.user, message=f"line-{number:02d}"
            )
        with reply_says() as patched:
            self.reply(self.staff)
        prompt = patched.call_args.kwargs["prompt"]
        self.assertNotIn("line-02", prompt)
        self.assertIn("line-03", prompt)
        self.assertLess(prompt.index("line-03"), prompt.index("line-14"))

    def test_reply_thread_leaves_out_minors(self) -> None:
        kid = User.objects.create_user(username="k", email="k@example.com")
        born_years_ago(kid, 15)
        TicketMessage.objects.create(ticket=self.ticket, sender=kid, message="kid-says-hello")
        TicketMessage.objects.create(ticket=self.ticket, sender=self.other, message="adult-says")
        with reply_says() as patched:
            self.reply(self.staff)
        prompt = patched.call_args.kwargs["prompt"]
        self.assertNotIn("kid-says-hello", prompt)
        self.assertIn("adult-says", prompt)

    def test_reply_for_user_without_player_profile(self) -> None:
        with reply_says() as patched:
            response = self.reply(self.staff)
        self.assertIn("no player profile", patched.call_args.kwargs["prompt"].lower())
        self.assertTrue(response.json()["available"])

    def test_reply_failure_returns_unavailable(self) -> None:
        with mock.patch("server.ticket.assist.complete", side_effect=AIUnavailable("x")):
            response = self.reply(self.staff)
        self.assertEqual(200, response.status_code)
        self.assertEqual({"available": False, "reason": "failed"}, _slim(response.json()))

    def test_message_marks_suggestion_used(self) -> None:
        other_ticket = Ticket.objects.create(title="T", description="d", created_by=self.user)

        def suggestion(user: User, ticket: Ticket, kind: str = "ticket_reply") -> AISuggestion:
            return AISuggestion.objects.create(
                user=user, ticket=ticket, kind=kind, model="m", status="ok"
            )

        mine = suggestion(self.staff, self.ticket)
        theirs = [
            suggestion(self.other, self.ticket),
            suggestion(self.staff, other_ticket),
            suggestion(self.staff, self.ticket, "ticket_triage"),
        ]
        client = Client()
        client.force_login(self.staff)
        for row in [*theirs, mine]:
            response = client.post(
                f"/api/ticket/{self.ticket.id}/message",
                data={
                    "message_details": json.dumps({"message": "Hello", "ai_suggestion_id": row.id})
                },
            )
            self.assertEqual(201, response.status_code)
        for row in [*theirs, mine]:
            row.refresh_from_db()
        self.assertEqual([False, False, False, True], [r.used for r in [*theirs, mine]])


def _slim(body: dict[str, Any]) -> dict[str, Any]:
    return {key: body[key] for key in ("available", "reason")}
