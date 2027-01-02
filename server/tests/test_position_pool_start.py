"""A position pool fed by two pools opens only once every team it needs is known."""

from django.test import TestCase

from server.core.models import Team
from server.tests.test_payment_accounts import open_event
from server.tournament import utils
from server.tournament.models import (
    CrossPool,
    Match,
    Pool,
    PositionPool,
    SpiritScore,
    Tournament,
)


def score_all(matches: "list[Match]", tournament: Tournament) -> None:
    for match in matches:
        match.refresh_from_db()
        # The better seed wins, so pool ranks follow the seeding.
        first_wins = match.placeholder_seed_1 < match.placeholder_seed_2
        utils.update_match_score_and_results(
            match, 15 if first_wins else 9, 9 if first_wins else 15
        )
        utils.populate_fixtures(tournament.id)


class PositionPoolStartTests(TestCase):
    def setUp(self) -> None:
        self.tournament = Tournament.objects.create(
            event=open_event(title="Positions", type="OPN"), status=Tournament.Status.LIVE
        )
        teams = [Team.objects.create(name=f"T{i}") for i in range(1, 9)]
        self.tournament.teams.set(teams)
        seeding = {str(i + 1): t.id for i, t in enumerate(teams)}
        self.tournament.initial_seeding = seeding
        self.tournament.current_seeding = dict(seeding)
        self.tournament.save()
        self.pool_a = utils.build_pool(
            self.tournament, name="A", sequence_number=1, seeding=[1, 4, 5, 8]
        )
        self.pool_b = utils.build_pool(
            self.tournament, name="B", sequence_number=1, seeding=[2, 3, 6, 7]
        )
        self.position_pool = utils.build_position_pool(
            self.tournament, name="P", sequence_number=2, seeding=[1, 2, 3, 4]
        )

    def position_games(self) -> "list[Match]":
        return list(Match.objects.filter(position_pool=self.position_pool).order_by("id"))

    def test_no_position_game_opens_while_the_other_pool_plays(self) -> None:
        score_all(list(Match.objects.filter(pool=self.pool_a)), self.tournament)

        # P1 v P4 has both its teams from pool A, but P2 and P3 still depend on pool B.
        self.assertEqual(
            [m.status for m in self.position_games()],
            [Match.Status.YET_TO_FIX] * 6,
        )

    def test_position_games_open_and_score_once_both_pools_finish(self) -> None:
        score_all(list(Match.objects.filter(pool=self.pool_a)), self.tournament)
        score_all(list(Match.objects.filter(pool=self.pool_b)), self.tournament)

        games = self.position_games()
        self.assertEqual([m.status for m in games], [Match.Status.SCHEDULED] * 6)

        score_all(games, self.tournament)

        position_pool = PositionPool.objects.get(pk=self.position_pool.pk)
        by_rank = sorted(position_pool.results.values(), key=lambda r: r["rank"])
        self.assertEqual([r["wins"] for r in by_rank], [3, 2, 1, 0])
        self.tournament.refresh_from_db()
        self.assertEqual(
            {seed: self.tournament.current_seeding[str(seed)] for seed in range(1, 5)},
            {seed: self.tournament.initial_seeding[str(seed)] for seed in range(1, 5)},
        )


class CrossPoolFedPositionPoolTests(TestCase):
    def test_no_position_game_opens_until_every_cross_game_feeding_it_ends(self) -> None:
        tournament = Tournament.objects.create(
            event=open_event(title="Cross positions", type="OPN"), status=Tournament.Status.LIVE
        )
        teams = [Team.objects.create(name=f"T{i}") for i in range(1, 9)]
        tournament.teams.set(teams)
        seeding = {str(i + 1): t.id for i, t in enumerate(teams)}
        tournament.initial_seeding = seeding
        tournament.current_seeding = dict(seeding)
        tournament.save()
        pool_a = utils.build_pool(tournament, name="A", sequence_number=1, seeding=[1, 4, 5, 8])
        pool_b = utils.build_pool(tournament, name="B", sequence_number=1, seeding=[2, 3, 6, 7])
        cross = CrossPool.objects.create(tournament=tournament)
        for seeds in ((3, 6), (4, 5)):
            Match.objects.create(
                tournament=tournament,
                cross_pool=cross,
                sequence_number=1,
                placeholder_seed_1=seeds[0],
                placeholder_seed_2=seeds[1],
            )
        position_pool = utils.build_position_pool(
            tournament, name="P", sequence_number=2, seeding=[3, 4, 5, 6]
        )
        score_all(list(Match.objects.filter(pool__in=[pool_a, pool_b])), tournament)
        score_all(list(Match.objects.filter(cross_pool=cross, placeholder_seed_1=3)), tournament)

        # P3 v P6 has both its teams, but 4 and 5 are still playing their cross game.
        games = list(Match.objects.filter(position_pool=position_pool))
        self.assertEqual({m.status for m in games}, {Match.Status.YET_TO_FIX})

        score_all(list(Match.objects.filter(cross_pool=cross, placeholder_seed_1=4)), tournament)
        games = list(Match.objects.filter(position_pool=position_pool))
        self.assertEqual({m.status for m in games}, {Match.Status.SCHEDULED})
        score_all(games, tournament)
        results = PositionPool.objects.get(pk=position_pool.pk).results
        self.assertEqual(sorted(r["wins"] for r in results.values()), [0, 1, 2, 3])


class PowerCorrectionRefillTests(TestCase):
    def setUp(self) -> None:
        self.tournament = Tournament.objects.create(
            event=open_event(title="Power", type="OPN"), status=Tournament.Status.SCHEDULING
        )
        teams = [Team.objects.create(name=f"T{i}") for i in range(1, 5)]
        self.tournament.teams.set(teams)
        seeding = {str(i + 1): t.id for i, t in enumerate(teams)}
        self.tournament.initial_seeding = seeding
        self.tournament.current_seeding = dict(seeding)
        self.tournament.save()
        self.pool = utils.build_pool(
            self.tournament,
            name="A",
            sequence_number=1,
            seeding=[1, 2, 3, 4],
            ranking=Pool.Ranking.POWER,
        )
        self.position_pool = utils.build_position_pool(
            self.tournament, name="P", sequence_number=2, seeding=[1, 2, 3, 4]
        )
        utils.start_tournament(self.tournament)
        self.tournament.refresh_from_db()
        score_all(list(Match.objects.filter(pool=self.pool)), self.tournament)
        self.game = Match.objects.filter(pool=self.pool).earliest("id")

    def test_a_corrected_power_score_refills_the_position_pool(self) -> None:
        self.assertIsNone(utils.correct_power_pool_score(self.game, 1, 15))

        games = Match.objects.filter(position_pool=self.position_pool)
        self.assertEqual(
            {(m.status, m.team_1 is not None, m.team_2 is not None) for m in games},
            {(Match.Status.SCHEDULED, True, True)},
        )

    def test_no_correction_once_a_placement_game_has_spirit_scores(self) -> None:
        placement = Match.objects.filter(position_pool=self.position_pool).earliest("id")
        placement.spirit_score_team_1 = SpiritScore.objects.create(
            rules=2, fouls=2, fair=2, positive=2, communication=2, total=10
        )
        placement.save()
        teams = (placement.team_1_id, placement.team_2_id)

        self.assertIsNotNone(utils.correct_power_pool_score(self.game, 1, 15))

        placement.refresh_from_db()
        self.assertEqual((placement.team_1_id, placement.team_2_id), teams)
