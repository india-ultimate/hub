"""Roster limits on the paths a review found: swaps, batches, roles, moves, emails."""

import tempfile
from pathlib import Path
from typing import Any
from unittest import mock

from django.core.management import call_command

from server.core.models import Player, Team
from server.registration.emails import email_team_over_limit
from server.registration.models import RosterEntry
from server.registration.swap import swap_player
from server.series.models import Role, SeriesRegistration
from server.task.models import Task
from server.tests import test_registration_api as api
from server.tests import test_ticket_actions_roster as tickets
from server.ticket.actions.runner import ActionRefused
from server.ticket.models import TicketAction
from server.tournament.models import Event, Registration
from server.tournament.utils import change_role, roster_player


class LimitApiCase(api.OneOffApiCase):
    def setUp(self) -> None:
        super().setUp()
        Event.objects.filter(pk=self.event.pk).update(max_roster_players=2)
        self.event.refresh_from_db()

    def rostered(
        self,
        email: str,
        role: str = Role.DEFAULT,
        playing: bool = True,
        match_up: str = Player.MatchupTypes.FEMALE,
    ) -> Player:
        p = self.player(email, match_up, on_series=False, entry=False)
        Registration.objects.create(
            event=self.event, team=self.team, player=p, role=role, is_playing=playing
        )
        return p


class TestSwapOverTheLimit(LimitApiCase):
    def test_a_like_for_like_swap_works_while_over(self) -> None:
        out = self.rostered("a@x.com")
        self.rostered("b@x.com")
        self.rostered("c@x.com")  # 3 paid, limit 2
        new = self.player("n@x.com", on_series=False)
        r = self.swap(out, new)
        self.assertEqual(200, r.status_code, r.content)
        self.assertEqual(3, Registration.objects.filter(event=self.event, team=self.team).count())
        self.assertTrue(Registration.objects.filter(player=new).exists())

    def test_the_ticket_swap_works_while_over(self) -> None:
        out = self.rostered("a@x.com")
        self.rostered("b@x.com")
        self.rostered("c@x.com")
        new = self.player("n@x.com", on_series=False, entry=False)
        reg = Registration.objects.get(player=out)
        swap_player(reg, new, self.admin)
        self.assertEqual(3, Registration.objects.filter(event=self.event, team=self.team).count())
        self.assertTrue(Registration.objects.filter(player=new).exists())


M = Player.MatchupTypes.MALE


class TestSwapAtTheMatchingLimit(LimitApiCase):
    def setUp(self) -> None:
        super().setUp()
        Event.objects.filter(pk=self.event.pk).update(max_roster_players=None, max_roster_male=1)
        self.event.refresh_from_db()

    def test_a_male_for_a_male_at_the_cap_works(self) -> None:
        out = self.rostered("a@x.com", match_up=M)
        new = self.player("n@x.com", M, on_series=False)
        self.assertEqual(200, self.swap(out, new).status_code)

    def test_a_male_for_a_male_works_while_over(self) -> None:
        out = self.rostered("a@x.com", match_up=M)
        self.rostered("b@x.com", match_up=M)
        new = self.player("n@x.com", M, on_series=False)
        r = self.swap(out, new)
        self.assertEqual(200, r.status_code, r.content)

    def test_a_male_for_a_female_at_the_cap_is_refused(self) -> None:
        self.rostered("a@x.com", match_up=M)
        out = self.rostered("f@x.com")
        new = self.player("n@x.com", M, on_series=False)
        self.assertEqual(409, self.swap(out, new).status_code)


class TestCheckoutBatch(LimitApiCase):
    def order(self, *players: Player) -> Any:
        data = {
            "team_id": self.team.id,
            "event_id": self.event.id,
            "player_ids": [p.id for p in players],
        }
        with mock.patch("server.transaction.client.razorpay.create_order", return_value=None):
            return self.web.post(
                "/api/transactions/razorpay", data, content_type="application/json"
            )

    def test_a_batch_cant_overshoot(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(max_roster_players=3)
        self.event.refresh_from_db()
        self.rostered("a@x.com")
        ps = [self.player(f"n{i}@x.com", on_series=False) for i in range(3)]  # 1 spot left... 2
        r = self.order(*ps)
        self.assertEqual(400, r.status_code, r.content)
        self.assertEqual("You can only roster 3 total players", r.json()["message"])

    def test_a_batch_cant_overshoot_the_male_cap(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(max_roster_players=None, max_roster_male=1)
        self.event.refresh_from_db()
        ps = [self.player(f"n{i}@x.com", M, on_series=False) for i in range(2)]
        r = self.order(*ps)
        self.assertEqual(400, r.status_code, r.content)
        self.assertEqual("You can only roster 1 male players", r.json()["message"])

    def test_staff_in_a_batch_take_no_spot(self) -> None:
        self.rostered("a@x.com")
        p = self.player("n@x.com", on_series=False)
        coaches = []
        for i in range(2):
            c = self.player(f"c{i}@x.com", on_series=False, tier="community", entry=False)
            RosterEntry.objects.create(event=self.event, team=self.team, player=c, role=Role.COACH)
            coaches.append(c)
        # Past the caps it only fails at Razorpay, as the mocked order is None.
        self.assertEqual(502, self.order(p, *coaches).status_code)


class TestRosterPlayerAndRoles(LimitApiCase):
    def test_roster_player_refuses_past_the_limit(self) -> None:
        self.rostered("a@x.com")
        self.rostered("b@x.com")
        p = self.player("n@x.com", on_series=False, entry=False)
        reg, error = roster_player(self.event, self.team, p)
        self.assertEqual(
            (None, "You can only roster 2 total players"), (reg, error and error["message"])
        )

    def test_roster_player_takes_staff_past_the_limit(self) -> None:
        self.rostered("a@x.com")
        self.rostered("b@x.com")
        p = self.player("n@x.com", on_series=False, entry=False)
        reg, error = roster_player(self.event, self.team, p, role=Role.COACH, is_playing=False)
        self.assertIsNone(error)
        self.assertIsNotNone(reg)

    def test_promoting_staff_to_playing_is_refused_past_the_limit(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(player_fee=0, non_player_fee=0)
        self.event.refresh_from_db()
        self.rostered("a@x.com")
        self.rostered("b@x.com")
        coach = self.rostered("c@x.com", role=Role.COACH, playing=False)
        reg = Registration.objects.get(player=coach)
        error = change_role(reg, Role.DEFAULT, True)
        self.assertEqual("You can only roster 2 total players", error and error["message"])


class TestAddToEventRoster(LimitApiCase):
    def test_the_command_stops_at_the_limit(self) -> None:
        self.rostered("a@x.com")
        self.rostered("b@x.com")
        self.player("n@x.com", on_series=False, entry=False)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "p.csv"
            path.write_text("email\nn@x.com\n")
            call_command(
                "add_to_event_roster",
                path,
                team_id=self.team.id,
                event_id=self.event.id,
                stderr=mock.MagicMock(),
            )
        self.assertEqual(2, Registration.objects.filter(event=self.event, team=self.team).count())


class OffSeriesMove(tickets.MoveCase):
    def setUp(self) -> None:
        super().setUp()
        Event.objects.filter(pk=self.event.pk).update(series=None, max_roster_players=2)
        self.event.refresh_from_db()
        SeriesRegistration.objects.filter(player=self.her).delete()
        for email in ("f1@x.com", "f2@x.com"):
            p = self.player(email, entry=False, on_series=False)
            Registration.objects.create(event=self.event, team=self.target, player=p)


class TestMoveOffSeries(OffSeriesMove):
    def test_a_move_past_the_limit_is_refused(self) -> None:
        row = self.move()
        self.assertEqual(
            [
                (
                    "You can only roster 2 total players. Tick Move even though it breaks the "
                    "team's player limits to override."
                )
            ],
            self.checks(row),
        )
        with self.assertRaises(ActionRefused):
            self.run_card(row)

    def test_the_override_allows_it(self) -> None:
        row = self.move()
        TicketAction.objects.filter(pk=row.pk).update(options={"over_limit_ok": True})
        row.refresh_from_db()
        self.assertEqual([], self.checks(row))
        self.assertEqual("done", self.run_card(row, over_limit_ok=True).status)


class TestEmailEscaping(LimitApiCase):
    def test_names_with_markup_are_escaped_in_the_html(self) -> None:
        Team.objects.filter(pk=self.team.pk).update(name='A <b>"Bad"</b> & Co')
        Event.objects.filter(pk=self.event.pk).update(title='Open <script>"x"</script>')
        self.team.refresh_from_db()
        self.event.refresh_from_db()
        email_team_over_limit(self.event, self.team, [(None, 3, 2)])
        data = Task.objects.get(type=Task.TaskType.SEND_EMAIL).data
        html = data["html_content"]
        self.assertNotIn("<script>", html)
        self.assertNotIn("<b>", html)
        self.assertIn("&lt;script&gt;", html)


class TestEmailNamesTheLimit(LimitApiCase):
    def test_the_email_says_which_limit_and_by_how_many(self) -> None:
        email_team_over_limit(self.event, self.team, [("F", 3, 2)])
        data = Task.objects.get(type=Task.TaskType.SEND_EMAIL).data
        line = "3 female-matching players, the limit is 2"
        self.assertIn(
            f"{self.team.name}'s roster for {self.event.title} is over the limit: {line}.",
            data["body"],
        )
        self.assertIn("until 1 female-matching player is removed", data["body"])
        self.assertIn(line, data["html_content"])
