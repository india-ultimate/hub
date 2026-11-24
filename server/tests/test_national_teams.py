import datetime
from importlib import import_module
from typing import cast

from django.apps import apps
from django.test import Client, TestCase

from server.committee.models import Committee, Role
from server.core.models import Player, Team, User
from server.national_teams.access import can_manage_national_teams
from server.national_teams.matching import apply_match, match_name
from server.national_teams.models import NEEDS_WORK, InternationalEvent, Squad, SquadMember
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


class TestAccess(TestCase):
    def test_slugs_fit_their_fields_for_the_longest_names(self) -> None:
        event = make_event("W" * 100, "w" * 100)
        squad = Squad.objects.create(
            event=event, division=Squad.Division.WOMENS, age=Squad.Age.GREAT_GRAND_MASTERS
        )

        for obj in (event, squad):
            max_length = cast(int, obj._meta.get_field("slug").max_length)
            self.assertLessEqual(len(obj.slug), max_length)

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

    def test_editor_choice_is_never_rematched(self) -> None:
        make_hub_player("Asha", "Rao", "asha")
    def test_decomposed_names_match_composed_ones(self) -> None:
        zoe = make_hub_player("Zoé", "Bhat", "zoe")
        self.assertEqual(zoe, match_name("Zoe\u0301 Bhat").player)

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

    def test_unknown_slug_404(self) -> None:
        response = Client().get("/api/national-teams/nope")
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


        self.assertEqual(404, response.status_code)
        self.assertEqual("Squad not found", response.json()["message"])
