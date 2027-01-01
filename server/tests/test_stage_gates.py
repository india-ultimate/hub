"""Which stages hold which back, across the stage kinds a format can mix."""

from django.test import TestCase

from server.tests.base import create_event
from server.tournament.models import (
    Bracket,
    CrossPool,
    Match,
    Pool,
    PositionPool,
    SwissRound,
    Tournament,
)
from server.tournament_agent.domain.stage_gates import blocking_keys, stage_key, stage_tiers


def seeds(*numbers: int) -> dict[str, int]:
    return {str(n): n for n in numbers}


class StageGateTests(TestCase):
    def setUp(self) -> None:
        self.tournament = Tournament.objects.create(event=create_event("Nationals"))

    def game(self, seed_1: int = 1, seed_2: int = 2, **stage: object) -> Match:
        return Match.objects.create(
            tournament=self.tournament,
            sequence_number=1,
            placeholder_seed_1=seed_1,
            placeholder_seed_2=seed_2,
            **stage,
        )

    def test_a_normal_cross_pool_holds_back_the_bracket_and_position_pool_it_feeds(self) -> None:
        pools = [
            Pool.objects.create(
                tournament=self.tournament,
                name=name,
                sequence_number=n,
                initial_seeding=seeding,
                results={},
            )
            for n, (name, seeding) in enumerate((("A", seeds(1, 4)), ("B", seeds(2, 3))), 1)
        ]
        cross_pool = CrossPool.objects.create(tournament=self.tournament)
        top = Bracket.objects.create(
            tournament=self.tournament,
            name="1-2",
            sequence_number=1,
            initial_seeding=seeds(1, 2),
            current_seeding=seeds(1, 2),
        )
        rest = PositionPool.objects.create(
            tournament=self.tournament,
            name="E",
            sequence_number=1,
            initial_seeding=seeds(3, 4),
            results={},
        )
        games = [
            self.game(pool=pools[0]),
            self.game(pool=pools[1]),
            self.game(2, 3, cross_pool=cross_pool),
            self.game(bracket=top),
            self.game(3, 4, position_pool=rest),
        ]
        blockers = blocking_keys(games)
        feeders = {stage_key(games[0]), stage_key(games[1])}
        play_in = stage_key(games[2])
        self.assertEqual(blockers[play_in], feeders)
        self.assertEqual(blockers[stage_key(games[3])], feeders | {play_in})
        self.assertEqual(blockers[stage_key(games[4])], feeders | {play_in})
        self.assertEqual(stage_tiers(blockers)[stage_key(games[3])], 2)

    def test_swiss_rounds_feed_like_pools(self) -> None:
        swiss = SwissRound.objects.create(
            tournament=self.tournament, num_rounds=3, initial_seeding=seeds(1, 2), results={}
        )
        top = Bracket.objects.create(
            tournament=self.tournament,
            name="1-2",
            sequence_number=1,
            initial_seeding=seeds(1, 2),
            current_seeding=seeds(1, 2),
        )
        games = [self.game(swiss_round=swiss), self.game(bracket=top)]
        blockers = blocking_keys(games)
        self.assertEqual(blockers[stage_key(games[0])], set())
        self.assertEqual(blockers[stage_key(games[1])], {stage_key(games[0])})

    def test_a_game_with_no_stage_waits_for_everything(self) -> None:
        pool = Pool.objects.create(
            tournament=self.tournament,
            name="A",
            sequence_number=1,
            initial_seeding=seeds(1, 2),
            results={},
        )
        cross_pool = CrossPool.objects.create(tournament=self.tournament)
        games = [self.game(pool=pool), self.game(5, 6, cross_pool=cross_pool), self.game()]
        blockers = blocking_keys(games)
        self.assertEqual(blockers[stage_key(games[2])], {stage_key(games[0]), stage_key(games[1])})
