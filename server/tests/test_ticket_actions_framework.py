import datetime
import json
from typing import Any
from unittest import mock

from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import Permission
from django.test import override_settings
from django.utils import timezone

from server.core.models import Player, Team, User
from server.servicerequests.models import ServiceRequest, ServiceRequestType
from server.tests.base import create_event
from server.tests.test_eligibility import make_event, make_series
from server.tests.test_ticket_api import HandledTicketTestCase, make_user
from server.ticket.actions.base import (
    ACTIONS,
    Action,
    ActionInvalid,
    Change,
    Check,
    Field,
    FieldKind,
    Option,
    Preview,
    RunResult,
    clean_params,
    clean_values,
    question_fields,
    register,
)
from server.ticket.actions.lookup import label
from server.ticket.actions.runner import (
    ActionRefused,
    _labels,
    card,
    dismiss_action,
    prepare,
    run_action,
    set_options,
    tell,
)
from server.ticket.models import (
    Ticket,
    TicketAction,
    TicketCategory,
    TicketMessage,
    TicketQuestion,
)
from server.tournament.models import Event, Tournament
from server.transaction.models import RazorpayTransaction


class _Rename(Action):
    """Renames a ticket category: a stand-in for a real action."""

    kind = "test_rename"
    label = "Rename category"
    verb = "Rename"
    description = "Give a category a new name."
    fields = (
        Field("category", FieldKind.TEXT, "Category"),
        Field("name", FieldKind.TEXT, "New name"),
    )
    options = (Option("shout", "In capitals", False), Option("notify", "Tell people", True))
    permissions = ("server.change_ticketcategory",)
    option_permissions = {"shout": ("server.delete_ticketcategory",)}

    def resolve(self, params: dict[str, Any]) -> Any:
        category = TicketCategory.objects.filter(key=params["category"]).first()
        if category is None:
            raise ActionInvalid("That category doesn't exist.")
        return category, params["name"]

    def may_request(self, asker: User, objs: Any) -> str | None:
        return None if asker.username == "creator" else "Only the creator can ask."

    def _new(self, objs: Any, options: dict[str, bool]) -> str:
        return str(objs[1]).upper() if options.get("shout") else str(objs[1])

    def preview(self, objs: Any, options: dict[str, bool], ticket: Ticket) -> Preview:
        category, new = objs[0], self._new(objs, options)
        checks = [Check("ok", "The name is free."), Check("warn", "Staff note.", staff_only=True)]
        if category.name == new:
            checks.append(Check("block", "It already has that name."))
        return Preview(
            title=f"Rename {category.name} to {new}",
            changes=[
                Change("Name", category.name, new),
                Change("Key", category.key, category.key, staff_only=True),
            ],
            money=["₹750 back to a.payer@example.com"],
            emails=["The team's admins"],
            checks=checks,
            public_summary=f"{category.name} was renamed to {new}.",
            generic_summary="a category was renamed.",
            disabled_options={"notify": "No one to tell."} if new == "Quiet" else {},
        )

    def run(self, objs: Any, options: dict[str, bool], staff: User, ticket: Ticket) -> RunResult:
        category, new = objs[0], self._new(objs, options)
        if new == "Boom":
            raise RuntimeError("Boom went wrong")
        category.name = new
        category.save()
        return RunResult(lines=[f"Renamed to {new}"], changed=[category])


def shown(row: TicketAction, viewer: User) -> dict[str, Any]:
    data = card(row, viewer)
    if data is None:
        raise AssertionError("The viewer sees no card")
    return data


def grant(user: User, *codenames: str) -> User:
    user.user_permissions.add(*Permission.objects.filter(codename__in=codenames))
    return User.objects.get(pk=user.pk)  # a fresh object, without the cached permissions


class ActionTestCase(HandledTicketTestCase):
    def setUp(self) -> None:
        super().setUp()
        register(_Rename)
        self.addCleanup(ACTIONS.pop, "test_rename")
        self.category = TicketCategory.objects.create(key="kit", name="Kit")
        self.staff = grant(self.staff, "change_ticketcategory")
        self.staff.first_name, self.staff.last_name = "Sam", "Staff"
        self.staff.save()
        # A follower besides the creator, to see the done message emailed
        self.ticket.upvoters.add(self.outsider)

    def prepare(self, name: str = "Gear", **kwargs: Any) -> TicketAction:
        defaults: dict[str, Any] = {"source": "staff", "by": self.staff, "asker": None}
        return prepare(
            self.ticket, "test_rename", {"category": "kit", "name": name}, **{**defaults, **kwargs}
        )

    def post(self, user: User, path: str, data: Any = None) -> Any:
        return self.as_user(user).post(
            f"/api/ticket/{path}", data=json.dumps(data or {}), content_type="application/json"
        )


class TestPrepare(ActionTestCase):
    def test_prepare_saves_option_defaults(self) -> None:
        row = self.prepare()
        self.assertEqual({"shout": False, "notify": True}, row.options)
        self.assertEqual({"category": "kit", "name": "Gear"}, row.params)
        self.assertEqual(
            ("pending", "staff", self.staff), (row.status, row.source, row.prepared_by)
        )

    def test_prepare_refuses_unknown_kind(self) -> None:
        with self.assertRaises(ActionInvalid):
            prepare(self.ticket, "launch_rocket", {}, source="staff", by=self.staff, asker=None)
        self.assertFalse(TicketAction.objects.exists())

    def test_staff_card_is_saved_with_a_block(self) -> None:
        row = self.prepare(name="Kit")
        self.assertIn(
            "It already has that name.", [c["text"] for c in shown(row, self.staff)["checks"]]
        )

    def test_agent_card_with_a_block_is_refused(self) -> None:
        with self.assertRaisesMessage(ActionInvalid, "It already has that name."):
            self.prepare(name="Kit", source="ai", by=None, asker=self.creator)
        self.assertFalse(TicketAction.objects.exists())

    def test_agent_card_needs_the_askers_standing(self) -> None:
        with self.assertRaisesMessage(ActionInvalid, "Only the creator can ask."):
            self.prepare(source="ai", by=None, asker=self.outsider)
        self.assertEqual("ai", self.prepare(source="ai", by=None, asker=self.creator).source)

    def test_agent_card_needs_an_asker(self) -> None:
        with self.assertRaises(ValueError):
            self.prepare(source="ai", by=None, asker=None)
        self.assertFalse(TicketAction.objects.exists())

    def test_agent_cannot_prepare_a_staff_only_kind(self) -> None:
        _Rename.agent_may_prepare = False
        self.addCleanup(setattr, _Rename, "agent_may_prepare", True)
        with self.assertRaises(ActionInvalid):
            self.prepare(source="ai", by=None, asker=self.creator)

    def test_clean_params_types(self) -> None:
        class Typed(Action):
            fields = (
                Field("event", FieldKind.EVENT, "Event"),
                Field("order", FieldKind.ORDER, "Order"),
                Field("day", FieldKind.DATE, "Day"),
                Field("email", FieldKind.EMAIL, "Email"),
                Field("size", FieldKind.CHOICE, "Size", choices=(("s", "Small"), ("l", "Large"))),
                Field("paid", FieldKind.BOOL, "Paid"),
                Field("note", FieldKind.TEXT, "Note", required=False),
            )

        raw = {
            "event": "12",
            "order": " order_X1 ",
            "day": "2026-12-01",
            "email": "  Asha@Example.COM ",
            "size": "l",
            "paid": False,
            "extra": "dropped",
        }
        self.assertEqual(
            {
                "event": 12,
                "order": "order_X1",
                "day": "2026-12-01",
                "email": "asha@example.com",
                "size": "l",
                "paid": False,
            },
            clean_params(Typed(), raw),
        )
        for key, bad in [
            ("event", "twelve"),
            ("event", True),
            ("day", "1 Dec"),
            ("email", "not-an-email"),
            ("size", "xl"),
            ("paid", "yes"),
        ]:
            with self.subTest(key=key, bad=bad), self.assertRaises(ActionInvalid):
                clean_params(Typed(), {**raw, key: bad})
        with self.assertRaisesMessage(ActionInvalid, "Event"):
            clean_params(Typed(), {k: v for k, v in raw.items() if k != "event"})

    def test_a_many_field_takes_a_list_of_ids(self) -> None:
        spec = (Field("regs", FieldKind.REGISTRATION, "Registrations", many=True),)
        # Sorted and without repeats, so the stored params compare equal
        self.assertEqual({"regs": [3, 5, 9]}, clean_values(spec, {"regs": [9, "3", 5, 3]}))
        for bad in [5, "5", [], [True], [0], ["x"], [1.5], [[1]], list(range(1, 32))]:
            with self.subTest(bad=bad), self.assertRaisesMessage(
                ActionInvalid, "Registrations isn't valid."
            ):
                clean_values(spec, {"regs": bad})
        with self.assertRaisesMessage(ActionInvalid, "Registrations is needed."):
            clean_values(spec, {})

    def test_a_many_field_labels_each_id(self) -> None:
        class Many(Action):
            fields = (Field("events", FieldKind.EVENT, "Events", many=True),)

        first, second = create_event("First"), create_event("Second")
        labels = _labels(Many(), {"events": [first.id, second.id, 999999]})
        self.assertEqual(
            [label(FieldKind.EVENT, first.id), label(FieldKind.EVENT, second.id), None],
            labels["events"],
        )

    def test_edit_changes_params_while_pending(self) -> None:
        row = self.prepare()
        response = self.as_user(self.staff).put(
            f"/api/ticket/{self.ticket.id}/actions/{row.id}",
            data=json.dumps({"params": {"category": "kit", "name": "Shirts"}}),
            content_type="application/json",
        )
        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual("Rename Kit to Shirts", response.json()["title"])
        dismiss_action(row.id, self.staff)
        response = self.as_user(self.staff).put(
            f"/api/ticket/{self.ticket.id}/actions/{row.id}",
            data=json.dumps({"params": {"category": "kit", "name": "Hats"}}),
            content_type="application/json",
        )
        self.assertEqual(400, response.status_code)


class TestRun(ActionTestCase):
    def test_run_changes_once_and_records(self) -> None:
        row = run_action(self.prepare().id, self.staff, {})

        self.assertEqual("Gear", TicketCategory.objects.get(key="kit").name)
        self.assertEqual(("done", self.staff), (row.status, row.run_by))
        self.assertIsNotNone(row.run_at)
        self.assertEqual(["Renamed to Gear"], row.result)
        entry = LogEntry.objects.get(object_id=str(self.category.pk))
        self.assertEqual(self.staff.pk, entry.user_id)
        self.assertIn("Ticket #", entry.change_message)
        message = TicketMessage.objects.get(ticket=self.ticket)
        self.assertEqual(self.staff, message.sender)
        self.assertTrue(message.message.startswith("Done: "))
        self.assertEqual(
            {"creator@example.com", "outsider@example.com"},
            {address for email in self.sent() for address in email.to},
        )

    def test_second_run_is_refused(self) -> None:
        row = self.prepare()
        run_action(row.id, self.staff, {})
        with self.assertRaisesMessage(ActionRefused, "This card has already run."):
            run_action(row.id, self.staff, {})
        self.assertEqual("Gear", TicketCategory.objects.get(key="kit").name)

        # Two clicks at once: the first has claimed the card when the second arrives
        racing = self.prepare(name="Shirts")
        TicketAction.objects.filter(pk=racing.pk).update(status="running")
        with self.assertRaises(ActionRefused):
            run_action(racing.id, self.staff, {})
        self.assertEqual("Gear", TicketCategory.objects.get(key="kit").name)
        self.assertEqual(1, TicketMessage.objects.count())

    def test_dismissed_card_cannot_run(self) -> None:
        row = self.prepare()
        dismiss_action(row.id, self.staff)
        with self.assertRaisesMessage(ActionRefused, "This card was dismissed."):
            run_action(row.id, self.staff, {})

    def test_block_refuses_and_stays_pending(self) -> None:
        row = self.prepare()
        self.category.name = "Gear"  # the data changed after the card was prepared
        self.category.save()
        with self.assertRaisesMessage(ActionRefused, "It already has that name."):
            run_action(row.id, self.staff, {})
        row.refresh_from_db()
        self.assertEqual("pending", row.status)
        self.assertFalse(TicketMessage.objects.exists())

    def test_exception_in_run_keeps_pending_with_error(self) -> None:
        row = self.prepare(name="Boom")
        with self.assertRaisesMessage(ActionRefused, "Boom went wrong"):
            run_action(row.id, self.staff, {})
        row.refresh_from_db()
        self.assertEqual(("pending", "Boom went wrong"), (row.status, row.last_error))
        self.assertIsNone(row.run_by)

    def test_stale_running_claim_after_15_minutes(self) -> None:
        row = self.prepare()
        recent = timezone.now() - datetime.timedelta(minutes=14)
        TicketAction.objects.filter(pk=row.pk).update(status="running", updated_at=recent)
        with self.assertRaises(ActionRefused):
            run_action(row.id, self.staff, {})
        stale = timezone.now() - datetime.timedelta(minutes=16)
        TicketAction.objects.filter(pk=row.pk).update(status="running", updated_at=stale)
        self.assertEqual("done", run_action(row.id, self.staff, {}).status)

    def test_staff_without_permission_cannot_run(self) -> None:
        bare = make_user("bare", is_staff=True)
        row = self.prepare()
        reason = 'Ask an admin for the "Can change ticket category" permission to run this.'
        self.assertEqual(
            (False, reason), (shown(row, bare)["can_run"], shown(row, bare)["cannot_run_reason"])
        )
        with self.assertRaisesMessage(ActionRefused, reason):
            run_action(row.id, bare, {})
        # An option that is on needs its own permission too
        with self.assertRaisesMessage(ActionRefused, "Can delete ticket category"):
            run_action(row.id, self.staff, {"shout": True})
        row.refresh_from_db()
        self.assertEqual("pending", row.status)
        self.assertEqual("Kit", TicketCategory.objects.get(key="kit").name)

    def test_disabled_option_cannot_be_turned_on(self) -> None:
        row = self.prepare(name="Quiet")
        self.assertEqual({"shout": False, "notify": False}, row.options)
        self.assertEqual(
            {
                "key": "notify",
                "label": "Tell people",
                "value": False,
                "disabled_reason": "No one to tell.",
            },
            shown(row, self.staff)["options"][1],
        )
        with self.assertRaisesMessage(ActionRefused, "No one to tell."):
            run_action(row.id, self.staff, {"notify": True})
        self.assertEqual("done", run_action(row.id, self.staff, {}).status)

    def test_a_failed_email_still_returns_the_done_card(self) -> None:
        row = self.prepare()
        with mock.patch(
            "server.ticket.actions.runner.email_message", side_effect=RuntimeError("SMTP down")
        ):
            response = self.post(self.staff, f"{self.ticket.id}/actions/{row.id}/run")
        self.assertEqual((200, "done"), (response.status_code, response.json()["status"]))
        self.assertEqual("Gear", TicketCategory.objects.get(key="kit").name)
        self.assertEqual(1, TicketMessage.objects.count())

    def test_a_failed_history_entry_still_returns_the_done_card(self) -> None:
        row = self.prepare()
        with mock.patch.object(
            LogEntry.objects, "log_actions", side_effect=RuntimeError("history down")
        ):
            done = run_action(row.id, self.staff, {})
        self.assertEqual("done", done.status)
        self.assertEqual("Gear", TicketCategory.objects.get(key="kit").name)
        # The steps after it still happen
        self.assertEqual(1, TicketMessage.objects.count())

    def test_an_option_disabled_since_preparing_is_off_unless_asked_for(self) -> None:
        row = self.prepare()
        self.assertTrue(row.options["notify"])
        TicketAction.objects.filter(pk=row.pk).update(params={"category": "kit", "name": "Quiet"})
        row.refresh_from_db()
        self.assertFalse(shown(row, self.staff)["options"][1]["value"])
        done = run_action(row.id, self.staff, {})
        self.assertEqual(("done", False), (done.status, done.options["notify"]))

    def test_public_ticket_message_uses_generic_summary(self) -> None:
        run_action(self.prepare().id, self.staff, {})
        self.assertEqual("Done: a category was renamed.", TicketMessage.objects.get().message)

    def test_private_ticket_message_uses_public_summary(self) -> None:
        self.ticket.is_private = True
        self.ticket.save()
        run_action(self.prepare().id, self.staff, {})
        self.assertEqual("Done: Kit was renamed to Gear.", TicketMessage.objects.get().message)

    def test_tell_emails_each_user_alone(self) -> None:
        nobody = User.objects.create_user(username="noemail", email="")
        tell([self.creator, self.outsider, nobody], "Your team changed", "You were moved.")
        sent = self.sent()
        self.assertEqual([["creator@example.com"], ["outsider@example.com"]], [e.to for e in sent])
        self.assertEqual("Your team changed", sent[0].subject)


class TestWhoSeesCards(ActionTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.row = self.prepare()

    def cards(self, user: User) -> list[dict[str, Any]]:
        data = self.as_user(user).get(f"/api/ticket/{self.ticket.id}").json()
        cards: list[dict[str, Any]] = data["actions"]
        return cards

    def test_staff_sees_everything_and_can_run(self) -> None:
        [shown] = self.cards(self.staff)
        self.assertEqual((True, ""), (shown["can_run"], shown["cannot_run_reason"]))
        self.assertEqual(["Name", "Key"], [c["label"] for c in shown["changes"]])
        self.assertEqual(["₹750 back to a.payer@example.com"], shown["money"])
        self.assertEqual(["shout", "notify"], [o["key"] for o in shown["options"]])

    def test_handler_not_staff_sees_but_cannot_run(self) -> None:
        [shown] = self.cards(self.handler)
        self.assertEqual(
            (False, "Only staff can run this."), (shown["can_run"], shown["cannot_run_reason"])
        )
        self.assertEqual(["Name", "Key"], [c["label"] for c in shown["changes"]])
        response = self.post(self.handler, f"{self.ticket.id}/actions/{self.row.id}/run")
        self.assertEqual(403, response.status_code)

    def test_creator_sees_read_only_without_staff_only_rows(self) -> None:
        [shown] = self.cards(self.creator)
        self.assertFalse(shown["can_run"])
        self.assertEqual(["Name"], [c["label"] for c in shown["changes"]])
        # No check at all: the creator can't act on any of them
        self.assertEqual([], shown["checks"])
        self.assertIsNone(shown["money"])
        self.assertIsNone(shown["emails"])
        self.assertIsNone(shown["options"])
        self.assertNotIn("example.com", json.dumps(shown))
        # Nor through its own run
        response = self.post(self.creator, f"{self.ticket.id}/actions/{self.row.id}/run")
        self.assertEqual(403, response.status_code)

    def test_names_of_who_prepared_and_ran_are_for_handlers_only(self) -> None:
        run_action(self.row.id, self.staff, {})
        for viewer in (self.staff, self.handler):
            [seen] = self.cards(viewer)
            self.assertEqual(
                ("Sam Staff", "Sam Staff"), (seen["prepared_by_name"], seen["run_by_name"])
            )
        [seen] = self.cards(self.creator)
        self.assertEqual((None, None), (seen["prepared_by_name"], seen["run_by_name"]))

    def test_two_quick_ticks_both_stay(self) -> None:
        # Each save starts from the row as it is now, not as its caller read it
        stale = TicketAction.objects.get(pk=self.row.pk)
        set_options(self.row, {"shout": True})
        set_options(stale, {"notify": True})
        self.row.refresh_from_db()
        self.assertEqual((True, True), (self.row.options["shout"], self.row.options["notify"]))

    def test_a_blank_name_is_no_name(self) -> None:
        run_action(self.row.id, self.staff, {})
        User.objects.filter(pk=self.staff.pk).update(first_name="", last_name="")
        [seen] = self.cards(self.staff)
        self.assertEqual((None, None), (seen["prepared_by_name"], seen["run_by_name"]))

    def test_ai_card_has_no_preparer(self) -> None:
        row = self.prepare(source="ai", by=None, asker=self.creator)
        self.assertIsNone(shown(row, self.staff)["prepared_by_name"])

    def test_other_user_sees_nothing(self) -> None:
        self.assertEqual([], self.cards(self.outsider))
        self.assertIsNone(card(self.row, self.outsider))

    def test_ai_card_hidden_from_creator_in_shadow(self) -> None:
        TicketAction.objects.filter(pk=self.row.pk).update(source="ai")
        for actions_mode, agent_mode, shown in [
            ("shadow", "live", False),
            ("live", "shadow", False),
            ("live", "live", True),
        ]:
            with (
                self.subTest(actions_mode=actions_mode, agent_mode=agent_mode),
                override_settings(TICKET_ACTIONS_MODE=actions_mode, TICKET_AGENT_MODE=agent_mode),
            ):
                self.assertEqual(shown, len(self.cards(self.creator)) == 1)
                self.assertEqual(1, len(self.cards(self.handler)))

    def test_a_row_gone_or_a_broken_preview_is_a_block(self) -> None:
        self.category.delete()
        [card_shown] = self.cards(self.staff)
        self.assertEqual("That category doesn't exist.", card_shown["checks"][0]["text"])
        self.assertFalse(card_shown["can_run"])
        with mock.patch.object(_Rename, "resolve", side_effect=RuntimeError("bug")):
            [card_shown] = self.cards(self.staff)
        self.assertEqual("Hub couldn't check this card.", card_shown["checks"][0]["text"])

    def test_a_kind_no_longer_registered_is_read_only_for_handlers(self) -> None:
        TicketAction.objects.filter(pk=self.row.pk).update(kind="retired_kind")
        self.assertEqual([], self.cards(self.creator))
        for user in (self.staff, self.handler):
            [card_shown] = self.cards(user)
            self.assertEqual("This kind of action no longer exists.", card_shown["title"])
            self.assertEqual("block", card_shown["checks"][0]["level"])
            self.assertFalse(card_shown["can_run"])

    def test_dismissed_card_is_hidden_from_creator(self) -> None:
        dismiss_action(self.row.id, self.staff)
        self.assertEqual([], self.cards(self.creator))
        self.assertEqual("dismissed", self.cards(self.staff)[0]["status"])

    def test_dismissed_at_is_for_handlers_once_dismissed(self) -> None:
        # The ticket's history shows staff when a card was dismissed
        self.assertIsNone(self.cards(self.staff)[0]["dismissed_at"])
        self.assertIsNone(self.cards(self.creator)[0]["dismissed_at"])
        dismiss_action(self.row.id, self.staff)
        self.row.refresh_from_db()
        for user in (self.staff, self.handler):
            seen = datetime.datetime.fromisoformat(self.cards(user)[0]["dismissed_at"])
            self.assertAlmostEqual(
                self.row.updated_at, seen, delta=datetime.timedelta(milliseconds=1)
            )


class TestActionApi(ActionTestCase):
    def test_kinds_staff_only(self) -> None:
        self.assertEqual(
            403, self.as_user(self.handler).get("/api/ticket/actions/kinds").status_code
        )
        response = self.as_user(self.staff).get("/api/ticket/actions/kinds")
        self.assertEqual(200, response.status_code)
        [kind] = [k for k in response.json() if k["kind"] == "test_rename"]
        self.assertEqual("Rename", kind["verb"])
        self.assertEqual(
            {
                "key": "category",
                "kind": "text",
                "label": "Category",
                "required": True,
                "choices": [],
                "many": False,
            },
            kind["fields"][0],
        )
        self.assertEqual(
            {"key": "shout", "label": "In capitals", "default": False}, kind["options"][0]
        )

    def test_prepare_and_run_through_the_api(self) -> None:
        path = f"{self.ticket.id}/actions"
        self.assertEqual(
            403, self.post(self.handler, path, {"kind": "test_rename", "params": {}}).status_code
        )
        bad = self.post(
            self.staff, path, {"kind": "test_rename", "params": {"category": "nope", "name": "X"}}
        )
        self.assertEqual(
            (400, "That category doesn't exist."), (bad.status_code, bad.json()["message"])
        )
        made = self.post(
            self.staff, path, {"kind": "test_rename", "params": {"category": "kit", "name": "Gear"}}
        )
        self.assertEqual(200, made.status_code, made.content)
        action_id = made.json()["id"]
        ran = self.post(self.staff, f"{path}/{action_id}/run", {"options": {"shout": False}})
        self.assertEqual((200, "done"), (ran.status_code, ran.json()["status"]))
        again = self.post(self.staff, f"{path}/{action_id}/run", {"options": {"shout": False}})
        self.assertEqual(
            (400, "This card has already run."), (again.status_code, again.json()["message"])
        )

    def test_an_action_of_another_ticket_is_not_found(self) -> None:
        row = self.prepare()
        other = Ticket.objects.create(title="Other", description="x", created_by=self.outsider)
        response = self.post(self.staff, f"{other.id}/actions/{row.id}/run")
        self.assertEqual(404, response.status_code)

    def test_dismiss(self) -> None:
        row = self.prepare()
        path = f"{self.ticket.id}/actions/{row.id}/dismiss"
        self.assertEqual(403, self.post(self.handler, path).status_code)
        response = self.post(self.staff, path)
        self.assertEqual((200, "dismissed"), (response.status_code, response.json()["status"]))
        row.refresh_from_db()
        self.assertEqual(self.staff, row.dismissed_by)
        self.assertEqual(400, self.post(self.staff, path).status_code)

    def test_a_card_labels_an_old_event_crowded_out_of_a_search(self) -> None:
        old = create_event("Nationals")
        Event.objects.filter(pk=old.pk).update(start_date=datetime.date(2001, 1, 1))
        for n in range(25):  # newer titles with the old event's id in them
            create_event(f"Open {old.id} edition {n}")
        old.refresh_from_db()
        self.assertEqual(
            f"Nationals (1 Jan 2001 to {old.end_date:%-d %b %Y})", label(FieldKind.EVENT, old.id)
        )
        self.assertIsNone(label(FieldKind.EVENT, 999999))

    def test_lookup_labels_have_no_contact_details(self) -> None:
        user = User.objects.create_user(
            username="asha@example.com",
            email="asha@example.com",
            phone="9876543210",
            first_name="Asha",
            last_name="Rao",
        )
        player = Player.objects.create(user=user, date_of_birth="2000-01-01", iu_id="IU123")
        event = make_event("Nationals", "2026-10-01", "2026-10-03")
        team = Team.objects.create(name="Hawks")
        from server.tournament.models import Registration

        Registration.objects.create(event=event, team=team, player=player)
        for kind, query in [
            ("player", "asha"),
            ("player", "asha@example.com"),
            ("registration", "Rao"),
        ]:
            with self.subTest(kind=kind, query=query):
                response = self.as_user(self.staff).get(
                    "/api/ticket/actions/lookup", {"kind": kind, "q": query}
                )
                self.assertEqual(200, response.status_code, response.content)
                [found] = response.json()
                self.assertIn("Asha Rao", found["label"])
                self.assertNotIn("example.com", found["label"])
                self.assertNotIn("9876543210", found["label"])
        [found] = (
            self.as_user(self.staff)
            .get("/api/ticket/actions/lookup", {"kind": "event", "q": "nation"})
            .json()
        )
        self.assertEqual(event.id, found["id"])
        self.assertIn("Nationals", found["label"])
        response = self.as_user(self.handler).get("/api/ticket/actions/lookup", {"kind": "team"})
        self.assertEqual(403, response.status_code)

    def test_lookup_of_teams_orders_requests_and_series(self) -> None:
        user = User.objects.create_user(
            username="asha@example.com",
            email="asha@example.com",
            phone="9876543210",
            first_name="Asha",
            last_name="Rao",
        )
        event = make_event("Nationals", "2026-10-01", "2026-10-03")
        hawks = Team.objects.create(name="Hawks")
        Team.objects.create(name="Owls")
        Tournament.objects.create(event=event).teams.add(hawks)
        RazorpayTransaction.objects.create(
            order_id="order_ABC",
            payment_id="pay_1",
            payment_signature="sig",
            amount=75000,
            currency="INR",
            user=user,
            event=event,
            type=RazorpayTransaction.TransactionTypeChoices.PLAYER_REGISTRATION,
        )
        ServiceRequest.objects.create(
            user=user,
            type=ServiceRequestType.REQUEST_SPONSORED_SUBSCRIPTION,
            message="Please, call 9876543210",
        )
        make_series(None)

        def found(kind: str, **params: Any) -> list[dict[str, Any]]:
            response = self.as_user(self.staff).get(
                "/api/ticket/actions/lookup", {"kind": kind, **params}
            )
            self.assertEqual(200, response.status_code, response.content)
            rows: list[dict[str, Any]] = response.json()
            for row in rows:
                self.assertNotIn("example.com", row["label"])
                self.assertNotIn("9876543210", row["label"])
            return rows

        self.assertEqual([{"id": hawks.id, "label": "Hawks"}], found("team", q="", event=event.id))
        self.assertEqual(["Hawks", "Owls"], [t["label"] for t in found("team", q="")])
        [order] = found("order", q="Asha")
        self.assertEqual("order_ABC", order["id"])
        self.assertIn("₹750", order["label"])
        self.assertIn("Player Registration", order["label"])
        self.assertEqual(1, len(found("order", q="", event=event.id)))
        [request] = found("service_request", q="Rao")
        self.assertIn("Request Sponsored Subscription", request["label"])
        [series] = found("series", q="club")
        self.assertEqual("Club series", series["label"])


class TestAnswers(ActionTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.question = TicketQuestion.objects.create(
            ticket=self.ticket,
            intro="We need a few details.",
            fields=[
                {"key": "player", "label": "Incoming player's email", "help": "", "kind": "email"},
                {"key": "date", "label": "Date", "help": "", "kind": "date"},
                {
                    "key": "team",
                    "label": "Team",
                    "help": "",
                    "kind": "choice",
                    "options": ["A", "B"],
                },
                {"key": "note", "label": "Note", "help": "", "kind": "text", "required": False},
            ],
        )
        self.path = f"{self.ticket.id}/questions/{self.question.id}/answer"
        self.good = {"player": " New@Example.com ", "date": "2026-12-01", "team": "B"}

    def test_answer_only_by_creator(self) -> None:
        for user in (self.staff, self.handler, self.outsider):
            response = self.post(user, self.path, {"answers": self.good})
            self.assertIn(response.status_code, (403, 404), user.username)
        response = self.post(self.creator, self.path, {"answers": self.good})
        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual("answered", response.json()["status"])
        self.question.refresh_from_db()
        self.assertEqual(
            {"player": "new@example.com", "date": "2026-12-01", "team": "B"}, self.question.answers
        )
        self.assertIsNotNone(self.question.answered_at)
        self.assertEqual(
            400, self.post(self.creator, self.path, {"answers": self.good}).status_code
        )

    def test_answer_validates_kinds(self) -> None:
        for key, bad in [("player", "nope"), ("date", "tomorrow"), ("team", "C"), ("player", "")]:
            with self.subTest(key=key, bad=bad):
                response = self.post(self.creator, self.path, {"answers": {**self.good, key: bad}})
                self.assertEqual(400, response.status_code)
        self.question.refresh_from_db()
        self.assertEqual("pending", self.question.status)

    def test_answer_refuses_a_question_of_an_unknown_or_id_kind(self) -> None:
        for kind in ("rocket", "player"):
            with self.subTest(kind=kind):
                TicketQuestion.objects.filter(pk=self.question.pk).update(
                    fields=[{"key": "who", "label": "Who", "help": "", "kind": kind}]
                )
                response = self.post(self.creator, self.path, {"answers": {"who": "12"}})
                self.assertEqual(400, response.status_code)
        self.question.refresh_from_db()
        self.assertEqual("pending", self.question.status)

    def test_question_fields_allow_only_what_the_asker_can_type(self) -> None:
        self.assertEqual(
            (Field("day", FieldKind.DATE, "Day"),),
            question_fields([{"key": "day", "label": "Day", "help": "", "kind": "date"}]),
        )
        for spec in ({"key": "who", "label": "Who", "kind": "team"}, {"label": "No key"}):
            with self.subTest(spec=spec), self.assertRaises(ActionInvalid):
                question_fields([spec])

    def test_questions_on_the_ticket(self) -> None:
        for user, count in (
            (self.creator, 1),
            (self.handler, 1),
            (self.staff, 1),
            (self.outsider, 0),
        ):
            data = self.as_user(user).get(f"/api/ticket/{self.ticket.id}").json()
            self.assertEqual(count, len(data["questions"]), user.username)
