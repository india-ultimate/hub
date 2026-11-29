import datetime
import json
import re
from importlib import import_module
from pathlib import Path
from typing import Any, cast
from unittest.mock import MagicMock, patch

from django.apps import apps
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext

from server.committee.models import Committee, Role
from server.core.models import Player, Team, User
from server.national_teams.access import can_manage_national_teams
from server.national_teams.matching import apply_match, match_name
from server.national_teams.models import NEEDS_WORK, InternationalEvent, Squad, SquadMember
from server.national_teams.wfdf import ImportReport
from server.utils import today

TEST_PASSWORD = "test_password_123"  # nosec B105


def make_user(username: str, **extra: object) -> User:
    return User.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password=TEST_PASSWORD,
        phone="9999999999",
        first_name=username,
        last_name="User",
        **extra,
    )


def make_event(name: str, slug: str) -> InternationalEvent:
    return InternationalEvent.objects.create(
        name=name, slug=slug, start_date=datetime.date(2025, 8, 1), surface="Grass"
    )


class TestSquad(TestCase):
    def test_squad_name_and_slug(self) -> None:
        first = Squad.objects.create(
            event=make_event("WBUC 2025", "wbuc-2025"),
            division=Squad.Division.OPEN,
            age=Squad.Age.MASTERS,
        )
        second = Squad.objects.create(
            event=make_event("WBUC 2025", "wbuc-2025-b"),
            division=Squad.Division.OPEN,
            age=Squad.Age.MASTERS,
        )
        mixed = Squad(division=Squad.Division.MIXED, age=Squad.Age.OPEN)
        u24 = Squad(division=Squad.Division.WOMENS, age=Squad.Age.U24)

        self.assertEqual("India Masters Open", first.name)
        self.assertEqual("india-masters-open-wbuc-2025", first.slug)
        self.assertEqual("india-masters-open-wbuc-2025-1", second.slug)
        self.assertEqual("India Mixed", mixed.name)
        self.assertEqual("India U24 Women's", u24.name)

    def test_slugs_fit_their_fields_for_the_longest_names(self) -> None:
        event = make_event("W" * 100, "w" * 100)
        squad = Squad.objects.create(
            event=event, division=Squad.Division.WOMENS, age=Squad.Age.GREAT_GRAND_MASTERS
        )

        for obj in (event, squad):
            max_length = cast(int, obj._meta.get_field("slug").max_length)
            self.assertLessEqual(len(obj.slug), max_length)


class TestAccess(TestCase):
    def test_ntc_switch_grants_management(self) -> None:
        member = make_user("member")
        ntc = Committee.objects.get(slug="ntc")
        role = Role.objects.create(committee=ntc, user=member, title="Selector", start_date=today())
        self.assertFalse(can_manage_national_teams(member))

        ntc.can_manage_national_teams = True
        ntc.save()
        self.assertTrue(can_manage_national_teams(member))

        role.end_date = today()
        role.save()
        self.assertFalse(can_manage_national_teams(member))
        self.assertTrue(can_manage_national_teams(make_user("boss", is_staff=True)))

    def test_me_reports_national_teams_permission(self) -> None:
        client = Client()
        client.force_login(make_user("someone"))

        self.assertIs(False, client.get("/api/me").json()["can_manage_national_teams"])


class TestSquadMember(TestCase):
    def test_deleting_a_linked_player_keeps_the_member_name(self) -> None:
        squad = Squad.objects.create(
            event=make_event("WUCC 2026", "wucc-2026"),
            division=Squad.Division.MIXED,
            age=Squad.Age.OPEN,
        )
        player = Player.objects.create(
            user=make_user("asha"), date_of_birth=datetime.date(2000, 1, 1)
        )
        member = SquadMember.objects.create(
            squad=squad, name="Asha K", player=player, status=SquadMember.Status.LINKED
        )
        self.assertTrue(member.is_linked)
        self.assertFalse(SquadMember.objects.filter(NEEDS_WORK).exists())

        player.delete()

        member.refresh_from_db()
        self.assertEqual("Asha K", member.name)
        self.assertFalse(member.is_linked)
        self.assertEqual([member], list(SquadMember.objects.filter(NEEDS_WORK)))


class NationalCategoryRetiredTests(TestCase):
    def test_national_is_not_a_team_category(self) -> None:
        self.assertNotIn("National", Team.CategoryTypes.values)

    def test_national_teams_become_clubs(self) -> None:
        migration = import_module("server.migrations.0197_team_national_to_club")
        team = Team.objects.create(name="Thira", category="National")

        migration.national_to_club(apps, None)

        team.refresh_from_db()
        self.assertEqual(team.category, "Club")


class FrontendChoicesTests(TestCase):
    def test_frontend_option_lists_match_the_models(self) -> None:
        js = (Path(__file__).resolve().parents[2] / "frontend/src/nationalTeams.js").read_text()

        def options(name: str) -> list[str]:
            found = re.search(rf"export const {name} = \[(.*?)\];", js, re.S)
            self.assertIsNotNone(found, name)
            return re.findall(r'"([^"]*)"', cast(re.Match[str], found).group(1))

        self.assertEqual(Squad.Division.values, options("DIVISIONS"))
        self.assertEqual(Squad.Age.values, options("AGES"))
        self.assertEqual(InternationalEvent.Surface.values, options("SURFACES"))


def make_hub_player(first: str, last: str, username: str) -> Player:
    user = User.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password=TEST_PASSWORD,
        phone="9999999999",
    )
    User.objects.filter(pk=user.pk).update(first_name=first, last_name=last)
    return Player.objects.create(user=user, date_of_birth=datetime.date(2000, 1, 1))


class TestMatching(TestCase):
    def test_exact_full_name_links(self) -> None:
        asha = make_hub_player("Asha", "Rao", "asha")
        match = match_name("asha RAO")
        self.assertEqual(SquadMember.Status.LINKED, match.status)
        self.assertEqual(asha, match.player)

    def test_middle_name_needs_confirming(self) -> None:
        harsh = make_hub_player("Harsh", "Nisar", "harsh")
        match = match_name("Harsh Nilesh Nisar")
        self.assertEqual(SquadMember.Status.CONFIRM, match.status)
        self.assertIsNone(match.player)
        self.assertEqual([harsh], match.candidates)

    def test_two_namesakes_must_be_picked(self) -> None:
        a = make_hub_player("Ravi", "Shah", "ravi1")
        b = make_hub_player("Ravi", "Shah", "ravi2")
        match = match_name("Ravi Shah")
        self.assertEqual(SquadMember.Status.PICK, match.status)
        self.assertIsNone(match.player)
        self.assertCountEqual([a, b], match.candidates)

    def test_no_match(self) -> None:
        make_hub_player("Asha", "Rao", "asha")
        match = match_name("Zoya Khan")
        self.assertEqual(SquadMember.Status.NONE, match.status)
        self.assertEqual([], match.candidates)

    def test_messy_names_still_match(self) -> None:
        tarini = make_hub_player("Tarini Koka ", " Siddhartha ", "tarini")
        asha = make_hub_player("Asha Singh", "", "asha")
        self.assertEqual(tarini, match_name("TARINI  KOKA SIDDHARTHA ").player)
        self.assertEqual(asha, match_name("Asha Singh").player)

    def test_decomposed_names_match_composed_ones(self) -> None:
        zoe = make_hub_player("Zoé", "Bhat", "zoe")
        self.assertEqual(zoe, match_name("Zoe\u0301 Bhat").player)

    def test_the_same_player_is_not_auto_linked_twice_in_a_squad(self) -> None:
        asha = make_hub_player("Asha", "Rao", "asha")
        squad = Squad.objects.create(
            event=make_event("WBUC 2025", "wbuc-2025"),
            division=Squad.Division.MIXED,
            age=Squad.Age.OPEN,
        )
        first = SquadMember.objects.create(squad=squad, name="Asha Rao")
        second = SquadMember.objects.create(squad=squad, name="ASHA  rao")
        apply_match(first)
        apply_match(second)
        self.assertEqual((SquadMember.Status.LINKED, asha), (first.status, first.player))
        self.assertEqual(SquadMember.Status.CONFIRM, second.status)
        self.assertEqual([asha], list(second.candidates.all()))

    def test_editor_choice_is_never_rematched(self) -> None:
        make_hub_player("Asha", "Rao", "asha")
        squad = Squad.objects.create(
            event=make_event("WBUC 2025", "wbuc-2025"),
            division=Squad.Division.MIXED,
            age=Squad.Age.OPEN,
        )
        member = SquadMember.objects.create(
            squad=squad,
            name="Asha Rao",
            status=SquadMember.Status.NAME_ONLY,
            set_by_editor=True,
        )
        apply_match(member)
        member.refresh_from_db()
        self.assertEqual(SquadMember.Status.NAME_ONLY, member.status)
        self.assertIsNone(member.player)

    def test_apply_match_clears_stale_candidates(self) -> None:
        harsh = make_hub_player("Harsh", "Nisar", "harsh")
        squad = Squad.objects.create(
            event=make_event("WBUC 2025", "wbuc-2025"),
            division=Squad.Division.MIXED,
            age=Squad.Age.OPEN,
        )
        member = SquadMember.objects.create(squad=squad, name="Harsh Nilesh Nisar")
        apply_match(member)
        self.assertEqual([harsh], list(member.candidates.all()))
        self.assertIsNone(member.player)
        member.name = "Zoya Khan"
        apply_match(member)
        member.refresh_from_db()
        self.assertEqual(SquadMember.Status.NONE, member.status)
        self.assertEqual([], list(member.candidates.all()))


def make_squad(
    event: InternationalEvent,
    division: str = Squad.Division.MIXED,
    age: str = Squad.Age.OPEN,
) -> Squad:
    return Squad.objects.create(event=event, division=division, age=age)


def make_dated_event(slug: str, year: int, surface: str = "Grass") -> InternationalEvent:
    return InternationalEvent.objects.create(
        name=slug.upper(),
        slug=slug,
        start_date=datetime.date(year, 7, 1),
        surface=surface,
        wfdf_url=f"https://results.wfdf.sport/{slug}",
    )


class TestPublicApi(TestCase):
    def test_list_is_newest_first_in_division_order(self) -> None:
        old = make_dated_event("old", 2023)
        new = make_dated_event("new", 2025)
        make_squad(old, Squad.Division.MIXED)
        make_squad(new, Squad.Division.WOMENS)
        make_squad(new, Squad.Division.OPEN, Squad.Age.U20)
        make_squad(new, Squad.Division.OPEN)
        make_squad(new, Squad.Division.MIXED)

        data = Client().get("/api/national-teams").json()

        self.assertEqual(
            ["India Mixed", "India Open", "India U20 Open", "India Women's", "India Mixed"],
            [s["name"] for s in data],
        )
        self.assertEqual(["new"] * 4 + ["old"], [s["event"]["slug"] for s in data])
        self.assertEqual("Grass", data[0]["surface"])

    def test_filters(self) -> None:
        a = make_dated_event("a", 2023, "Beach")
        b = make_dated_event("b", 2025, "Grass")
        make_squad(a, Squad.Division.MIXED, Squad.Age.OPEN)
        make_squad(b, Squad.Division.OPEN, Squad.Age.U20)
        client = Client()

        def count(query: str) -> int:
            return len(client.get(f"/api/national-teams?{query}").json())

        self.assertEqual(1, count("division=Mixed"))
        self.assertEqual(1, count("age=U20"))
        self.assertEqual(1, count("surface=Beach"))
        self.assertEqual(1, count("year=2025"))
        self.assertEqual(0, count("year=2024"))
        self.assertEqual(422, client.get("/api/national-teams?division=Bogus").status_code)

    def test_latest_keeps_one_per_kind(self) -> None:
        make_squad(make_dated_event("b23", 2023, "Beach"))
        make_squad(make_dated_event("b25", 2025, "Beach"))
        make_squad(make_dated_event("g24", 2024, "Grass"), Squad.Division.OPEN)

        data = Client().get("/api/national-teams?latest=1").json()

        self.assertEqual(["b25", "g24"], [s["event"]["slug"] for s in data])

    def test_detail_hides_private_fields(self) -> None:
        squad = make_squad(make_dated_event("e", 2025))
        player = make_hub_player("Asha", "Rao", "asha")
        SquadMember.objects.create(
            squad=squad,
            name="Asha Rao",
            player=player,
            status=SquadMember.Status.LINKED,
            jersey=9,
            goals=3,
        )
        SquadMember.objects.create(
            squad=squad, name="Coach Z", role=SquadMember.Role.COACH, jersey=1
        )
        SquadMember.objects.create(
            squad=squad,
            name="Bo Lee",
            player=player,
            status=SquadMember.Status.CONFIRM,
            jersey=20,
        )
        SquadMember.objects.create(squad=squad, name="No Number")

        response = Client().get(f"/api/national-teams/{squad.slug}")
        body = response.json()

        self.assertEqual(200, response.status_code)
        for key in ("status", "candidates", "profile_pic_url", "date_of_birth"):
            self.assertNotIn(key, response.content.decode())
        self.assertEqual(
            ["Asha Rao", "Bo Lee", "No Number", "Coach Z"], [m["name"] for m in body["members"]]
        )
        self.assertEqual(
            {"slug": player.slug, "full_name": "Asha Rao"}, body["members"][0]["player"]
        )
        self.assertIsNone(body["members"][1]["player"])
        self.assertEqual(4, body["member_count"])

    def test_anyone_can_read(self) -> None:
        squad = make_squad(make_dated_event("e", 2025))

        self.assertEqual(200, Client().get("/api/national-teams").status_code)
        self.assertEqual(200, Client().get(f"/api/national-teams/{squad.slug}").status_code)

    def test_year_outside_the_calendar_is_422(self) -> None:
        for year in (0, 99999):
            self.assertEqual(422, Client().get(f"/api/national-teams?year={year}").status_code)

    def test_detail_queries_do_not_grow_with_the_squad(self) -> None:
        squad = make_squad(make_dated_event("e", 2025))
        SquadMember.objects.create(squad=squad, name="One")
        client = Client()
        with CaptureQueriesContext(connection) as small:
            client.get(f"/api/national-teams/{squad.slug}")
        for number in range(8):
            player = make_hub_player("P", f"Q{number}", f"p{number}")
            SquadMember.objects.create(
                squad=squad, name=f"P Q{number}", player=player, status="linked"
            )
        with CaptureQueriesContext(connection) as large:
            client.get(f"/api/national-teams/{squad.slug}")
        self.assertEqual(len(small), len(large))

    def test_every_staff_role_sorts_after_the_players(self) -> None:
        squad = make_squad(make_dated_event("e", 2025))
        for role in SquadMember.Role:
            SquadMember.objects.create(squad=squad, name=f"A {role.value}", role=role, jersey=3)
        names = [
            m["name"] for m in Client().get(f"/api/national-teams/{squad.slug}").json()["members"]
        ]
        self.assertEqual(
            ["A Captain", "A Player", "A Spirit Captain"],
            sorted(names[:3]),
        )

    def test_unknown_slug_404(self) -> None:
        response = Client().get("/api/national-teams/nope")

        self.assertEqual(404, response.status_code)
        self.assertEqual("Squad not found", response.json()["message"])


def editor_client() -> Client:
    client = Client()
    client.force_login(make_user("editor", is_staff=True))
    return client


def post_json(client: Client, path: str, body: object, method: str = "post") -> Any:
    return getattr(client, method)(path, json.dumps(body), content_type="application/json")


class TestEditorApi(TestCase):
    def setUp(self) -> None:
        self.squad = make_squad(make_dated_event("wbuc", 2025))
        self.player = make_hub_player("Asha", "Rao", "asha")

    def member(self, name: str = "Asha Rao", **extra: object) -> SquadMember:
        return SquadMember.objects.create(squad=self.squad, name=name, **extra)

    def test_outsiders_get_403(self) -> None:
        member = self.member()
        client = Client()
        client.force_login(make_user("plain"))
        slug = self.squad.slug
        event = self.squad.event.slug
        event_body = {"name": "X", "start_date": "2026-01-01", "surface": "Grass"}
        squad_body = {"division": "Open", "age": "Open"}
        calls = [
            ("get", "/api/national-teams/manage/events", None),
            ("post", "/api/national-teams/manage/events", event_body),
            ("put", f"/api/national-teams/manage/events/{event}", event_body),
            ("delete", f"/api/national-teams/manage/events/{event}", None),
            ("post", f"/api/national-teams/manage/events/{event}/squads", squad_body),
            ("put", f"/api/national-teams/manage/squads/{slug}", squad_body),
            ("delete", f"/api/national-teams/manage/squads/{slug}", None),
            ("get", f"/api/national-teams/manage/squads/{slug}", None),
            ("put", f"/api/national-teams/manage/members/{member.pk}", {"role": "Coach"}),
            ("delete", f"/api/national-teams/manage/members/{member.pk}", None),
            ("post", f"/api/national-teams/manage/squads/{slug}/members", {"name": "Z"}),
            ("post", f"/api/national-teams/manage/squads/{slug}/paste", {"text": "Z"}),
            ("post", "/api/national-teams/manage/import", {"url": "https://x"}),
            ("get", "/api/national-teams/manage/players?text=abc", None),
        ]
        for method, path, body in calls:
            anonymous = Client()
            for who, expected in ((anonymous, 401), (client, 403)):
                if body is None:
                    response = getattr(who, method)(path)
                else:
                    response = post_json(who, path, body, method)
                self.assertEqual(expected, response.status_code, f"{method} {path}")
        self.assertEqual(1, SquadMember.objects.count())

    def test_ntc_member_can_edit(self) -> None:
        user = make_user("selector")
        ntc = Committee.objects.get(slug="ntc")
        Role.objects.create(committee=ntc, user=user, title="Selector", start_date=today())
        ntc.can_manage_national_teams = True
        ntc.save()
        client = Client()
        client.force_login(user)

        response = client.get("/api/national-teams/manage/events")

        self.assertEqual(200, response.status_code)
        self.assertEqual("wbuc", response.json()[0]["slug"])
        self.assertEqual(
            {
                "slug": self.squad.slug,
                "name": "India Mixed",
                "placing": None,
                "member_count": 0,
                "needs_work": 0,
            },
            response.json()[0]["squads"][0],
        )

    def test_events_and_squads_crud(self) -> None:
        client = editor_client()
        created = post_json(
            client,
            "/api/national-teams/manage/events",
            {"name": "WUC 2026", "start_date": "2026-07-01", "surface": "Grass"},
        )
        self.assertEqual(201, created.status_code)
        slug = created.json()["slug"]
        self.assertEqual("wuc-2026", slug)

        body = {"division": "Open", "age": "U24"}
        squad = post_json(client, f"/api/national-teams/manage/events/{slug}/squads", body)
        self.assertEqual(201, squad.status_code)
        again = post_json(client, f"/api/national-teams/manage/events/{slug}/squads", body)
        self.assertEqual(400, again.status_code)
        self.assertEqual("This event already has that squad", again.json()["message"])

        renamed = post_json(
            client,
            f"/api/national-teams/manage/events/{slug}",
            {"name": "WUC 2026!", "start_date": "2026-07-02", "surface": "Grass"},
            "put",
        )
        self.assertEqual("WUC 2026!", renamed.json()["name"])
        placed = post_json(
            client,
            f"/api/national-teams/manage/squads/{squad.json()['slug']}",
            {**body, "placing": 4},
            "put",
        )
        self.assertEqual(4, placed.json()["placing"])

        self.assertEqual(
            204, client.delete(f"/api/national-teams/manage/events/{slug}").status_code
        )
        self.assertFalse(Squad.objects.filter(event__slug=slug).exists())

    def test_linking_sets_editor_flag(self) -> None:
        member = self.member(status=SquadMember.Status.PICK)
        member.candidates.set([self.player])

        response = post_json(
            editor_client(),
            f"/api/national-teams/manage/members/{member.pk}",
            {"player_id": self.player.pk},
            "put",
        )

        member.refresh_from_db()
        self.assertEqual(200, response.status_code)
        self.assertEqual(self.player, member.player)
        self.assertEqual(SquadMember.Status.LINKED, member.status)
        self.assertTrue(member.set_by_editor)
        self.assertEqual([], list(member.candidates.all()))
        self.assertEqual(2000, response.json()["player"]["birth_year"])

    def test_role_change_does_not(self) -> None:
        member = self.member()

        post_json(
            editor_client(),
            f"/api/national-teams/manage/members/{member.pk}",
            {"role": "Captain", "jersey": 7},
            "put",
        )

        member.refresh_from_db()
        self.assertEqual(("Captain", 7, False), (member.role, member.jersey, member.set_by_editor))

    def test_someone_else_clears_suggestion(self) -> None:
        member = self.member(status=SquadMember.Status.CONFIRM)
        member.candidates.set([self.player])

        post_json(
            editor_client(),
            f"/api/national-teams/manage/members/{member.pk}",
            {"status": "none"},
            "put",
        )

        member.refresh_from_db()
        self.assertEqual(SquadMember.Status.NONE, member.status)
        self.assertIsNone(member.player)
        self.assertEqual([], list(member.candidates.all()))
        self.assertTrue(member.set_by_editor)

    def test_auto_status_undoes_an_editor_choice_back_to_the_suggestion(self) -> None:
        member = self.member(name="Asha Rao")
        client = editor_client()
        path = f"/api/national-teams/manage/members/{member.pk}"
        post_json(client, path, {"status": "name_only"}, "put")

        response = post_json(client, path, {"status": "auto"}, "put")

        member.refresh_from_db()
        self.assertEqual("linked", response.json()["status"])
        self.assertEqual((self.player, False), (member.player, member.set_by_editor))

    def test_add_member_and_delete(self) -> None:
        client = editor_client()
        path = f"/api/national-teams/manage/squads/{self.squad.slug}/members"

        auto = post_json(client, path, {"name": "Asha  RAO"})
        grace = make_hub_player("Grace", "Hall", "grace")
        picked = post_json(client, path, {"name": "Someone", "player_id": grace.pk})

        self.assertEqual(201, auto.status_code)
        self.assertEqual("linked", auto.json()["status"])
        self.assertFalse(auto.json()["set_by_editor"])
        self.assertTrue(picked.json()["set_by_editor"])
        deleted = client.delete(f"/api/national-teams/manage/members/{auto.json()['id']}")
        self.assertEqual(204, deleted.status_code)

    def test_paste_reports_bad_lines(self) -> None:
        text = (
            "Rohan Kumar, 12, Captain\n\nIshita Rao, 12a\nCoach: Meera Nair\n"
            "Kabir Shah, 4, Goalie\nRohan  kumar\nX, ²"
        )

        response = post_json(
            editor_client(),
            f"/api/national-teams/manage/squads/{self.squad.slug}/paste",
            {"text": text},
        )

        data = response.json()
        self.assertEqual(
            [("Rohan Kumar", 12, "Captain"), ("Meera Nair", None, "Coach")],
            [(m["name"], m["jersey"], m["role"]) for m in data["added"]],
        )
        self.assertEqual(
            [
                {"line": "Ishita Rao, 12a", "reason": "Jersey must be a number"},
                {"line": "Kabir Shah, 4, Goalie", "reason": "Unknown role: Goalie"},
                {"line": "X, ²", "reason": "Jersey must be a number"},
            ],
            data["invalid"],
        )
        self.assertEqual(["Rohan  kumar"], data["already_in_squad"])
        self.assertEqual(2, self.squad.members.count())

    def test_paste_long_name_is_invalid_not_fatal(self) -> None:
        response = post_json(
            editor_client(),
            f"/api/national-teams/manage/squads/{self.squad.slug}/paste",
            {"text": f"{'A' * 151}, 4\nRohan Kumar"},
        )

        data = response.json()
        self.assertEqual(200, response.status_code)
        self.assertEqual(["Name is too long"], [i["reason"] for i in data["invalid"]])
        self.assertEqual(["Rohan Kumar"], [m["name"] for m in data["added"]])

    def test_overlong_values_are_422(self) -> None:
        client = editor_client()
        event = {"name": "W" * 101, "start_date": "2026-07-01", "surface": "Grass"}
        self.assertEqual(
            422, post_json(client, "/api/national-teams/manage/events", event).status_code
        )
        member = f"/api/national-teams/manage/squads/{self.squad.slug}/members"
        self.assertEqual(422, post_json(client, member, {"name": "A" * 151}).status_code)
        put = post_json(
            client,
            f"/api/national-teams/manage/members/{self.member().pk}",
            {"name": "A" * 151},
            "put",
        )
        self.assertEqual(422, put.status_code)

    def test_rename_member_is_trimmed_and_never_blank(self) -> None:
        client = editor_client()
        path = f"/api/national-teams/manage/members/{self.member().pk}"

        ok = post_json(client, path, {"name": "  Asha   Rao  "}, "put")
        blank = post_json(client, path, {"name": "   "}, "put")

        self.assertEqual("Asha Rao", ok.json()["name"])
        self.assertEqual(400, blank.status_code)
        self.assertEqual("Name can't be blank", blank.json()["message"])

    def test_add_member_rejects_blank_name(self) -> None:
        response = post_json(
            editor_client(),
            f"/api/national-teams/manage/squads/{self.squad.slug}/members",
            {"name": "   "},
        )

        self.assertEqual(400, response.status_code)
        self.assertEqual(0, self.squad.members.count())

    def test_renaming_an_auto_member_matches_the_new_name(self) -> None:
        member = self.member(name="Zed Zed")
        other = make_hub_player("Rahul", "Sharma", "rahul")
        client = editor_client()

        post_json(
            client,
            f"/api/national-teams/manage/members/{member.pk}",
            {"name": "Rahul Sharma"},
            "put",
        )

        member.refresh_from_db()
        self.assertEqual((SquadMember.Status.LINKED, other), (member.status, member.player))

    def test_renaming_an_editor_member_keeps_the_editor_choice(self) -> None:
        member = self.member(
            name="Asha Rao",
            player=self.player,
            status=SquadMember.Status.LINKED,
            set_by_editor=True,
        )

        post_json(
            editor_client(),
            f"/api/national-teams/manage/members/{member.pk}",
            {"name": "Someone Else"},
            "put",
        )

        member.refresh_from_db()
        self.assertEqual(self.player, member.player)

    def test_a_player_can_be_in_a_squad_once(self) -> None:
        client = editor_client()
        path = f"/api/national-teams/manage/squads/{self.squad.slug}/members"
        first = post_json(client, path, {"name": "Asha", "player_id": self.player.pk})
        again = post_json(client, path, {"name": "Asha R", "player_id": self.player.pk})
        other = self.member(name="Other")
        linked = post_json(
            client,
            f"/api/national-teams/manage/members/{other.pk}",
            {"player_id": self.player.pk},
            "put",
        )

        self.assertEqual(201, first.status_code)
        self.assertEqual(400, again.status_code)
        self.assertEqual(400, linked.status_code)
        self.assertEqual(1, self.squad.members.filter(player=self.player).count())

    def test_placing_out_of_range_and_blank_event_name(self) -> None:
        client = editor_client()
        path = f"/api/national-teams/manage/events/{self.squad.event.slug}/squads"
        for placing in (0, -1, 40000):
            body = {"division": "Open", "age": "U20", "placing": placing}
            self.assertEqual(422, post_json(client, path, body).status_code)
        blank = {"name": "   ", "start_date": "2026-07-01", "surface": "Grass"}
        self.assertEqual(
            400, post_json(client, "/api/national-teams/manage/events", blank).status_code
        )

    def test_jersey_zero_and_reversed_dates_are_422(self) -> None:
        client = editor_client()
        member = f"/api/national-teams/manage/squads/{self.squad.slug}/members"
        event = {
            "name": "X",
            "start_date": "2026-07-10",
            "end_date": "2026-07-01",
            "surface": "Grass",
        }

        self.assertEqual(422, post_json(client, member, {"name": "A", "jersey": 0}).status_code)
        self.assertEqual(
            422, post_json(client, "/api/national-teams/manage/events", event).status_code
        )

    def test_paste_over_the_cap_is_refused(self) -> None:
        path = f"/api/national-teams/manage/squads/{self.squad.slug}/paste"
        client = editor_client()

        many = post_json(client, path, {"text": "\n".join(f"Name {n}" for n in range(101))})
        huge = post_json(client, path, {"text": "A" * 20001})

        self.assertEqual(400, many.status_code)
        self.assertEqual(422, huge.status_code)
        self.assertEqual(0, self.squad.members.count())

    def test_wfdf_link_is_normalised_and_checked(self) -> None:
        client = editor_client()
        base = {"name": "WUC", "start_date": "2024-08-31", "surface": "Grass"}
        for i, url in enumerate(
            (
                "https://results.wfdf.sport/wuc",
                "https://results.wfdf.sport/wuc/index.php?view=teams",
            )
        ):
            event = post_json(
                client,
                "/api/national-teams/manage/events",
                {**base, "name": f"WUC {i}", "wfdf_url": url},
            )
            if i == 0:
                self.assertEqual("https://results.wfdf.sport/wuc/", event.json()["wfdf_url"])
                slug = event.json()["slug"]
            else:
                self.assertEqual(
                    "Another event already uses that WFDF link", event.json()["message"]
                )
        for bad in ("javascript:alert(1)", "https://example.com/wuc/"):
            response = post_json(
                client, "/api/national-teams/manage/events", {**base, "wfdf_url": bad}
            )
            self.assertEqual(400, response.status_code)
            self.assertEqual("Not a results.wfdf.sport event link", response.json()["message"])
        blank = post_json(
            client, f"/api/national-teams/manage/events/{slug}", {**base, "wfdf_url": " "}, "put"
        )
        self.assertIsNone(blank.json()["wfdf_url"])
        put = post_json(
            client,
            f"/api/national-teams/manage/events/{slug}",
            {**base, "wfdf_url": "https://results.wfdf.sport/wuc"},
            "put",
        )
        self.assertEqual("https://results.wfdf.sport/wuc/", put.json()["wfdf_url"])

    @patch("server.national_teams.api.import_event")
    def test_import_endpoint_returns_report(self, fake: MagicMock) -> None:
        fake.return_value = ImportReport(
            event=self.squad.event,
            created=["India Mixed"],
            counts={"India Mixed": 3},
            missing=["Gone Player (India Mixed)"],
        )
        client = editor_client()

        ok = post_json(client, "/api/national-teams/manage/import", {"url": "https://x"})

        self.assertEqual("wbuc", ok.json()["event_slug"])
        self.assertEqual({"India Mixed": 3}, ok.json()["counts"])
        self.assertEqual(["Gone Player (India Mixed)"], ok.json()["missing"])
        fake.return_value = ImportReport(error="No India team at this event")
        bad = post_json(client, "/api/national-teams/manage/import", {"url": "https://x"})
        self.assertEqual(400, bad.status_code)

    def test_player_search_needs_three_letters(self) -> None:
        client = editor_client()

        short = client.get("/api/national-teams/manage/players?text=as")
        found = client.get("/api/national-teams/manage/players?text=sha r")

        self.assertEqual([], short.json())
        self.assertEqual([self.player.pk], [p["id"] for p in found.json()])
        self.assertEqual(2000, found.json()[0]["birth_year"])

    def test_public_endpoints_hide_editor_data(self) -> None:
        self.member(player=self.player, status=SquadMember.Status.LINKED)

        text = Client().get(f"/api/national-teams/{self.squad.slug}").content.decode()

        self.assertNotIn("birth_year", text)
        self.assertNotIn("set_by_editor", text)
