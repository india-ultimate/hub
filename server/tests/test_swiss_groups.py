"""Swiss byes follow the Swiss group's own team count, not the tournament's."""

from django.test import TestCase

from server.tests.test_seed_source import make
from server.tournament import utils
from server.tournament.models import SwissRound, Tournament


class TestSwissGroupParity(TestCase):
    def two_groups(self, first: int, second: int) -> tuple[Tournament, SwissRound, SwissRound]:
        tournament = make(first + second)
        one = utils.build_swiss_round(
            tournament, name="A", sequence_number=1, seeding=list(range(1, first + 1)), num_rounds=2
        )
        two = utils.build_swiss_round(
            tournament,
            name="B",
            sequence_number=2,
            seeding=list(range(first + 1, first + second + 1)),
            num_rounds=2,
        )
        return tournament, one, two

    def test_odd_group_gets_bye_in_even_tournament(self) -> None:
        tournament, odd, even = self.two_groups(7, 7)
        odd.refresh_from_db()  # as loaded in production, JSON keys are strings
        even.refresh_from_db()
        for group in (odd, even):
            utils.assign_swiss_round_teams(tournament, group, 1)
        self.assertEqual(odd.byes, {"1": odd.initial_seeding["7"]})
        self.assertEqual(even.byes, {"1": even.initial_seeding["14"]})

    def test_even_group_gets_no_bye_in_odd_tournament(self) -> None:
        tournament, odd, even = self.two_groups(7, 8)
        odd.refresh_from_db()  # as loaded in production, JSON keys are strings
        even.refresh_from_db()
        for group in (odd, even):
            utils.assign_swiss_round_teams(tournament, group, 1)
        self.assertEqual(odd.byes, {"1": odd.initial_seeding["7"]})
        self.assertEqual(even.byes, {})

    def test_rerun_keeps_an_even_group_byeless_in_odd_tournament(self) -> None:
        tournament, _odd, even = self.two_groups(7, 8)
        even.refresh_from_db()
        utils.assign_swiss_round_teams(tournament, even, 1)
        utils.rerun_swiss_round(tournament, even)
        even.refresh_from_db()
        self.assertEqual(even.byes, {})
