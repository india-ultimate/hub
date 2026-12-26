"""A team's own rostering window: the event's, unless staff opened it longer."""

import datetime
from typing import Any
from unittest import mock

from razorpay.resources.order import Order

from server.core.models import Player, Team, User
from server.registration.models import RosterEntry, RosterWindowException
from server.registration.windows import (
    exception_fee,
    exception_for,
    last_rostering_day,
    late_penalty,
    rostering_open,
)
from server.series.models import Role, SeriesRegistration
from server.tests.test_mcp_team_registration import Case as McpCase
from server.tests.test_payment_accounts import PLAYER_FEE, razorpay_order
from server.tests.test_registration_api import ApiCase
from server.tournament.models import Event, Registration
from server.transaction.models import RazorpayTransaction, RazorpayTransactionPlayer
from server.utils import calculate_late_penalty, today

DAY = datetime.timedelta(days=1)
RATE = 10000  # ₹100 a day


def close_rostering(event: Event) -> None:
    """Rostering ended two days ago, with a late fee that never stops."""
    Event.objects.filter(pk=event.pk).update(
        player_registration_start_date=today() - 10 * DAY,
        player_registration_end_date=today() - 2 * DAY,
        player_late_penalty_end_date=None,
        player_late_penalty=RATE,
    )
    event.refresh_from_db()


def open_for(event: Event, team: Team, **fields: Any) -> RosterWindowException:
    defaults: dict[str, Any] = {"until": today() + 3 * DAY, "late_days": 3, "late_fee": 30000}
    return RosterWindowException.objects.create(event=event, team=team, **{**defaults, **fields})


class TestWindows(ApiCase):
    def setUp(self) -> None:
        super().setUp()
        close_rostering(self.event)

    def test_no_exception_matches_event_rules(self) -> None:
        e = self.event
        self.assertIsNone(exception_for(e, self.team))
        self.assertIsNone(exception_for(e, None))
        self.assertEqual(e.last_rostering_day(), last_rostering_day(e, self.team))
        self.assertFalse(rostering_open(e, self.team))
        self.assertTrue(rostering_open(e, self.team, today=today() - 3 * DAY))
        self.assertFalse(rostering_open(e, None, today=today() - 11 * DAY))
        expected = calculate_late_penalty(
            e.player_registration_end_date, e.player_late_penalty, e.player_late_penalty_end_date
        )
        self.assertEqual((2, 2 * RATE), expected)
        self.assertEqual(expected, late_penalty(e, self.team))
        self.assertEqual((1, RATE), late_penalty(e, None, today=today() - DAY))

    def test_exception_opens_past_deadline(self) -> None:
        e = self.event
        exception = open_for(e, self.team)
        self.assertEqual(exception, exception_for(e, self.team))
        self.assertEqual(today() + 3 * DAY, last_rostering_day(e, self.team))
        self.assertTrue(rostering_open(e, self.team))
        self.assertFalse(rostering_open(e, self.team, today=today() + 4 * DAY))
        self.assertEqual((3, 30000), late_penalty(e, self.team))
        # Never shorter than the event's own window
        exception.until = today() - 5 * DAY
        exception.save()
        self.assertEqual(e.last_rostering_day(), last_rostering_day(e, self.team))

    def test_exception_fee_counts_days_to_raise_date(self) -> None:
        e = self.event
        end = e.player_registration_end_date
        self.assertEqual((4, 4 * RATE), exception_fee(e, end + 4 * DAY))
        self.assertEqual((0, 0), exception_fee(e, end))
        self.assertEqual((0, 0), exception_fee(e, end - 3 * DAY))
        # The penalty end date doesn't cut it short
        Event.objects.filter(pk=e.pk).update(player_late_penalty_end_date=end + DAY)
        e.refresh_from_db()
        self.assertEqual((4, 4 * RATE), exception_fee(e, end + 4 * DAY))

    def test_exception_fee_zero_without_rate(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(player_late_penalty=0)
        self.event.refresh_from_db()
        end = self.event.player_registration_end_date
        self.assertEqual((0, 0), exception_fee(self.event, end + 4 * DAY))


class ExceptionCase(ApiCase):
    """Rostering closed; Home has an exception, Away has none."""

    def setUp(self) -> None:
        super().setUp()
        close_rostering(self.event)
        open_for(self.event, self.team)
        self.other = Team.objects.create(name="Away")
        self.series.teams.add(self.other)
        self.tournament.teams.add(self.other)
        self.other_admin = User.objects.create_user("away@x.com", "away@x.com", "pw")
        self.other.admins.add(self.other_admin)

    def free(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(player_fee=0)
        self.event.refresh_from_db()

    def away_player(self, email: str) -> Player:
        p = self.player(email, entry=False, on_series=False)
        SeriesRegistration.objects.create(
            series=self.series, team=self.other, player=p, role=Role.DEFAULT
        )
        return p


class TestCallSites(ExceptionCase):
    def test_add_entry_honours_exception(self) -> None:
        self.free()
        p = self.player("a@x.com", entry=False)
        response = self.web.post(
            f"{self.base}/roster", {"player_id": p.id}, content_type="application/json"
        )
        self.assertEqual(201, response.status_code, response.content)
        self.assertTrue(Registration.objects.filter(player=p, team=self.team).exists())

    def test_other_team_still_closed(self) -> None:
        self.free()
        p = self.away_player("b@x.com")
        response = self.as_user(self.other_admin).post(
            f"/api/registration/{self.event.slug}/team/{self.other.slug}/roster",
            {"player_id": p.id},
            content_type="application/json",
        )
        self.assertEqual(400, response.status_code, response.content)
        self.assertFalse(Registration.objects.filter(player=p).exists())
        legacy = self.as_user(self.other_admin).post(
            f"/api/tournament/{self.event.id}/team/{self.other.id}/roster",
            {"player_id": p.id},
            content_type="application/json",
        )
        self.assertEqual(400, legacy.status_code, legacy.content)
        self.assertIn("Rostering has closed", legacy.json()["message"])

    def test_remove_entry_honours_exception(self) -> None:
        self.free()
        p = self.player("a@x.com", entry=False)
        Registration.objects.create(event=self.event, team=self.team, player=p)
        self.assertEqual(204, self.web.delete(f"{self.base}/roster/{p.id}").status_code)
        self.assertFalse(Registration.objects.filter(player=p).exists())

    def test_swap_honours_exception(self) -> None:
        out = self.player("o@x.com", entry=False)
        Registration.objects.create(event=self.event, team=self.team, player=out)
        new = self.player("n@x.com")
        response = self.web.post(
            f"{self.base}/swap",
            {"out_player_id": out.id, "in_player_id": new.id},
            content_type="application/json",
        )
        self.assertEqual(200, response.status_code, response.content)
        self.assertTrue(Registration.objects.filter(player=new, team=self.team).exists())

    def test_legacy_add_honours_exception(self) -> None:
        self.free()
        p = self.player("a@x.com", entry=False)
        response = self.web.post(
            f"/api/tournament/{self.event.id}/team/{self.team.id}/roster",
            {"player_id": p.id},
            content_type="application/json",
        )
        self.assertEqual(200, response.status_code, response.content)
        self.assertTrue(Registration.objects.filter(player=p, team=self.team).exists())

    def test_legacy_remove_honours_exception(self) -> None:
        self.free()
        p = self.player("a@x.com", entry=False)
        reg = Registration.objects.create(event=self.event, team=self.team, player=p)
        response = self.web.delete(
            f"/api/tournament/{self.event.id}/team/{self.team.id}/roster/{reg.id}"
        )
        self.assertEqual(200, response.status_code, response.content)
        self.assertFalse(Registration.objects.filter(pk=reg.pk).exists())

    def test_status_says_rostering_is_open_for_the_team(self) -> None:
        p = self.player("a@x.com")
        body = self.status().json()
        self.assertEqual((today() + 3 * DAY).isoformat(), body["event"]["last_rostering_day"])
        self.assertEqual("ready", body["roster"]["entries"][0]["state"]["code"])
        self.assertEqual([p.id], body["checkout"]["ready_ids"])


class TestQuoteMatchesCharge(ExceptionCase):
    def checkout(self) -> tuple[int, RazorpayTransaction]:
        p = self.player("a@x.com")
        quote = self.status().json()["checkout"]
        self.assertEqual([p.id], quote["ready_ids"])
        with mock.patch.object(
            Order, "create", autospec=True, return_value=razorpay_order(quote["amount"])
        ):
            response = self.web.post(
                f"{self.base}/checkout",
                {"expected_amount": quote["amount"], "expected_ids": quote["ready_ids"]},
                content_type="application/json",
            )
        self.assertEqual(200, response.status_code, response.content)
        order = RazorpayTransaction.objects.get(order_id=response.json()["order_id"])
        self.assertEqual(quote["amount"], order.amount)
        self.assertEqual(
            [quote["amount"]],
            list(
                RazorpayTransactionPlayer.objects.filter(transaction=order).values_list(
                    "amount", flat=True
                )
            ),
        )
        self.assertEqual(1, RosterEntry.objects.filter(held_by_order=order).count())
        return quote["amount"], order

    def test_quote_equals_charge_with_exception_charged(self) -> None:
        amount, order = self.checkout()
        self.assertEqual(PLAYER_FEE + 30000, amount)
        self.assertEqual(("30000", "3"), (order.notes["penalty_amount"], order.notes["days_late"]))

    def test_quote_equals_charge_with_exception_waived(self) -> None:
        RosterWindowException.objects.update(late_days=0, late_fee=0)
        amount, _ = self.checkout()
        self.assertEqual(PLAYER_FEE, amount)


class TestMcp(McpCase):
    def test_mcp_add_to_roster_honours_exception(self) -> None:
        close_rostering(self.event)
        Event.objects.filter(pk=self.event.pk).update(player_fee=0)
        open_for(self.event, self.team)
        p = self.player("a@x.com", entry=False)
        result = self.confirmed("add_to_roster", {**self.args, "player_ids": [p.id]})
        self.assertTrue(result["structuredContent"]["done"], result)
        self.assertTrue(Registration.objects.filter(player=p, team=self.team).exists())
