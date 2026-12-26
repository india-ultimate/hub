"""Adding or removing a tournament from a Team reseeds the tournament."""

from django.test import TestCase

from server.core.models import Team
from server.tests.test_seed_source import make


class TestSeedingOnTeamSide(TestCase):
    def test_team_side_add_and_remove_update_the_tournament(self) -> None:
        tournament = make(2)
        team = Team.objects.create(name="Late")
        team.tournaments.add(tournament)
        tournament.refresh_from_db()
        self.assertEqual(len(tournament.current_seeding), 3)
        self.assertIn(team.id, tournament.current_seeding.values())

        team.tournaments.remove(tournament)
        tournament.refresh_from_db()
        self.assertEqual(len(tournament.current_seeding), 2)
        self.assertNotIn(team.id, tournament.current_seeding.values())

    def test_team_side_add_redraws_an_unseeded_tournament(self) -> None:
        tournament = make(2)
        tournament.seeded = False
        tournament.save()
        team = Team.objects.create(name="Late")
        before = Team.objects.filter(pk=team.pk).values().get()

        team.tournaments.add(tournament)

        tournament.refresh_from_db()
        self.assertCountEqual(
            [*tournament.teams.values_list("id", flat=True)], tournament.current_seeding.values()
        )
        self.assertIn(team.id, tournament.current_seeding.values())
        self.assertEqual(before, Team.objects.filter(pk=team.pk).values().get())
