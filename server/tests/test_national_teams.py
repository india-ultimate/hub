import datetime
from importlib import import_module
from typing import cast

from django.apps import apps
from django.test import Client, TestCase

from server.committee.models import Committee, Role
from server.core.models import Player, Team, User
from server.national_teams.access import can_manage_national_teams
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
