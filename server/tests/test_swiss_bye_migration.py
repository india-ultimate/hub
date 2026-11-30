from importlib import import_module

from django.apps import apps

from server.tests.base import ApiBaseTestCase
from server.tournament.models import SwissRound, Tournament

migration = import_module("server.migrations.0200_swiss_bye_is_a_draw")


def stats(wins: int, draws: int, gf: int, ga: int, losses: int = 0) -> dict[str, int]:
    return {"wins": wins, "losses": losses, "draws": draws, "GF": gf, "GA": ga, "rank": 1}


class TestSwissByeMigration(ApiBaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.swiss_round = SwissRound.objects.create(
            tournament=self.tournament,
            name="A",
            sequence_number=1,
            num_rounds=3,
            current_round=2,
            initial_seeding={1: 1, 2: 2, 3: 3},
            results={
                "1": stats(1, 0, 15, 0),
                "2": stats(2, 0, 30, 12),
                "3": stats(2, 1, 38, 20, losses=1),
            },
            byes={"1": 1, "2": 3},
        )

    def results(self) -> dict[str, dict[str, int]]:
        self.swiss_round.refresh_from_db()
        return self.swiss_round.results

    def test_old_byes_become_draws_and_others_are_left_alone(self) -> None:
        migration.byes_to_draws(apps, None)

        results = self.results()
        self.assertEqual(results["1"], stats(0, 1, 0, 0))
        self.assertEqual(results["2"], stats(2, 0, 30, 12))
        self.assertEqual(results["3"], stats(1, 2, 23, 20, losses=1))

    def test_a_bye_that_does_not_fit_is_skipped(self) -> None:
        self.swiss_round.results["1"] = stats(0, 0, 4, 9, losses=1)
        self.swiss_round.save()

        migration.byes_to_draws(apps, None)

        self.assertEqual(self.results()["1"], stats(0, 0, 4, 9, losses=1))
        self.assertEqual(self.results()["3"], stats(1, 2, 23, 20, losses=1))

    def test_completed_tournaments_are_left_alone(self) -> None:
        before = self.results()
        Tournament.objects.filter(pk=self.tournament.pk).update(status=Tournament.Status.COMPLETED)

        migration.byes_to_draws(apps, None)

        self.assertEqual(self.results(), before)

    def test_reverse_restores_the_old_numbers(self) -> None:
        before = self.results()

        migration.byes_to_draws(apps, None)
        migration.draws_to_byes(apps, None)

        self.assertEqual(self.results(), before)
