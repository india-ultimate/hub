"""The card that lets one team keep adding players after rostering closed."""

import datetime
from typing import Any

from django.utils import timezone

from server.core.models import Team, User
from server.registration.models import RosterWindowException
from server.tests.test_payment_accounts import open_event
from server.tests.test_ticket_actions_framework import grant, shown
from server.tests.test_ticket_api import HandledTicketTestCase
from server.ticket.actions.base import ActionInvalid
from server.ticket.actions.runner import ActionRefused, prepare, run_action
from server.ticket.models import Ticket, TicketAction, TicketMessage
from server.tournament.models import Event, Tournament
from server.utils import today

DAY = datetime.timedelta(days=1)


def day(d: datetime.date) -> str:
    return f"{d:%-d %b %Y}"


class RosterExceptionCase(HandledTicketTestCase):
    def setUp(self) -> None:
        super().setUp()
        # Rostering closed 4 days before the ticket was raised (today), at ₹100 a day
        self.event = open_event(
            player_registration_start_date=today() - 20 * DAY,
            player_registration_end_date=today() - 4 * DAY,
            player_late_penalty=10000,
        )
        self.team = Team.objects.create(name="Sloppy Discs")
        self.team.admins.add(self.creator)
        self.tournament = Tournament.objects.create(event=self.event)
        self.tournament.teams.add(self.team)
        self.staff = grant(self.staff, "change_event")
        self.until = today() + 5 * DAY

    def prepare(self, until: datetime.date | None = None, **kwargs: Any) -> TicketAction:
        defaults: dict[str, Any] = {"source": "staff", "by": self.staff, "asker": None}
        params = {
            "event": self.event.id,
            "team": self.team.id,
            "until": (until or self.until).isoformat(),
        }
        return prepare(self.ticket, "roster_exception", params, **{**defaults, **kwargs})

    def blocks(self, row: TicketAction) -> list[str]:
        return [c["text"] for c in shown(row, self.staff)["checks"] if c["level"] == "block"]


class TestRosterException(RosterExceptionCase):
    def test_preview_shows_fee_and_dates(self) -> None:
        row = self.prepare()
        data = shown(row, self.staff)
        self.assertEqual(
            [
                {
                    "label": "Roster closes",
                    "before": day(today() - 4 * DAY),
                    "after": day(self.until),
                    "staff_only": False,
                }
            ],
            data["changes"],
        )
        self.assertEqual(["Late fee ₹400 per player (4 days late at ₹100 a day)"], data["money"])
        self.assertEqual([], self.blocks(row))
        self.assertTrue(data["can_run"], data["cannot_run_reason"])
        self.assertEqual(
            [{"key": "charge_late_fee", "label": "Charge the late fee", "value": True}],
            [{k: o[k] for k in ("key", "label", "value")} for o in data["options"]],
        )
        TicketAction.objects.filter(pk=row.pk).update(options={"charge_late_fee": False})
        row.refresh_from_db()
        self.assertEqual(["Late fee waived"], shown(row, self.staff)["money"])

    def test_no_rate_disables_the_fee(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(player_late_penalty=0)
        row = self.prepare()
        self.assertEqual({"charge_late_fee": False}, row.options)
        option = shown(row, self.staff)["options"][0]
        self.assertEqual("This event has no late fee.", option["disabled_reason"])

    def test_run_creates_exception(self) -> None:
        row = run_action(self.prepare().id, self.staff, {})
        self.assertEqual("done", row.status)
        exception = RosterWindowException.objects.get(event=self.event, team=self.team)
        self.assertEqual(
            (self.until, 4, 40000, self.staff, self.ticket),
            (
                exception.until,
                exception.late_days,
                exception.late_fee,
                exception.granted_by,
                exception.ticket,
            ),
        )
        self.assertEqual(
            f"Done: Sloppy Discs can add players until {day(self.until)}.",
            TicketMessage.objects.get(ticket=self.ticket).message,
        )

    def test_waived_run_and_replacing_an_exception(self) -> None:
        RosterWindowException.objects.create(
            event=self.event, team=self.team, until=today() + DAY, late_days=1, late_fee=100
        )
        row = self.prepare()
        data = shown(row, self.staff)
        self.assertEqual(day(today() + DAY), data["changes"][0]["before"])
        warning = f"Sloppy Discs already has an exception until {day(today() + DAY)}."
        self.assertIn(
            f"{warning} This replaces it.",
            [c["text"] for c in data["checks"] if c["level"] == "warn"],
        )
        run_action(row.id, self.staff, {"charge_late_fee": False})
        exception = RosterWindowException.objects.get()
        self.assertEqual(
            (self.until, 0, 0), (exception.until, exception.late_days, exception.late_fee)
        )

    def test_until_in_past_blocks(self) -> None:
        row = self.prepare(until=today() - DAY)
        self.assertEqual(["The new date has passed."], self.blocks(row))
        with self.assertRaisesMessage(ActionRefused, "The new date has passed."):
            run_action(row.id, self.staff, {})
        self.assertFalse(RosterWindowException.objects.exists())

    def test_after_event_start_blocks(self) -> None:
        row = self.prepare(until=self.event.start_date + DAY)
        text = f"The new date is after the event starts on {day(self.event.start_date)}."
        self.assertEqual([text], self.blocks(row))
        with self.assertRaises(ActionRefused):
            run_action(row.id, self.staff, {})
        self.assertFalse(RosterWindowException.objects.exists())

    def test_until_inside_the_events_own_window_blocks(self) -> None:
        # The late window runs 3 more days, so nothing earlier opens anything
        last = today() + 3 * DAY
        Event.objects.filter(pk=self.event.pk).update(player_late_penalty_end_date=last)
        text = f"Rostering is already open for Sloppy Discs until {day(last)}."
        for until in (last, last - DAY):
            row = self.prepare(until=until)
            self.assertEqual([text], self.blocks(row))
            with self.assertRaisesMessage(ActionRefused, text):
                run_action(row.id, self.staff, {})
        self.assertFalse(RosterWindowException.objects.exists())
        self.assertEqual([], self.blocks(self.prepare(until=last + DAY)))

    def test_no_days_late_says_no_late_fee(self) -> None:
        # Raised the day before rostering closed
        Ticket.objects.filter(pk=self.ticket.pk).update(created_at=timezone.now() - 5 * DAY)
        self.ticket.refresh_from_db()
        self.assertEqual(["No late fee"], shown(self.prepare(), self.staff)["money"])

    def test_asker_not_admin_refused(self) -> None:
        with self.assertRaisesMessage(ActionInvalid, "Only an admin of Sloppy Discs can ask"):
            self.prepare(source="ai", by=None, asker=self.outsider)
        self.assertEqual("ai", self.prepare(source="ai", by=None, asker=self.creator).source)

    def test_stale_team_withdrawn_blocks(self) -> None:
        row = self.prepare()
        self.tournament.teams.remove(self.team)
        text = f"Sloppy Discs isn't registered for {self.event.title}."
        self.assertEqual([text], self.blocks(row))
        with self.assertRaisesMessage(ActionRefused, text):
            run_action(row.id, self.staff, {})
        self.assertFalse(RosterWindowException.objects.exists())
        self.assertEqual("pending", TicketAction.objects.get(pk=row.pk).status)

    def test_needs_change_event(self) -> None:
        self.staff.user_permissions.clear()
        self.staff = User.objects.get(pk=self.staff.pk)
        with self.assertRaisesMessage(ActionRefused, "server.change_event"):
            run_action(self.prepare().id, self.staff, {})

    def test_unknown_team_is_refused(self) -> None:
        with self.assertRaisesMessage(ActionInvalid, "That team doesn't exist."):
            prepare(
                self.ticket,
                "roster_exception",
                {"event": self.event.id, "team": 999999, "until": self.until.isoformat()},
                source="staff",
                by=self.staff,
                asker=None,
            )
