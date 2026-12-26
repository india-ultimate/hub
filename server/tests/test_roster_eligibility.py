import datetime
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from server.accreditation.models import Accreditation
from server.core.models import CollegeId, Guardianship, Player, Team, User
from server.duplicates.teams.models import TeamSlugRedirect
from server.eligibility.check import check_event
from server.registration.models import RosterEntry
from server.season.models import Season
from server.series.models import Role, SeriesRegistration
from server.subscription.models import Subscription, SubscriptionPlan, SubscriptionType
from server.tests.test_eligibility import make_event, make_series
from server.tournament.models import Event, Registration, Tournament

START = datetime.date(2026, 12, 4)
END = datetime.date(2026, 12, 6)


def person(email: str, first: str = "Pat") -> Player:
    user = User.objects.create(username=email, email=email, first_name=first, last_name="Roe")
    return Player.objects.create(user=user, date_of_birth="2000-01-01", match_up="MXD")


def accredit(player: Player, expiry: datetime.date = END) -> None:
    Accreditation.objects.create(
        player=player,
        level="STD",
        date=datetime.date(2026, 1, 1),
        expiry_date=expiry,
        certificate="c.pdf",
    )


def subscribe(
    player: Player, tier: str = "regular", waiver: bool = True, coc: bool = True
) -> Subscription:
    season = Season.objects.get(name="Season 2026-2027")
    return Subscription.objects.create(
        player=player,
        season=season,
        plan=SubscriptionPlan.objects.get(
            season=season, type=SubscriptionType.objects.get(slug=tier)
        ),
        is_active=True,
        waiver_valid=waiver,
        coc_agreed=coc,
        start_date=season.start_date,
        end_date=season.end_date,
    )


def keys(player_check: object) -> dict[str, str]:
    return {i.key: i.state for i in player_check.missing}  # type: ignore[attr-defined]


class CheckEventTests(TestCase):
    def setUp(self) -> None:
        self.event = make_event(
            "Nationals", START.isoformat(), END.isoformat(), needs_subscription=True
        )
        self.tournament = Tournament.objects.create(event=self.event)
        self.team = Team.objects.create(name="Hawks")
        self.tournament.teams.add(self.team)

    def _paid(self, player: Player, team: Team | None = None, **fields: object) -> None:
        Registration.objects.create(
            event=self.event, team=team or self.team, player=player, **fields
        )

    def _only(self) -> object:
        (team,) = check_event(self.event).teams
        (player,) = team.players
        return player

    def test_ready_player_has_no_items(self) -> None:
        p = person("a@x.com")
        subscribe(p)
        accredit(p)
        self._paid(p)
        (team,) = check_event(self.event).teams
        self.assertEqual(team.players[0].missing, [])
        self.assertTrue(team.players[0].ready)
        self.assertEqual((team.ready, team.total), (1, 1))

    def test_accreditation_must_last_through_end_date(self) -> None:
        p = person("a@x.com")
        subscribe(p)
        accredit(p, expiry=START)
        self._paid(p)
        player = self._only()
        self.assertEqual([i.key for i in player.missing], ["accreditation"])  # type: ignore[attr-defined]
        self.assertEqual(
            player.missing[0].action,  # type: ignore[attr-defined]
            {"label": "Add accreditation", "href": f"/accreditation/{p.id}"},
        )

    def test_non_playing_needs_no_accreditation(self) -> None:
        p = person("coach@x.com")
        subscribe(p)
        self._paid(p, is_playing=False, role=Role.COACH)
        self.assertEqual(self._only().missing, [])  # type: ignore[attr-defined]

    def test_no_membership_marks_waiver_and_coc_as_needing_it(self) -> None:
        p = person("a@x.com")
        self._paid(p)
        self.assertEqual(
            keys(self._only()),
            {
                "membership": "missing",
                "waiver": "needs_membership",
                "coc": "needs_membership",
                "accreditation": "missing",
            },
        )

    def test_membership_not_covering_play(self) -> None:
        p = person("a@x.com")
        subscribe(p, tier="community")
        accredit(p)
        self._paid(p)
        (item,) = self._only().missing  # type: ignore[attr-defined]
        self.assertEqual(item.label, "Membership doesn't cover playing")
        self.assertEqual(
            item.action, {"label": "Upgrade membership", "href": f"/subscription/{p.id}"}
        )

    def test_waiver_and_coc_judged_on_their_own(self) -> None:
        p = person("a@x.com")
        subscribe(p, waiver=False, coc=False)
        accredit(p)
        self._paid(p)
        player = self._only()
        self.assertEqual(keys(player), {"waiver": "missing", "coc": "missing"})
        self.assertEqual(
            [i.action for i in player.missing],  # type: ignore[attr-defined]
            [
                {"label": "Sign waiver", "href": f"/waiver/{p.id}"},
                {"label": "Agree to code of conduct", "href": f"/code-of-conduct/{p.id}"},
            ],
        )

    def test_no_season(self) -> None:
        self.event.start_date = self.event.end_date = datetime.date(2001, 1, 1)
        self.event.save()
        p = person("a@x.com")
        accredit(p, expiry=datetime.date(2030, 1, 1))
        self._paid(p)
        (item,) = self._only().missing  # type: ignore[attr-defined]
        self.assertEqual(
            (item.key, item.label, item.action), ("membership", "No season for this event", None)
        )

    def test_event_without_subscription_skips_membership(self) -> None:
        self.event.is_subscription_needed = False
        self.event.save()
        coach, player = person("c@x.com"), person("p@x.com")
        self._paid(coach, is_playing=False, role=Role.COACH)
        self._paid(player)
        result = check_event(self.event)
        self.assertEqual(result.requirements, ["accreditation"])
        missing = {p.player_id: keys(p) for p in result.teams[0].players}
        self.assertEqual(missing, {coach.id: {}, player.id: {"accreditation": "missing"}})

    def test_college_event_needs_college_id(self) -> None:
        self.event.is_subscription_needed = False
        self.event.level = Event.Level.COLLEGE
        self.event.save()
        expired, removed, good = person("e@x.com"), person("r@x.com"), person("g@x.com")
        for p, expiry, removed_at in (
            (expired, START, None),
            (removed, END, datetime.date(2026, 11, 1)),
            (good, END, None),
        ):
            accredit(p)
            CollegeId.objects.create(
                player=p, expiry=expiry, card_front="f", card_back="b", images_removed_at=removed_at
            )
            self._paid(p)
        result = check_event(self.event)
        self.assertEqual(result.requirements, ["accreditation", "college_id"])
        missing = {p.player_id: keys(p) for p in result.teams[0].players}
        self.assertEqual(
            missing,
            {
                expired.id: {"college_id": "missing"},
                removed.id: {"college_id": "missing"},
                good.id: {},
            },
        )
        self.assertEqual(
            result.teams[0].players[0].missing[0].action["label"], "Add college ID"  # type: ignore[index]
        )

    def test_non_college_event_has_no_college_id(self) -> None:
        self.assertNotIn("college_id", check_event(self.event).requirements)

    def test_listed_unpaid_counted_separately(self) -> None:
        paid, listed = person("p@x.com"), person("l@x.com")
        self._paid(paid)
        RosterEntry.objects.create(event=self.event, team=self.team, player=listed)
        (team,) = check_event(self.event).teams
        self.assertEqual((team.total, team.unpaid), (1, 1))
        self.assertEqual(
            {p.player_id: p.paid for p in team.players}, {paid.id: True, listed.id: False}
        )
        self.assertIn("accreditation", keys(team.players[1]))

    def test_player_on_both_lists_once(self) -> None:
        p = person("p@x.com")
        self._paid(p)
        RosterEntry.objects.create(event=self.event, team=self.team, player=p)
        (team,) = check_event(self.event).teams
        self.assertEqual([(x.player_id, x.paid) for x in team.players], [(p.id, True)])
        self.assertEqual((team.total, team.unpaid), (1, 0))

    def test_series_role_decides_playing_for_unpaid(self) -> None:
        series = make_series(Season.objects.get(name="Season 2026-2027"))
        self.event.series = series
        self.event.save()
        p = person("p@x.com")
        RosterEntry.objects.create(event=self.event, team=self.team, player=p, role=Role.DEFAULT)
        SeriesRegistration.objects.create(series=series, team=self.team, player=p, role=Role.COACH)
        self.assertFalse(self._only().playing)  # type: ignore[attr-defined]

    def test_missing_counts_cover_paid_people(self) -> None:
        a, b, listed = person("a@x.com"), person("b@x.com"), person("l@x.com")
        for p in (a, b):
            subscribe(p)
            self._paid(p)
        accredit(b)
        RosterEntry.objects.create(event=self.event, team=self.team, player=listed)
        (team,) = check_event(self.event).teams
        self.assertEqual(team.missing_counts, {"accreditation": 1})
        self.assertEqual(team.ready, 1)

    def _teams(self, n: int) -> None:
        for t in range(n):
            team = Team.objects.create(name=f"T{t}-{Team.objects.count()}")
            self.tournament.teams.add(team)
            for i in range(3):
                p = person(f"{team.name}-{i}@x.com")
                subscribe(p)
                accredit(p)
                self._paid(p, team=team)
            RosterEntry.objects.create(
                event=self.event, team=team, player=person(f"{team.name}-l@x.com")
            )

    def test_query_count_is_flat(self) -> None:
        self._teams(2)
        with CaptureQueriesContext(connection) as small:
            check_event(Event.objects.get(pk=self.event.pk))
        self._teams(4)
        with CaptureQueriesContext(connection) as big:
            result = check_event(Event.objects.get(pk=self.event.pk))
        self.assertEqual(len(result.teams), 7)
        self.assertEqual(len(small), len(big))
        self.assertLessEqual(len(big), 14)


class EligibilityApiTests(TestCase):
    def setUp(self) -> None:
        self.event = make_event(
            "Nationals", START.isoformat(), END.isoformat(), needs_subscription=False
        )
        self.event.slug = "nationals"
        self.event.save()
        self.tournament = Tournament.objects.create(event=self.event)
        self.team = Team.objects.create(name="Hawks", slug="hawks")
        self.tournament.teams.add(self.team)
        self.admin = User.objects.create(username="admin@x.com", email="admin@x.com")
        self.team.admins.add(self.admin)
        self.director = User.objects.create(username="dir@x.com", email="dir@x.com")
        self.tournament.directors.add(self.director)
        self.staff = User.objects.create(username="staff@x.com", email="staff@x.com", is_staff=True)
        self.a, self.b = person("a@x.com", "Asha"), person("b@x.com", "Ravi")
        for p in (self.a, self.b):
            Registration.objects.create(event=self.event, team=self.team, player=p)
        self.all_url = "/api/eligibility/nationals"
        self.team_url = "/api/eligibility/nationals/team/hawks"

    def _get(self, user: User | None, url: str) -> object:
        if user is not None:
            self.client.force_login(user)
        return self.client.get(url)

    def test_all_teams_is_for_directors_and_staff(self) -> None:
        other_director = User.objects.create(username="o@x.com", email="o@x.com")
        Tournament.objects.create(
            event=make_event("Other", "2026-12-10", "2026-12-11")
        ).directors.add(other_director)
        self.assertEqual(self._get(None, self.all_url).status_code, 401)  # type: ignore[attr-defined]
        for user in (self.admin, self.a.user, other_director):
            self.client.logout()
            self.assertEqual(self._get(user, self.all_url).status_code, 403, user)  # type: ignore[attr-defined]
        for user in (self.director, self.staff):
            response = self._get(user, self.all_url)
            self.assertEqual(response.status_code, 200)  # type: ignore[attr-defined]
            body = response.json()  # type: ignore[attr-defined]
            self.assertEqual(body["requirements"], ["accreditation"])
            (team,) = body["teams"]
            self.assertEqual((team["slug"], team["ready"], team["total"]), ("hawks", 0, 2))
            self.assertEqual(team["missing_counts"], {"accreditation": 2})
            self.assertEqual(
                team["players"][0]["missing"][0],
                {
                    "key": "accreditation",
                    "label": "Accreditation",
                    "state": "missing",
                    "action": None,
                },
            )

    def test_team_admin_sees_everyone(self) -> None:
        for user in (self.admin, self.director, self.staff):
            body = self._get(user, self.team_url).json()  # type: ignore[attr-defined]
            self.assertEqual(body["scope"], "team")
            self.assertEqual(len(body["team"]["players"]), 2)

    def test_player_sees_only_themselves(self) -> None:
        body = self._get(self.a.user, self.team_url).json()  # type: ignore[attr-defined]
        self.assertEqual(body["scope"], "self")
        self.assertEqual([p["player_id"] for p in body["team"]["players"]], [self.a.id])

    def test_guardian_sees_all_wards(self) -> None:
        parent = User.objects.create(username="parent@x.com", email="parent@x.com")
        for p in (self.a, self.b):
            Guardianship.objects.create(user=parent, player=p)
        body = self._get(parent, self.team_url).json()  # type: ignore[attr-defined]
        self.assertEqual(body["scope"], "self")
        self.assertEqual({p["player_id"] for p in body["team"]["players"]}, {self.a.id, self.b.id})

    def test_stranger_gets_403_on_team(self) -> None:
        stranger = User.objects.create(username="s@x.com", email="s@x.com")
        self.assertEqual(self._get(stranger, self.team_url).status_code, 403)  # type: ignore[attr-defined]

    def test_uc_tournament_is_404(self) -> None:
        self.tournament.use_uc_registrations = True
        self.tournament.save()
        self.assertEqual(self._get(self.staff, self.all_url).status_code, 404)  # type: ignore[attr-defined]
        self.assertEqual(self._get(self.staff, self.team_url).status_code, 404)  # type: ignore[attr-defined]

    def test_unknown_event_or_team_is_404(self) -> None:
        self.assertEqual(self._get(self.staff, "/api/eligibility/nope").status_code, 404)  # type: ignore[attr-defined]
        self.assertEqual(
            self._get(self.staff, "/api/eligibility/nationals/team/nope").status_code, 404  # type: ignore[attr-defined]
        )

    def test_a_merged_teams_old_slug_opens_the_kept_team(self) -> None:
        TeamSlugRedirect.objects.create(slug="old-hawks", team=self.team)
        response = self._get(self.admin, "/api/eligibility/nationals/team/old-hawks")
        self.assertEqual(response.status_code, 200)  # type: ignore[attr-defined]
        body = response.json()  # type: ignore[attr-defined]
        self.assertEqual(body["scope"], "team")
        self.assertEqual(body["team"]["id"], self.team.id)

    def test_no_private_fields(self) -> None:
        for url in (self.all_url, self.team_url):
            text = self._get(self.staff, url).content.decode()  # type: ignore[attr-defined]
            self.assertNotIn("a@x.com", text)
            self.assertNotIn("date_of_birth", text)
            self.assertNotIn("2000-01-01", text)
            self.assertNotIn("phone", text)

    def test_actions_only_for_what_the_viewer_can_do(self) -> None:
        self.event.is_subscription_needed = True
        self.event.save()
        admin_view = self._get(self.admin, self.team_url).json()  # type: ignore[attr-defined]
        asha = next(p for p in admin_view["team"]["players"] if p["player_id"] == self.a.id)
        actions = {i["key"]: i["action"] for i in asha["missing"]}
        self.assertEqual(
            actions["membership"], {"label": "Get membership", "href": f"/subscription/{self.a.id}"}
        )
        self.assertIsNone(actions["accreditation"])
        own = self._get(self.a.user, self.team_url).json()  # type: ignore[attr-defined]
        (me,) = own["team"]["players"]
        self.assertEqual(
            {i["key"]: i["action"] for i in me["missing"]}["accreditation"],
            {"label": "Add accreditation", "href": f"/accreditation/{self.a.id}"},
        )

    def test_team_not_at_the_tournament_is_404(self) -> None:
        elsewhere = Team.objects.create(name="Elsewhere", slug="elsewhere")
        elsewhere.admins.add(self.admin)
        url = "/api/eligibility/nationals/team/elsewhere"
        self.assertEqual(self._get(self.admin, url).status_code, 404)  # type: ignore[attr-defined]

    def test_outsiders_are_turned_away_before_the_check_runs(self) -> None:
        stranger = User.objects.create(username="s2@x.com", email="s2@x.com")
        with patch("server.eligibility.api.check_event") as check:
            self.assertEqual(self._get(stranger, self.team_url).status_code, 403)  # type: ignore[attr-defined]
        check.assert_not_called()
