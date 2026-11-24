from importlib import import_module

from django.apps import apps
from django.test import TestCase

from server.core.models import Team


class NationalCategoryRetiredTests(TestCase):
    def test_national_is_not_a_team_category(self) -> None:
        self.assertNotIn("National", Team.CategoryTypes.values)

    def test_national_teams_become_clubs(self) -> None:
        migration = import_module("server.migrations.0197_team_national_to_club")
        team = Team.objects.create(name="Thira", category="National")

        migration.national_to_club(apps, None)

        team.refresh_from_db()
        self.assertEqual(team.category, "Club")
