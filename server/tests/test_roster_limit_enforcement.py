"""An event's own roster limit: where it is enforced, shown and emailed."""

from typing import Any
from unittest import mock
from urllib.parse import parse_qs, urlparse

from django.contrib.admin.sites import site
from django.test import RequestFactory

from server.admin import EventAdmin
from server.core.models import Player, Team, User
from server.registration.limits import removal_ticket_href, teams_over_limit
from server.registration.models import RosterEntry
from server.registration.state import build_context, entry_reasons, meter, status_payload
from server.series.models import Role
from server.task.models import Task
from server.tests.test_registration_state import OneOffStateCase
from server.tournament.models import Event, Registration
from server.tournament.utils import can_register_player_to_series_event


class LimitCase(OneOffStateCase):
    def setUp(self) -> None:
        super().setUp()
        self.set_limit(2)

    def set_limit(self, n: int | None) -> None:
        Event.objects.filter(pk=self.event.pk).update(max_roster_players=n)
        self.event.refresh_from_db()

    def set_matching(self, male: int | None, female: int | None) -> None:
        Event.objects.filter(pk=self.event.pk).update(
            max_roster_male=male, max_roster_female=female
        )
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

    def payload(self, viewer: User | None = None) -> dict[str, Any]:
        ctx = build_context(self.event, self.team, viewer or self.admin)
        return status_payload(ctx, "/x")

    def run_action(self, *events: Event) -> list[str]:
        admin = EventAdmin(Event, site)
        request = RequestFactory().post("/")
        with mock.patch.object(admin, "message_user") as said:
            admin.email_teams_over_limit(
                request, Event.objects.filter(pk__in=[e.pk for e in events])
            )
        return [call.args[1] for call in said.call_args_list]

    def roster_callout(self, viewer: User | None = None) -> Any:
        steps = self.payload(viewer)["steps"]
        return next(s for s in steps if s["key"] == "roster")["callout"]


class TestCapWithoutSeries(LimitCase):
    def test_the_event_limit_stops_a_row_past_it(self) -> None:
        self.rostered("a@x.com")
        self.rostered("b@x.com")
        p = self.player("c@x.com", on_series=False)
        reason = self.reasons()[p.id]
        self.assertEqual(("limit.total", "Roster full"), (reason.code, reason.text))

    def test_a_coach_takes_no_spot(self) -> None:
        self.rostered("a@x.com")
        self.rostered("b@x.com")
        coach = self.player("c@x.com", on_series=False, entry=False, tier="community")
        RosterEntry.objects.create(event=self.event, team=self.team, player=coach, role=Role.COACH)
        self.assertEqual("ready", self.reasons()[coach.id].code)

    def test_no_limit_no_cap(self) -> None:
        self.set_limit(None)
        for i in range(4):
            self.rostered(f"{i}@x.com")
        p = self.player("z@x.com", on_series=False)
        self.assertEqual("ready", self.reasons()[p.id].code)

    def test_the_meter_shows_the_limit(self) -> None:
        self.rostered("a@x.com")
        ctx = build_context(self.event, self.team, self.admin)
        self.assertEqual(2, meter(ctx, entry_reasons(ctx))["max_total"])


class TestStricterOfTwoLimits(LimitCase):
    def test_the_event_limit_beats_a_looser_series_one(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(series=self.series, max_roster_players=1)
        self.event.refresh_from_db()
        self.player("a@x.com")
        b = self.player("b@x.com")
        self.assertEqual("limit.total", self.reasons()[b.id].code)
        ctx = build_context(self.event, self.team, self.admin)
        self.assertEqual(1, meter(ctx, entry_reasons(ctx))["max_total"])


class TestCanRegister(LimitCase):
    def test_refuses_past_the_limit_without_a_series(self) -> None:
        self.rostered("a@x.com")
        self.rostered("b@x.com")
        p = self.player("c@x.com", on_series=False, entry=False)
        ok, error = can_register_player_to_series_event(self.event, self.team, p)
        self.assertEqual(
            (False, "You can only roster 2 total players"), (ok, error and error["message"])
        )

    def test_staff_roles_dont_count_either_way(self) -> None:
        self.rostered("a@x.com")
        self.rostered("b@x.com", role=Role.COACH, playing=False)
        p = self.player("c@x.com", on_series=False, entry=False)
        self.assertEqual(
            (True, None), can_register_player_to_series_event(self.event, self.team, p)
        )
        coach = self.player("d@x.com", on_series=False, entry=False)
        self.rostered("e@x.com")
        self.assertEqual(
            (True, None),
            can_register_player_to_series_event(self.event, self.team, coach, playing=False),
        )

    def test_a_series_event_uses_the_stricter_limit(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(series=self.series, max_roster_players=1)
        self.event.refresh_from_db()
        self.rostered("a@x.com")
        p = self.player("b@x.com", entry=False)
        ok, error = can_register_player_to_series_event(self.event, self.team, p)
        self.assertEqual(
            (False, "You can only roster 1 total players"), (ok, error and error["message"])
        )


class TestLimitHelpers(LimitCase):
    def test_counts_and_over(self) -> None:
        for i in range(4):
            self.rostered(f"{i}@x.com")
        self.rostered("c@x.com", role=Role.COACH, playing=False)
        self.assertEqual([(self.team, [(None, 4, 2)])], teams_over_limit(self.event))

    def test_nothing_over_without_a_limit(self) -> None:
        for i in range(3):
            self.rostered(f"{i}@x.com")
        self.set_limit(None)
        self.assertEqual([], teams_over_limit(self.event))

    def test_the_ticket_link_is_private(self) -> None:
        q = parse_qs(urlparse(removal_ticket_href(self.event, self.team, [(None, 4, 2)])).query)
        self.assertEqual(["1"], q["private"])

    def test_the_ticket_link_is_prefilled(self) -> None:
        href = removal_ticket_href(self.event, self.team, [(None, 4, 2)])
        url = urlparse(href)
        q = parse_qs(url.query)
        self.assertEqual("/tickets/new", url.path)
        self.assertEqual(["Tournament"], q["category"])
        self.assertEqual(
            [f"Remove 2 players from Home's roster for {self.event.title}"], q["title"]
        )
        self.assertEqual(
            f"Our roster for {self.event.title} is over the limit: 4 players, the limit is 2. "
            "Please remove 2 players and refund them:\n1. \n2. ",
            q["description"][0],
        )

    def test_one_player_is_singular(self) -> None:
        q = parse_qs(urlparse(removal_ticket_href(self.event, self.team, [(None, 3, 2)])).query)
        self.assertTrue(q["title"][0].startswith("Remove 1 player from"))


class TestOverLimitCallout(LimitCase):
    def over(self, n: int) -> None:
        for i in range(2 + n):
            self.rostered(f"{i}@x.com")

    def test_an_admin_gets_the_ticket_button(self) -> None:
        self.over(3)
        c = self.roster_callout()
        self.assertEqual("blocked", c["kind"])
        self.assertEqual(
            "Registration not valid: 5 players, the limit is 2. Remove 3 players by raising a ticket "
            "that names them; each is refunded to whoever paid.",
            c["text"],
        )
        self.assertEqual("Raise a ticket", c["action"]["label"])
        self.assertTrue(c["action"]["href"].startswith("/tickets/new?"))
        # The page shows it as a short list
        detail = "Remove 3 players by raising a ticket that names them. Each is refunded to whoever paid."
        self.assertEqual(
            ("Registration not valid", ["5 players · limit 2"], detail),
            (c["title"], c["lines"], c["detail"]),
        )

    def test_one_over_is_singular(self) -> None:
        self.over(1)
        self.assertIn("Remove 1 player by", self.roster_callout()["text"])

    def test_a_member_sees_no_button(self) -> None:
        self.over(1)
        member = Player.objects.get(user__email="0@x.com").user
        c = self.roster_callout(member)
        self.assertIsNone(c["action"])
        self.assertTrue(
            c["text"].endswith("Your team's admins need to raise a ticket naming them.")
        )

    def test_staff_get_a_neutral_line(self) -> None:
        self.over(1)
        staff = User.objects.create_user("st@x.com", "st@x.com", "pw", is_staff=True)
        c = self.roster_callout(staff)
        self.assertIsNone(c["action"])
        self.assertTrue(c["text"].endswith("The team's admins need to raise a ticket naming them."))

    def test_not_all_set_while_over(self) -> None:
        self.over(1)
        p = self.payload()
        self.assertFalse(p["all_set"])
        self.assertNotEqual("done", next(s for s in p["steps"] if s["key"] == "roster")["state"])

    def test_at_the_limit_is_fine(self) -> None:
        self.over(0)
        self.assertNotEqual("blocked", (self.roster_callout() or {}).get("kind"))


class TestEmailAdminAction(LimitCase):
    def test_each_team_admins_get_one_email(self) -> None:
        for i in range(4):
            self.rostered(f"{i}@x.com")
        second = User.objects.create_user("two@x.com", "two@x.com", "pw")
        self.team.admins.add(second)
        noemail = User.objects.create_user("n@x.com", "", "pw")
        self.team.admins.add(noemail)
        fine = Team.objects.create(name="Fine")
        fine.admins.add(User.objects.create_user("f@x.com", "f@x.com", "pw"))
        tasks = Task.objects.filter(type=Task.TaskType.SEND_EMAIL)
        said = self.run_action(self.event)
        self.assertEqual(["Emailed the admins of 1 team over the limit."], said)
        sent = list(tasks)
        self.assertEqual(2, len(sent))
        self.assertEqual({"admin@x.com", "two@x.com"}, {t.data["to"][0] for t in sent})
        t = sent[0].data
        self.assertEqual("Your roster for KA State Open is over the limit", t["subject"])
        self.assertIn("4 players", t["body"])
        self.assertIn(
            f"/tournament/{self.event.slug}/team/{self.team.slug}/registration", t["body"]
        )
        self.assertIn("/tickets/new?", t["body"])

    def test_a_team_with_no_admin_email_is_warned_about_not_counted(self) -> None:
        for i in range(4):
            self.rostered(f"{i}@x.com")
        silent = Team.objects.create(name="Silent")
        silent.admins.add(User.objects.create_user("s@x.com", "", "pw"))
        self.tournament.teams.add(silent)
        for i in range(3):
            p = self.player(f"s{i}@x.com", on_series=False, entry=False)
            Registration.objects.create(event=self.event, team=silent, player=p)
        said = self.run_action(self.event)
        self.assertIn("Emailed the admins of 1 team over the limit.", said)
        self.assertIn("No admin has an email for Silent, so it was not emailed.", said)

    def test_no_limit_warns(self) -> None:
        self.set_limit(None)
        said = self.run_action(self.event)
        self.assertEqual([f"{self.event.title} has no roster limit"], said)
        self.assertFalse(Task.objects.exists())

    def test_nobody_over(self) -> None:
        self.assertEqual(["No team is over the limit."], self.run_action(self.event))


M = Player.MatchupTypes.MALE


class TestMatchingCapWithoutSeries(LimitCase):
    def setUp(self) -> None:
        super().setUp()
        self.set_limit(None)
        self.set_matching(1, None)
        self.rostered("m@x.com", match_up=M)

    def test_a_male_cap_stops_the_next_male_matching_player(self) -> None:
        p = self.player("n@x.com", M, on_series=False)
        reason = self.reasons()[p.id]
        self.assertEqual(("limit.male", "Male-matching limit reached"), (reason.code, reason.text))

    def test_but_not_a_female_matching_one(self) -> None:
        p = self.player("f@x.com", on_series=False)
        self.assertEqual("ready", self.reasons()[p.id].code)

    def test_a_cap_of_zero_is_no_one(self) -> None:
        self.set_matching(1, 0)
        p = self.player("f@x.com", on_series=False)
        self.assertEqual("limit.female", self.reasons()[p.id].code)

    def test_the_meter_shows_the_matching_limits(self) -> None:
        self.set_matching(1, 6)
        ctx = build_context(self.event, self.team, self.admin)
        m = meter(ctx, entry_reasons(ctx))
        self.assertEqual((None, 1, 6), (m["max_total"], m["max_male"], m["max_female"]))

    def test_the_meter_tells_a_limit_of_zero_from_none(self) -> None:
        self.set_matching(None, 0)
        ctx = build_context(self.event, self.team, self.admin)
        m = meter(ctx, entry_reasons(ctx))
        self.assertEqual((None, 0), (m["max_male"], m["max_female"]))

    def test_can_register_refuses_past_the_male_cap(self) -> None:
        male = self.player("n@x.com", M, on_series=False, entry=False)
        ok, error = can_register_player_to_series_event(self.event, self.team, male)
        self.assertEqual(
            (False, "You can only roster 1 male players"), (ok, error and error["message"])
        )
        female = self.player("f@x.com", on_series=False, entry=False)
        self.assertEqual(
            (True, None), can_register_player_to_series_event(self.event, self.team, female)
        )

    def test_a_batch_counts_toward_the_male_cap(self) -> None:
        self.set_matching(2, None)
        male = self.player("n@x.com", M, on_series=False, entry=False)
        ok, _ = can_register_player_to_series_event(self.event, self.team, male, pending=[male])
        self.assertFalse(ok)


class TestStricterMatchingOnASeries(LimitCase):
    def test_the_event_male_cap_beats_a_looser_series_one(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(
            series=self.series, max_roster_players=None, max_roster_male=1
        )
        self.event.refresh_from_db()
        self.player("a@x.com", M)
        b = self.player("b@x.com", M)
        self.assertEqual("limit.male", self.reasons()[b.id].code)


class TestOverMatchingLimits(LimitCase):
    def test_a_team_over_the_female_limit_only_is_flagged(self) -> None:
        self.set_limit(None)
        self.set_matching(None, 2)
        for i in range(3):
            self.rostered(f"{i}@x.com")
        self.rostered("m@x.com", match_up=M)
        self.assertEqual([(self.team, [("F", 3, 2)])], teams_over_limit(self.event))
        c = self.roster_callout()
        self.assertEqual(
            "Registration not valid: 3 female-matching players, the limit is 2. Remove 1 "
            "female-matching player by raising a ticket that names them; each is refunded to whoever paid.",
            c["text"],
        )

    def test_every_limit_passed_is_named_and_counted_once(self) -> None:
        # 3 F and 2 M against 4 total, 2 F and 1 M: 1 F and 1 M must go
        self.set_limit(4)
        self.set_matching(1, 2)
        for i in range(3):
            self.rostered(f"f{i}@x.com")
        for i in range(2):
            self.rostered(f"m{i}@x.com", match_up=M)
        overs = [(None, 5, 4), ("M", 2, 1), ("F", 3, 2)]
        self.assertEqual([(self.team, overs)], teams_over_limit(self.event))
        self.assertEqual(
            "Registration not valid: 5 players, the limit is 4; 2 male-matching players, the "
            "limit is 1; 3 female-matching players, the limit is 2. Remove 1 male-matching player "
            "and 1 female-matching player by raising a ticket that names them; each is refunded "
            "to whoever paid.",
            self.roster_callout()["text"],
        )
        q = parse_qs(urlparse(removal_ticket_href(self.event, self.team, overs)).query)
        self.assertTrue(
            q["description"][0].endswith(
                "Please remove 1 male-matching player and 1 female-matching player and refund "
                "them:\n1. \n2. "
            )
        )

    def test_the_total_says_how_many_of_each_matching_at_least(self) -> None:
        # Beach Nationals: 12 M and 9 F against 15 total and 8 of each
        self.set_limit(15)
        self.set_matching(8, 8)
        for i in range(12):
            self.rostered(f"m{i}@x.com", match_up=M)
        for i in range(9):
            self.rostered(f"f{i}@x.com")
        self.assertIn(
            "Remove 6 players (at least 4 male-matching and 1 female-matching) by raising a ticket",
            self.roster_callout()["text"],
        )
        self.assertEqual(
            ["21 players · limit 15", "12 male-matching · limit 8", "9 female-matching · limit 8"],
            self.roster_callout()["lines"],
        )
        member = Player.objects.get(user__email="f0@x.com").user
        self.assertIn(
            "6 players (at least 4 male-matching and 1 female-matching) must be removed",
            self.roster_callout(member)["text"],
        )
        self.assertEqual(
            "6 players (at least 4 male-matching and 1 female-matching) must be removed and "
            "refunded to whoever paid. Your team's admins need to raise a ticket naming them.",
            self.roster_callout(member)["detail"],
        )

    def test_one_player_over_a_zero_limit_is_singular(self) -> None:
        self.set_limit(None)
        self.set_matching(None, 0)
        self.rostered("f@x.com")
        self.assertTrue(
            self.roster_callout()["text"].startswith(
                "Registration not valid: 1 female-matching player, the limit is 0."
            )
        )

    def test_the_admin_action_emails_a_team_over_a_matching_limit(self) -> None:
        self.set_limit(None)
        self.set_matching(None, 2)
        for i in range(3):
            self.rostered(f"{i}@x.com")
        said = self.run_action(self.event)
        self.assertEqual(["Emailed the admins of 1 team over the limit."], said)
        body = Task.objects.get(type=Task.TaskType.SEND_EMAIL).data["body"]
        self.assertIn("3 female-matching players, the limit is 2", body)
