"""Who sees which part of the AI reply, and what its buttons do."""

import datetime
import json
from collections.abc import Callable
from typing import Any
from unittest import mock

from django.core import mail
from django.db import connection
from django.db.models import QuerySet
from django.test import Client, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from server.committee.models import Committee, Role, TicketRoute
from server.core.models import User
from server.duplicates.players.merge import merge_accounts
from server.task.manager import TaskManager
from server.task.models import Task
from server.tests.test_mcp_auth import make_token
from server.tests.test_mcp_invitations import McpToolCase
from server.tests.test_ticket_api import TicketTestCase, make_user
from server.tests.utils import sent_emails
from server.ticket.models import Ticket, TicketAIReply, TicketCategory, TicketMessage
from server.ticket.reminders import overdue_by_recipient
from server.ticket.stats import ticket_stats
from server.utils import today

PUBLIC = "Anyone can read this."
PRIVATE = "Your payment went through."
GUIDE = {
    "id": "guide",
    "label": "Hub guide",
    "kind": "general",
    "url": "/about",
    "public": True,
}
MINE = {"id": "t1", "label": "Your payments", "kind": "personal", "url": "/dashboard"}
RUN = {
    "lookups": 2,
    "seconds": 3.5,
    "tokens": 100,
    "checks": {"secret": PRIVATE},
    "repaired": False,
    "model": "m",
}
SHOWN_RUN = {k: v for k, v in RUN.items() if k != "checks"}


class AIReplyTestCase(TicketTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.ticket.title, self.ticket.description = "Refund", "Who decides?"
        self.ticket.save()

    def add_reply(self, ticket: Ticket | None = None, **fields: Any) -> TicketAIReply:
        values = {
            "public_text": PUBLIC,
            "private_text": PRIVATE,
            "sources": [GUIDE, MINE],
            "mode": "live",
            "run": RUN,
            **fields,
        }
        return TicketAIReply.objects.create(ticket=ticket or self.ticket, **values)

    def get(self, user: User) -> Any:
        return self.as_user(user).get(f"/api/ticket/{self.ticket.id}")

    def seen(self, user: User) -> Any:
        response = self.get(user)
        self.assertEqual(200, response.status_code, response.content)
        return response.json()["ai_reply"]

    def post(self, user: User, action: str, body: dict[str, Any]) -> Any:
        return self.as_user(user).post(
            f"/api/ticket/{self.ticket.id}/ai-reply/{action}",
            data=json.dumps(body),
            content_type="application/json",
        )

    def choose(self, choice: str, user: User | None = None) -> Any:
        return self.post(user or self.creator, "choice", {"choice": choice})

    def reply_as(self, user: User) -> Any:
        return self.as_user(user).post(
            f"/api/ticket/{self.ticket.id}/message", {"message_details": '{"message": "Hi"}'}
        )

    def rate(self, rating: str, user: User | None = None) -> Any:
        return self.post(user or self.staff, "rating", {"rating": rating})

    def listed(self, user: User) -> Any:
        return self.as_user(user).get("/api/ticket/").json()["items"][0]["ai_reply_state"]

    def committee_member(self, name: str = "member") -> User:
        """A handler who is not staff, for tickets of the category "money"."""
        member = make_user(name)
        committee = Committee.objects.get(slug="competitions")
        Role.objects.create(
            committee=committee,
            user=member,
            title="Member",
            start_date=today() - datetime.timedelta(days=30),
        )
        category, _ = TicketCategory.objects.get_or_create(key="money", name="Money matters")
        TicketRoute.objects.get_or_create(category=category, committee=committee)
        self.ticket.category = category
        self.ticket.save()
        return member


class TestReplyPending(AIReplyTestCase):
    """Whether the page should wait for the agent's first reply."""

    def pending(self, user: User) -> bool:
        response = self.get(user)
        self.assertEqual(200, response.status_code, response.content)
        return bool(response.json()["ai_reply_pending"])

    def queue(self) -> Task:
        return TaskManager.add_task(Task.TaskType.TICKET_AGENT_REPLY, {"ticket_id": self.ticket.id})

    @override_settings(TICKET_AGENT_MODE="live")
    def test_the_asker_and_handlers_wait_for_a_queued_live_reply(self) -> None:
        member = self.committee_member()
        self.assertFalse(self.pending(self.creator))
        self.queue()
        for user, waits in [
            (self.creator, True),
            (self.staff, True),
            (member, True),
            (self.outsider, False),
        ]:
            with self.subTest(user=user.username):
                self.assertEqual(waits, self.pending(user))
        self.add_reply()
        self.assertFalse(self.pending(self.creator))

    @override_settings(TICKET_AGENT_MODE="shadow")
    def test_never_while_the_agent_is_in_shadow(self) -> None:
        self.queue()
        self.assertFalse(self.pending(self.creator))
        self.assertFalse(self.pending(self.staff))

    @override_settings(TICKET_AGENT_MODE="live")
    def test_a_run_that_ended_or_died_is_not_waited_for(self) -> None:
        task = self.queue()
        for fields in [
            {"completed_at": timezone.now()},
            {"failed_at": timezone.now()},
            {"started_at": timezone.now() - datetime.timedelta(hours=1)},
        ]:
            cleared = {"completed_at": None, "failed_at": None, "started_at": None}
            Task.objects.filter(pk=task.pk).update(**cleared | fields)
            with self.subTest(fields=list(fields)):
                self.assertFalse(self.pending(self.creator))

    @override_settings(TICKET_AGENT_MODE="live")
    def test_a_reply_run_never_started_is_not_waited_for_forever(self) -> None:
        # Its worker is down: the page stops saying the reply is on its way
        task = self.queue()
        Task.objects.filter(pk=task.pk).update(
            created_at=timezone.now() - datetime.timedelta(hours=1)
        )
        self.assertFalse(self.pending(self.creator))

    def test_ask_ai_still_waits_for_an_old_queued_action_run(self) -> None:
        # Unchanged for Ask AI: a queued action run counts however old it is
        task = TaskManager.add_task(
            Task.TaskType.TICKET_AGENT_ACTION, {"ticket_id": self.ticket.id}
        )
        Task.objects.filter(pk=task.pk).update(
            created_at=timezone.now() - datetime.timedelta(hours=1)
        )
        self.assertEqual("working", self.get(self.staff).json()["ai_busy"])


class TestVisibility(AIReplyTestCase):
    def assert_public_only(self, user: User) -> None:
        response = self.get(user)
        self.assertNotIn(PRIVATE, response.content.decode())
        self.assertNotIn(MINE["label"], response.content.decode())
        reply = response.json()["ai_reply"]
        self.assertEqual(PUBLIC, reply["public_text"])
        self.assertIsNone(reply["private_text"])
        self.assertEqual(
            [{"label": "Hub guide", "kind": "general", "url": "/about"}], reply["sources"]
        )
        self.assertIsNone(reply["rating"])
        self.assertIsNone(reply["run"])
        self.assertEqual("", reply["choice"])

    def test_visibility_live_public_ticket(self) -> None:
        self.add_reply(rating="wrong", choice="need_help")

        self.assert_public_only(self.outsider)

        asker = self.seen(self.creator)
        self.assertEqual((PUBLIC, PRIVATE), (asker["public_text"], asker["private_text"]))
        self.assertEqual(["Hub guide", "Your payments"], [s["label"] for s in asker["sources"]])
        self.assertEqual("need_help", asker["choice"])
        self.assertEqual((None, None), (asker["rating"], asker["run"]))

        for handler in (self.staff, self.committee_member()):
            seen = self.seen(handler)
            self.assertEqual(PRIVATE, seen["private_text"])
            self.assertEqual(2, len(seen["sources"]))
            self.assertEqual("wrong", seen["rating"])
            self.assertEqual(SHOWN_RUN, seen["run"])
            self.assertEqual("live", seen["mode"])

    def test_visibility_shadow(self) -> None:
        self.add_reply(mode="shadow")

        for user in (self.outsider, self.creator):
            response = self.get(user)
            self.assertIsNone(response.json()["ai_reply"])
            self.assertNotIn(PUBLIC, response.content.decode())
        for handler in (self.staff, self.committee_member()):
            self.assertEqual("shadow", self.seen(handler)["mode"])
            self.assertEqual(PRIVATE, self.seen(handler)["private_text"])

    @override_settings(TICKET_AGENT_MODE="live")
    def test_a_shadow_reply_stays_hidden_once_the_site_goes_live(self) -> None:
        self.add_reply(mode="shadow")

        self.assertIsNone(self.seen(self.creator))

    def test_private_then_public_shows_only_public_part(self) -> None:
        self.ticket.is_private = True
        self.ticket.save()
        self.add_reply()
        self.assertEqual(404, self.get(self.outsider).status_code)

        self.put(self.creator, {"is_private": False})

        self.assert_public_only(self.outsider)

    def test_public_then_private_hides_everything_from_others(self) -> None:
        self.add_reply()
        self.put(self.creator, {"is_private": True})

        response = self.get(self.outsider)
        self.assertEqual(404, response.status_code)
        self.assertEqual(404, self.choose("solved", self.outsider).status_code)
        self.assertEqual(404, self.rate("right", self.outsider).status_code)
        self.assertEqual(PRIVATE, self.seen(self.creator)["private_text"])

    def test_private_part_alone_is_nothing_to_a_public_reader(self) -> None:
        self.add_reply(public_text="", sources=[MINE])

        self.assertIsNone(self.seen(self.outsider))
        self.assertEqual(PRIVATE, self.seen(self.creator)["private_text"])
        self.assertEqual(404, self.choose("solved", self.outsider).status_code)

    def test_a_general_source_only_the_private_part_cites_is_not_shown(self) -> None:
        private = {**GUIDE, "id": "t2", "label": "A match", "public": False}
        unmarked = {k: v for k, v in GUIDE.items() if k != "public"} | {"label": "Unmarked"}
        self.add_reply(sources=[GUIDE, private, unmarked, MINE])

        self.assert_public_only(self.outsider)
        self.assertEqual(4, len(self.seen(self.creator)["sources"]))
        self.assertNotIn("public", self.seen(self.creator)["sources"][0])

    def test_public_part_alone(self) -> None:
        self.add_reply(private_text="", sources=[GUIDE])

        self.assertEqual(PUBLIC, self.seen(self.outsider)["public_text"])
        self.assertIsNone(self.seen(self.outsider)["private_text"])
        self.assertEqual("", self.seen(self.creator)["private_text"])

    def test_no_reply_and_a_deleted_reply(self) -> None:
        self.assertIsNone(self.seen(self.staff))
        self.assertEqual(404, self.choose("solved").status_code)
        self.assertEqual(404, self.rate("right").status_code)

        self.add_reply().delete()

        self.assertIsNone(self.seen(self.staff))
        self.assertIsNone(self.listed(self.staff))
        self.assertEqual(404, self.choose("solved").status_code)

    def test_a_deleted_ticket(self) -> None:
        self.add_reply()
        ticket_id = self.ticket.id
        self.ticket.delete()
        self.ticket.id = ticket_id

        self.assertFalse(TicketAIReply.objects.exists())
        self.assertEqual(404, self.choose("solved").status_code)
        self.assertEqual(404, self.rate("right").status_code)

    def test_the_merged_askers_account_keeps_the_private_part(self) -> None:
        self.add_reply()
        primary = make_user("primary")

        merge_accounts(primary, [self.creator], dry_run=False)

        self.assertEqual(PRIVATE, self.seen(primary)["private_text"])
        self.assertEqual(200, self.choose("solved", primary).status_code)

    def test_a_reply_posted_shows_at_once_per_viewer(self) -> None:
        self.assertIsNone(self.seen(self.creator))

        self.add_reply()

        self.assertEqual(PRIVATE, self.seen(self.creator)["private_text"])
        self.assertIsNone(self.seen(self.outsider)["private_text"])


class TestChoice(AIReplyTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.reply = self.add_reply()

    def state(self) -> tuple[str, str]:
        self.ticket.refresh_from_db()
        self.reply.refresh_from_db()
        return self.ticket.status, self.reply.choice

    def test_solved_resolves_and_undo_reopens(self) -> None:
        response = self.choose("solved")

        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual("RES", response.json()["status"])
        self.assertEqual("solved", response.json()["ai_reply"]["choice"])
        self.assertEqual(("RES", "solved"), self.state())
        self.assertIsNotNone(self.ticket.resolved_at)
        self.assertEqual(0, len(mail.outbox))

        response = self.choose("undo")

        self.assertEqual("PRG", response.json()["status"])
        self.assertEqual("", response.json()["ai_reply"]["choice"])
        self.assertEqual(("PRG", ""), self.state())
        self.assertIsNone(self.ticket.resolved_at)

    def test_solved_and_undo_tell_the_upvoters(self) -> None:
        self.ticket.upvoters.add(self.outsider)

        self.choose("solved")
        self.choose("undo")

        subjects = [email.subject for email in sent_emails() if self.outsider.email in email.to]
        self.assertEqual(
            [
                f"Ticket #{self.ticket.id} is now Resolved: {self.ticket.title}",
                f"Ticket #{self.ticket.id} is now In Progress: {self.ticket.title}",
            ],
            subjects,
        )

    def test_solved_is_idempotent(self) -> None:
        self.choose("solved")
        self.ticket.refresh_from_db()
        first = (self.ticket.resolved_at, self.ticket.updated_at)

        self.assertEqual(200, self.choose("solved").status_code)

        self.ticket.refresh_from_db()
        self.assertEqual(first, (self.ticket.resolved_at, self.ticket.updated_at))
        self.choose("undo")
        self.ticket.refresh_from_db()
        updated = self.ticket.updated_at
        self.assertEqual(200, self.choose("undo").status_code)
        self.ticket.refresh_from_db()
        self.assertEqual(updated, self.ticket.updated_at)

    def test_solved_after_staff_resolved_changes_nothing(self) -> None:
        self.put(self.staff, {"status": "RES"})
        self.ticket.refresh_from_db()
        resolved_at = self.ticket.resolved_at

        self.choose("solved")
        self.choose("undo")

        self.assertEqual(("RES", ""), self.state())
        self.assertEqual(resolved_at, self.ticket.resolved_at)

    def test_undo_leaves_a_status_staff_changed_since(self) -> None:
        for statuses, expected in ((["PRG"], "PRG"), (["OPN"], "OPN"), (["PRG", "RES"], "RES")):
            with self.subTest(statuses=statuses):
                self.choose("solved")
                for status in statuses:
                    self.put(self.staff, {"status": status})

                response = self.choose("undo")

                self.assertEqual(200, response.status_code)
                self.assertEqual("", response.json()["ai_reply"]["choice"])
                self.assertEqual(expected, self.state()[0])
                self.put(self.staff, {"status": "OPN"})

    def test_the_asker_can_solve_again_after_reopening(self) -> None:
        self.choose("solved")
        self.put(self.creator, {"status": "PRG"})
        self.assertEqual("", self.seen(self.creator)["choice"])

        self.choose("solved")

        self.assertEqual(("RES", "solved"), self.state())
        self.assertEqual("solved", self.seen(self.creator)["choice"])

    def test_need_help_keeps_open(self) -> None:
        updated = self.ticket.updated_at

        response = self.choose("need_help")

        self.assertEqual("need_help", response.json()["ai_reply"]["choice"])
        self.assertEqual(("OPN", "need_help"), self.state())
        self.assertEqual(updated, self.ticket.updated_at)
        self.choose("need_help")
        self.choose("undo")
        self.assertEqual(("OPN", "need_help"), self.state())
        self.choose("solved")
        self.assertEqual(("RES", "solved"), self.state())

    def assert_undo_ignored(self) -> None:
        self.assertEqual("", self.seen(self.creator)["choice"])
        self.assertEqual(200, self.choose("undo").status_code)
        self.assertEqual("RES", self.state()[0])

    def test_staff_resolving_a_solved_ticket_ends_undo(self) -> None:
        self.choose("solved")

        response = self.put(self.staff, {"status": "RES"})

        self.assertEqual("", response.json()["ai_reply"]["choice"])
        self.assert_undo_ignored()

    def test_a_priority_change_by_a_handler_ends_undo(self) -> None:
        member = self.committee_member()
        self.choose("solved")

        self.put(member, {"priority": "HIG"})

        self.assert_undo_ignored()

    def test_a_handlers_message_ends_undo(self) -> None:
        self.choose("solved")

        response = self.reply_as(self.staff)

        self.assertEqual("", response.json()["ai_reply"]["choice"])
        self.assert_undo_ignored()

    def test_the_askers_own_edits_keep_undo(self) -> None:
        self.creator.is_staff = True
        self.creator.save()
        self.choose("solved")

        self.put(self.creator, {"status": "RES", "priority": "HIG", "title": "Refunds"})

        self.assertEqual("solved", self.seen(self.creator)["choice"])
        self.choose("undo")
        self.assertEqual("PRG", self.state()[0])

    def test_need_help_on_a_ticket_staff_resolved_changes_nothing(self) -> None:
        self.put(self.staff, {"status": "RES"})

        response = self.choose("need_help")

        self.assertEqual(200, response.status_code)
        self.assertEqual("RES", response.json()["status"])
        self.assertEqual("", response.json()["ai_reply"]["choice"])
        self.assertEqual(("RES", ""), self.state())

    def locks_and_saves(self, request: Callable[[], Any]) -> list[tuple[str, bool]]:
        """Each row lock and ticket save, and whether it was inside a new transaction."""
        events: list[tuple[str, bool]] = []
        depth = len(connection.savepoint_ids)

        def spy(name: str, real: Callable[..., Any]) -> Callable[..., Any]:
            def call(*args: Any, **kwargs: Any) -> Any:
                events.append((name, len(connection.savepoint_ids) > depth))
                return real(*args, **kwargs)

            return call

        lock = spy("lock", QuerySet.select_for_update)
        save = spy("save", Ticket.save)
        with (
            mock.patch.object(QuerySet, "select_for_update", autospec=True, side_effect=lock),
            mock.patch.object(Ticket, "save", autospec=True, side_effect=save),
        ):
            request()
        return events

    def test_an_update_locks_the_ticket_in_a_transaction(self) -> None:
        events = self.locks_and_saves(lambda: self.put(self.staff, {"status": "PRG"}))

        self.assertEqual([("lock", True), ("save", True)], events)

    def test_no_lock_for_someone_who_may_not_see_it(self) -> None:
        self.reply.mode = "shadow"
        self.reply.save()

        self.assertEqual([], self.locks_and_saves(lambda: self.choose("solved")))
        self.ticket.is_private = True
        self.ticket.save()
        self.assertEqual(
            [], self.locks_and_saves(lambda: self.put(self.outsider, {"status": "PRG"}))
        )

    def test_need_help_does_not_undo_a_solve(self) -> None:
        self.choose("solved")

        self.choose("need_help")

        self.assertEqual(("RES", "solved"), self.state())

    @override_settings(TICKET_REPLY_REMINDER_DAYS=0)
    def test_ai_reply_not_counted_as_reply(self) -> None:
        self.choose("need_help")

        overdue = overdue_by_recipient()

        self.assertEqual([self.ticket], [t for t, _ in overdue[self.staff]])
        self.assertEqual(0, ticket_stats()["first_reply_count"])

    def test_only_the_asker_chooses(self) -> None:
        for user in (self.outsider, self.staff, self.committee_member()):
            self.assertEqual(403, self.choose("solved", user).status_code)
        self.assertEqual(("OPN", ""), self.state())

    def test_an_asker_who_handles_tickets(self) -> None:
        self.creator.is_staff = True
        self.creator.save()

        self.assertEqual(SHOWN_RUN, self.seen(self.creator)["run"])
        self.assertEqual(200, self.choose("solved").status_code)
        self.assertEqual(200, self.rate("right", self.creator).status_code)

    def test_no_buttons_on_a_shadow_reply(self) -> None:
        self.reply.mode = "shadow"
        self.reply.save()

        response = self.choose("solved")
        self.assertEqual(404, response.status_code)

        self.creator.is_staff = True
        self.creator.save()
        self.assertEqual(403, self.choose("solved").status_code)
        self.assertEqual(("OPN", ""), self.state())

    def test_an_unknown_choice_is_refused(self) -> None:
        self.assertEqual(422, self.choose("maybe").status_code)
        self.assertEqual(422, self.rate("meh").status_code)


class TestRating(AIReplyTestCase):
    def test_only_handlers_rate(self) -> None:
        reply = self.add_reply()
        member = self.committee_member()
        for user in (self.outsider, self.creator):
            self.assertEqual(403, self.rate("right", user).status_code)

        response = self.rate("right", member)

        self.assertEqual("right", response.json()["ai_reply"]["rating"])
        self.rate("should_not")
        reply.refresh_from_db()
        self.assertEqual(("should_not", self.staff), (reply.rating, reply.rated_by))

    def test_a_hidden_reply_is_not_found(self) -> None:
        self.add_reply(mode="shadow")

        for user in (self.outsider, self.creator):
            self.assertEqual(404, self.rate("right", user).status_code)


class TestListMarker(AIReplyTestCase):
    def test_list_marker_for_handlers_only(self) -> None:
        member = self.committee_member()
        self.assertIsNone(self.listed(self.staff))
        reply = self.add_reply()

        self.assertEqual("replied", self.listed(self.staff))
        self.assertEqual("replied", self.listed(member))
        self.assertIsNone(self.listed(self.creator))
        self.assertIsNone(self.listed(self.outsider))

        reply.choice = "need_help"
        reply.save()
        self.assertEqual("needs_help", self.listed(self.staff))

    def test_a_trial_reply_is_not_an_answer_the_asker_has_had(self) -> None:
        member = self.committee_member()
        self.add_reply(mode="shadow")

        self.assertEqual("trial", self.listed(self.staff))
        self.assertEqual("trial", self.listed(member))
        self.assertIsNone(self.listed(self.creator))
        self.assertIsNone(self.listed(self.outsider))

    def test_no_query_per_ticket(self) -> None:
        member = self.committee_member()
        self.add_reply()

        def queries(user: User) -> int:
            client = self.as_user(user)
            with CaptureQueriesContext(connection) as captured:
                self.assertEqual(200, client.get("/api/ticket/").status_code)
            return len(captured)

        users = (self.staff, member, self.creator, self.outsider)
        before = [queries(user) for user in users]
        for n in range(3):
            self.add_reply(
                Ticket.objects.create(
                    title=f"More {n}",
                    description="d",
                    created_by=self.creator,
                    category=self.ticket.category,
                )
            )

        self.assertEqual(before, [queries(user) for user in users])


class TestNothingLeaks(McpToolCase):
    """Every response with a ticket in it, to people who may not see these strings."""

    HIDDEN_LIVE = ("ZZPRIVATE", "ZZSOURCE", "ZZCHECKS")
    HIDDEN_SHADOW = ("ZZSHADOWPUBLIC", "ZZSHADOWPRIVATE", "ZZSHADOWSOURCE")

    def setUp(self) -> None:
        super().setUp()
        self.asker = make_user("asker")
        make_token(self.asker, "asker", scope="hub:read hub:write")
        self.staff = make_user("staff", is_staff=True)
        self.live = self.ticket_with_reply(
            "live", "ZZPUBLIC", "ZZPRIVATE", "ZZSOURCE", {"checks": "ZZCHECKS"}
        )
        self.shadow = self.ticket_with_reply(
            "shadow", "ZZSHADOWPUBLIC", "ZZSHADOWPRIVATE", "ZZSHADOWSOURCE", {}
        )

    def ticket_with_reply(
        self, mode: str, public: str, private: str, source: str, checks: dict[str, str]
    ) -> Ticket:
        ticket = Ticket.objects.create(title="Refund", description="d", created_by=self.asker)
        TicketAIReply.objects.create(
            ticket=ticket,
            mode=mode,
            public_text=public,
            private_text=private,
            sources=[{**MINE, "label": source}],
            run=checks,
        )
        return ticket

    def bodies(self, user: User, ticket: Ticket) -> dict[str, tuple[int, str]]:
        client = Client()
        client.force_login(user)
        url = f"/api/ticket/{ticket.id}"
        message = TicketMessage.objects.create(ticket=ticket, sender=user, message="mine")

        def send(method: str, path: str, data: dict[str, Any]) -> Any:
            return getattr(client, method)(
                path, data=json.dumps(data), content_type="application/json"
            )

        responses = {
            "create": send("post", "/api/ticket/", {"title": "New", "description": "d"}),
            "list": client.get("/api/ticket/"),
            "search": client.get("/api/ticket/?q=refund"),
            "detail": client.get(url),
            "update": send("put", url, {"status": "PRG"}),
            "message": client.post(f"{url}/message", {"message_details": '{"message": "Hi"}'}),
            "edit": send("patch", f"{url}/message/{message.id}", {"message": "edited"}),
            "delete": client.delete(f"{url}/message/{message.id}"),
            "upvote": client.post(f"{url}/upvote"),
            "remove upvote": client.delete(f"{url}/upvote"),
            "assign": client.post(f"{url}/assignees/{self.staff.id}"),
            "unassign": client.delete(f"{url}/assignees/{self.staff.id}"),
            "choice": send("post", f"{url}/ai-reply/choice", {"choice": "solved"}),
            "rating": send("post", f"{url}/ai-reply/rating", {"rating": "right"}),
        }
        return {name: (r.status_code, r.content.decode()) for name, r in responses.items()}

    def assert_hidden(self, hidden: tuple[str, ...], bodies: dict[str, Any]) -> None:
        for name, body in bodies.items():
            for text in hidden:
                self.assertNotIn(text, str(body), name)

    def mcp_bodies(self, bearer: str, ticket: Ticket) -> dict[str, Any]:
        return {
            "mcp list": self.data("list_tickets", {}, bearer),
            "mcp search": self.data("list_tickets", {"q": "refund"}, bearer),
            "mcp detail": self.data("get_ticket", {"ticket_id": ticket.id}, bearer),
        }

    def test_another_user_sees_no_private_or_shadow_text(self) -> None:
        hidden = self.HIDDEN_LIVE + self.HIDDEN_SHADOW
        for ticket in (self.live, self.shadow):
            responses = self.bodies(self.user, ticket)
            self.assertEqual(200, responses["detail"][0])
            self.assertEqual(201, responses["create"][0])
            self.assertEqual(201, responses["message"][0])
            self.assertEqual(200, responses["edit"][0])
            self.assert_hidden(hidden, responses)
            self.assert_hidden(hidden, self.mcp_bodies("wtok", ticket))

    def test_the_asker_sees_no_shadow_text(self) -> None:
        hidden = ("ZZCHECKS", *self.HIDDEN_SHADOW)
        responses = self.bodies(self.asker, self.shadow)

        self.assertEqual(200, responses["update"][0])
        self.assert_hidden(hidden, responses)
        self.assert_hidden(hidden, self.mcp_bodies("asker", self.shadow))

    def test_the_strings_are_there_for_staff(self) -> None:
        client = Client()
        client.force_login(self.staff)

        for ticket, hidden in ((self.live, "ZZPRIVATE"), (self.shadow, "ZZSHADOWPRIVATE")):
            self.assertIn(hidden, client.get(f"/api/ticket/{ticket.id}").content.decode())
