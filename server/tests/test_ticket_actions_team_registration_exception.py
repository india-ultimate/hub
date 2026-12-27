"""The card that lets one team register for a tournament after team registration closed."""

import datetime
from typing import Any
from unittest import mock

from django.test import Client
from django.utils import timezone

from server.core.models import Team, User
from server.mcp.tools import team_registration
from server.receipts.money import rupees
from server.registration.models import RosterWindowException
from server.registration.windows import last_rostering_day, late_penalty, team_late_penalty
from server.tests.base import fake_order
from server.tests.test_payment_accounts import TEAM_FEE, open_event
from server.tests.test_ticket_actions_framework import grant, shown
from server.tests.test_ticket_api import HandledTicketTestCase
from server.ticket.actions.base import ActionInvalid
from server.ticket.actions.runner import ActionRefused, prepare, run_action
from server.ticket.models import Ticket, TicketAction, TicketMessage
from server.tournament.models import Event, Tournament
from server.transaction.models import RazorpayTransaction
from server.utils import calculate_late_penalty, today

DAY = datetime.timedelta(days=1)
KIND = "team_registration_exception"


def day(d: datetime.date) -> str:
    return f"{d:%-d %b %Y}"


class TeamRegistrationExceptionCase(HandledTicketTestCase):
    def setUp(self) -> None:
        super().setUp()
        # Team registration closed 3 days before the ticket was raised (today), at ₹500 a day
        self.event = open_event(
            slug="ka-state-open",
            team_registration_start_date=today() - 20 * DAY,
            team_registration_end_date=today() - 3 * DAY,
            team_late_penalty=50000,
        )
        self.team = Team.objects.create(name="Sloppy Discs", slug="sloppy-discs")
        self.team.admins.add(self.creator)
        self.tournament = Tournament.objects.create(event=self.event)
        self.staff = grant(self.staff, "change_event")
        self.until = today() + 5 * DAY

    def prepare(self, until: datetime.date | None = None, **kwargs: Any) -> TicketAction:
        defaults: dict[str, Any] = {"source": "staff", "by": self.staff, "asker": None}
        params = {
            "event": self.event.id,
            "team": self.team.id,
            "until": (until or self.until).isoformat(),
        }
        return prepare(self.ticket, KIND, params, **{**defaults, **kwargs})

    def blocks(self, row: TicketAction) -> list[str]:
        return [c["text"] for c in shown(row, self.staff)["checks"] if c["level"] == "block"]


class TestTeamRegistrationException(TeamRegistrationExceptionCase):
    def test_preview_shows_fee_and_dates(self) -> None:
        row = self.prepare()
        data = shown(row, self.staff)
        self.assertEqual(
            [
                {
                    "label": "Team registration closes",
                    "before": day(today() - 3 * DAY),
                    "after": day(self.until),
                    "staff_only": False,
                }
            ],
            data["changes"],
        )
        self.assertEqual(
            ["Late fee ₹1,500 for the team (3 days late at ₹500 a day)"], data["money"]
        )
        self.assertEqual([], self.blocks(row))
        self.assertTrue(data["can_run"], data["cannot_run_reason"])
        self.assertEqual(
            [{"key": "charge_late_fee", "label": "Charge the late fee", "value": True}],
            [{k: o[k] for k in ("key", "label", "value")} for o in data["options"]],
        )
        TicketAction.objects.filter(pk=row.pk).update(options={"charge_late_fee": False})
        row.refresh_from_db()
        self.assertEqual(["Late fee waived"], shown(row, self.staff)["money"])

    def test_creator_sees_the_card_without_money(self) -> None:
        data = shown(self.prepare(), self.creator)
        self.assertIsNone(data["money"])
        self.assertFalse(data["can_run"])
        self.assertEqual("Team registration closes", data["changes"][0]["label"])

    def test_no_rate_disables_the_fee(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(team_late_penalty=0)
        row = self.prepare()
        self.assertEqual({"charge_late_fee": False}, row.options)
        option = shown(row, self.staff)["options"][0]
        self.assertEqual("This event has no late fee.", option["disabled_reason"])

    def test_no_days_late_says_no_late_fee(self) -> None:
        # Raised the day before team registration closed
        Ticket.objects.filter(pk=self.ticket.pk).update(created_at=timezone.now() - 4 * DAY)
        self.ticket.refresh_from_db()
        self.assertEqual(["No late fee"], shown(self.prepare(), self.staff)["money"])

    def test_run_opens_registration_for_the_team(self) -> None:
        row = run_action(self.prepare().id, self.staff, {})
        self.assertEqual("done", row.status)
        exception = RosterWindowException.objects.get(event=self.event, team=self.team)
        self.assertEqual(
            (None, self.until, 3, 150000, self.staff, self.ticket),
            (
                exception.until,
                exception.team_until,
                exception.team_late_days,
                exception.team_late_fee,
                exception.granted_by,
                exception.ticket,
            ),
        )
        self.assertEqual(
            f"Done: Sloppy Discs can register until {day(self.until)}"
            " at /tournament/ka-state-open/team/sloppy-discs/registration.",
            TicketMessage.objects.get(ticket=self.ticket).message,
        )
        # Rostering and its late fee stay the event's
        self.assertEqual(self.event.last_rostering_day(), last_rostering_day(self.event, self.team))
        self.assertEqual((0, 0), late_penalty(self.event, self.team))

    def test_keeps_a_roster_exception(self) -> None:
        RosterWindowException.objects.create(
            event=self.event, team=self.team, until=today() + DAY, late_days=1, late_fee=100
        )
        run_action(self.prepare().id, self.staff, {"charge_late_fee": False})
        exception = RosterWindowException.objects.get()
        self.assertEqual(
            (today() + DAY, 1, 100, self.until, 0, 0),
            (
                exception.until,
                exception.late_days,
                exception.late_fee,
                exception.team_until,
                exception.team_late_days,
                exception.team_late_fee,
            ),
        )

    def test_already_registered_blocks(self) -> None:
        row = self.prepare()
        self.tournament.teams.add(self.team)
        text = f"Sloppy Discs is already registered for {self.event.title}."
        self.assertEqual([text], self.blocks(row))
        with self.assertRaisesMessage(ActionRefused, text):
            run_action(row.id, self.staff, {})
        self.assertFalse(RosterWindowException.objects.exists())
        self.assertEqual("pending", TicketAction.objects.get(pk=row.pk).status)

    def test_partial_team_may_pay_the_rest(self) -> None:
        self.tournament.partial_teams.add(self.team)
        self.assertEqual([], self.blocks(self.prepare()))

    def test_until_in_past_blocks(self) -> None:
        row = self.prepare(until=today() - DAY)
        self.assertEqual(["The new date has passed."], self.blocks(row))
        with self.assertRaisesMessage(ActionRefused, "The new date has passed."):
            run_action(row.id, self.staff, {})
        self.assertFalse(RosterWindowException.objects.exists())

    def test_started_event_blocks(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(start_date=today())
        row = self.prepare(until=today())
        self.assertIn(f"{self.event.title} has already started.", self.blocks(row))

    def test_after_event_start_blocks(self) -> None:
        row = self.prepare(until=self.event.start_date + DAY)
        text = f"The new date is after the event starts on {day(self.event.start_date)}."
        self.assertEqual([text], self.blocks(row))

    def test_until_inside_the_events_own_window_blocks(self) -> None:
        last = today() + 3 * DAY
        Event.objects.filter(pk=self.event.pk).update(team_late_penalty_end_date=last)
        text = f"Team registration is already open until {day(last)}."
        row = self.prepare(until=last)
        self.assertEqual([text], self.blocks(row))
        self.assertEqual([], self.blocks(self.prepare(until=last + DAY)))

    def test_no_tournament_blocks(self) -> None:
        self.tournament.delete()
        text = f"{self.event.title} has no tournament to register for."
        self.assertEqual([text], self.blocks(self.prepare()))

    def test_asker_not_admin_refused(self) -> None:
        with self.assertRaisesMessage(ActionInvalid, "Only an admin of Sloppy Discs can ask"):
            self.prepare(source="ai", by=None, asker=self.outsider)
        self.assertEqual("ai", self.prepare(source="ai", by=None, asker=self.creator).source)

    def test_needs_change_event(self) -> None:
        self.staff.user_permissions.clear()
        self.staff = User.objects.get(pk=self.staff.pk)
        with self.assertRaisesMessage(ActionRefused, "server.change_event"):
            run_action(self.prepare().id, self.staff, {})


class TestRegistrationHonoursIt(TeamRegistrationExceptionCase):
    def setUp(self) -> None:
        super().setUp()
        self.other = Team.objects.create(name="Other Discs", slug="other-discs")
        self.other.admins.add(self.creator)
        self.web = Client()
        self.web.force_login(self.creator)

    def order(self, team: Team, amount: int = TEAM_FEE + 150000) -> Any:
        with mock.patch(
            "server.transaction.client.razorpay.create_order", return_value=fake_order(amount)
        ):
            return self.web.post(
                "/api/transactions/razorpay",
                data={"team_id": team.id, "event_id": self.event.id, "expected_amount": amount},
                content_type="application/json",
            )

    def register_free(self, team: Team) -> Any:
        return self.web.put(
            f"/api/tournament/{self.tournament.id}/register-team",
            {"team_id": team.id},
            content_type="application/json",
        )

    def team_step(self, team: Team) -> dict[str, Any]:
        body = self.web.get(f"/api/registration/{self.event.slug}/team/{team.slug}").json()
        step: dict[str, Any] = next(s for s in body["steps"] if s["key"] == "team_fee")
        return step

    def test_the_team_pays_its_frozen_late_fee_and_others_stay_shut(self) -> None:
        self.assertEqual(400, self.order(self.team).status_code)
        self.assertEqual("locked", self.team_step(self.team)["state"])
        run_action(self.prepare().id, self.staff, {})

        response = self.order(self.team)
        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual("₹6,500", self.team_step(self.team)["callout"]["text"])
        self.assertEqual(400, self.order(self.other).status_code)
        self.assertEqual("locked", self.team_step(self.other)["state"])

    def test_a_free_event_lets_only_that_team_register(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(team_fee=0, partial_team_fee=0)
        self.assertEqual(400, self.register_free(self.team).status_code)
        run_action(self.prepare().id, self.staff, {})

        self.assertEqual(200, self.register_free(self.team).status_code)
        self.assertEqual(400, self.register_free(self.other).status_code)
        self.assertEqual([self.team], list(self.tournament.teams.all()))

    def assert_charges(self, amount: int) -> None:
        """The order, the registration page's quote and the MCP quote all charge `amount`."""
        response = self.order(self.team, amount)
        self.assertEqual(200, response.status_code, response.content)
        transaction = RazorpayTransaction.objects.get(order_id=response.json()["order_id"])
        self.assertEqual(amount, transaction.amount)
        self.assertEqual(rupees(amount), self.team_step(self.team)["callout"]["text"])
        self.assertEqual(amount, team_registration._fee(self.event, self.team)["team_fee"])

    def test_a_waived_fee_charges_the_team_fee_alone(self) -> None:
        run_action(self.prepare().id, self.staff, {"charge_late_fee": False})
        self.assert_charges(TEAM_FEE)

    def test_the_fee_frozen_when_asked_beats_the_live_one(self) -> None:
        # Raised 1 day late: ₹500 frozen, though today is 3 days late
        Ticket.objects.filter(pk=self.ticket.pk).update(created_at=timezone.now() - 2 * DAY)
        self.ticket.refresh_from_db()
        run_action(self.prepare().id, self.staff, {})
        self.assert_charges(TEAM_FEE + 50000)


class TestTeamLatePenalty(TeamRegistrationExceptionCase):
    def test_frozen_on_the_exception_else_the_events(self) -> None:
        e = self.event
        live = calculate_late_penalty(
            e.team_registration_end_date, e.team_late_penalty, e.team_late_penalty_end_date
        )
        self.assertEqual((3, 150000), live)
        self.assertEqual(live, team_late_penalty(e, self.team))
        self.assertEqual(live, team_late_penalty(e, None))
        # A roster exception alone leaves the team fee to the event
        exception = RosterWindowException.objects.create(event=e, team=self.team, until=self.until)
        self.assertEqual(live, team_late_penalty(e, self.team))
        exception.team_until, exception.team_late_days, exception.team_late_fee = self.until, 1, 7
        exception.save()
        self.assertEqual((1, 7), team_late_penalty(e, self.team))
        self.assertEqual(live, team_late_penalty(e, Team.objects.create(name="Others")))
