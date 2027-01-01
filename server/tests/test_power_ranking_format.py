import datetime
import re
from pathlib import Path
from typing import Any

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import Q

from server.core.models import Team
from server.tests.base import ApiBaseTestCase, create_event, not_none
from server.tournament.models import Match, Pool, Tournament, TournamentField
from server.tournament.power_rating import connected_groups, power_ratings, round_half_up
from server.tournament.utils import (
    build_pool,
    parse_match_time,
    populate_fixtures,
    update_tournament_seeding,
)
from server.tournament_agent.domain.validate import schedule_conflicts

# Beach Nationals 2027 as drawn: the sheet with team names left out, and the
# 29-31 round robin's RR1-3 written as the position pool's own games.
BEACH_SHEET = Path(__file__).parent / "data" / "beach_nationals_2027_schedule.csv"
# The 78 power-ranking games, by seed, in slot order.
BEACH_FIXTURES = [
    (int(a), int(b)) for a, b in re.findall(r"\bT(\d+) v T(\d+)\b", BEACH_SHEET.read_text())
]


class PowerRankingFormatBase(ApiBaseTestCase):
    num_teams = 31

    def setUp(self) -> None:
        super().setUp()
        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)
        event = create_event("Beach Nationals")
        self.beach = Tournament.objects.create(event=event)
        self.beach.teams.add(
            *(Team.objects.create(name=f"Beach {i}") for i in range(1, self.num_teams + 1))
        )
        self.beach.refresh_from_db()
        self.field = TournamentField.objects.create(name="Field 1", tournament=self.beach)

    def post(self, path: str, body: dict[str, Any] | None = None) -> Any:
        response = self.client.post(
            f"/api/tournament/{path}/{self.beach.id}", body or {}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def create_power_pool(self, fixtures: list[tuple[int, int]], **extra: Any) -> Any:
        return self.client.post(
            f"/api/tournament/pool/{self.beach.id}",
            {
                "name": "T",
                "sequence_number": 1,
                "seeding": list(range(1, self.num_teams + 1)),
                "ranking": "PWR",
                "fixtures": fixtures,
                **extra,
            },
            content_type="application/json",
        )

    def score(self, match: Match, score_1: int, score_2: int) -> None:
        response = self.client.post(
            f"/api/match/{match.id}/score",
            {"team_1_score": score_1, "team_2_score": score_2},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)

    def correct(self, match: Match, score_1: int, score_2: int) -> Any:
        return self.client.post(
            f"/api/match/{match.id}/correct-score",
            {"team_1_score": score_1, "team_2_score": score_2},
            content_type="application/json",
        )

    def seeding(self) -> dict[int, int]:
        self.beach.refresh_from_db()
        return {int(seed): int(team) for seed, team in self.beach.current_seeding.items()}


class TestPowerRankingFormat(PowerRankingFormatBase):
    """The whole Beach Nationals format: power ranking, then placement brackets."""

    def setUp(self) -> None:
        super().setUp()
        response = self.create_power_pool(BEACH_FIXTURES)
        self.assertEqual(response.status_code, 200, response.content)
        self.pool = Pool.objects.get(id=response.json()["id"])

        # 25-31 has seven teams: 25 waits while 26-31 play off, the winners join a
        # 25-28 bracket and the losers a 29-31 round robin.
        cross_pool = self.post("cross-pool")
        for hour, (seed_1, seed_2) in enumerate(((26, 31), (27, 30), (28, 29)), start=15):
            self.post(
                "match",
                {
                    "stage": "cross_pool",
                    "stage_id": cross_pool["id"],
                    "seq_num": 1,
                    "time": f"2027-01-09T{hour}:00:00",
                    "field_id": self.field.id,
                    "seed_1": seed_1,
                    "seed_2": seed_2,
                },
            )
        for number, name in enumerate(("1-8", "9-16", "17-24", "25-28"), start=1):
            self.post("bracket", {"name": name, "sequence_number": number})
        self.post("position-pool", {"name": "E", "sequence_number": 1, "seeding": [29, 30, 31]})
        self.post("start")

        # True strength falls with team id; the margin is the strength gap, capped.
        self.team_ids = sorted(self.beach.teams.values_list("id", flat=True))
        self.strength = {team: -index for index, team in enumerate(self.team_ids)}

    def play_power_games(self) -> list[tuple[int, int, int, int]]:
        games = []
        for match in Match.objects.filter(pool=self.pool).order_by("id"):
            team_1, team_2 = not_none(match.team_1_id), not_none(match.team_2_id)
            gap = self.strength[team_1] - self.strength[team_2]
            margin = max(-12, min(12, gap)) or 1
            score_1, score_2 = (13, 13 - margin) if margin > 0 else (13 + margin, 13)
            self.score(match, score_1, score_2)
            games.append((team_1, team_2, score_1, score_2))
        return games

    def test_pool_holds_the_given_fixtures_named_like_any_pool(self) -> None:
        matches = Match.objects.filter(pool=self.pool)
        self.assertEqual(matches.count(), 78)
        self.assertEqual(self.pool.ranking, Pool.Ranking.POWER)
        self.assertEqual(
            sorted((m.placeholder_seed_1, m.placeholder_seed_2) for m in matches),
            sorted(BEACH_FIXTURES),
        )
        self.assertTrue(matches.filter(name="T13 vs T14").exists())
        self.assertTrue(all(m.status == Match.Status.SCHEDULED for m in matches))

    def test_the_tent_schedule_uploads_with_its_own_labels(self) -> None:
        csv = (
            "Date,Start Time,End Time,Field 1\r\n"
            "08/01/2027,07:00:00,07:45:00,T13 v T14\r\n"
            "09/01/2027,15:30:00,16:15:00,1 v 8\r\n"
        )
        response = self.client.post(
            f"/api/tournament/{self.beach.id}/update-schedule",
            {
                "schedule_file": SimpleUploadedFile(
                    "tent.csv", csv.encode(), content_type="text/csv"
                )
            },
        )
        self.assertEqual(response.status_code, 200, response.content)
        power = Match.objects.get(pool=self.pool, name="T13 vs T14")
        quarter = Match.objects.get(bracket__name="1-8", placeholder_seed_1=1, sequence_number=1)
        self.assertEqual(
            (power.time, power.duration_mins, power.field_id),
            (parse_match_time("2027-01-08T07:00"), 45, self.field.id),
        )
        self.assertEqual(quarter.time, parse_match_time("2027-01-09T15:30"))

    def test_the_ranking_appears_once_results_link_every_team(self) -> None:
        self.pool.refresh_from_db()
        start_results, start_seeding = self.pool.results, self.seeding()
        matches = list(Match.objects.filter(pool=self.pool).order_by("id"))
        pairs = [(m.team_1_id, m.team_2_id) for m in matches]
        linked = next(
            n for n in range(1, len(pairs)) if len(connected_groups(self.team_ids, pairs[:n])) == 1
        )
        for match in matches[: linked - 1]:
            self.score(match, 13, 9)
        # Teams that haven't met, even through common opponents, can't be compared yet.
        self.pool.refresh_from_db()
        self.assertEqual(self.pool.results, start_results)
        self.assertEqual(self.seeding(), start_seeding)

        # From the game that links everyone, every result re-ranks the pool.
        for played in range(linked, linked + 3):
            self.score(matches[played - 1], 13, 9)
            self.assert_ranked_by_power(matches[:played])

    def test_deleting_a_played_game_mid_phase_reranks(self) -> None:
        matches = list(Match.objects.filter(pool=self.pool).order_by("id"))
        for match in matches[:-1]:
            self.score(match, 13, 9)
        response = self.client.delete(f"/api/match/{matches[0].id}")
        self.assertEqual(response.status_code, 200, response.content)
        self.assert_ranked_by_power(matches[1:-1])

    def test_deleting_the_last_unplayed_game_fills_the_brackets(self) -> None:
        matches = list(Match.objects.filter(pool=self.pool).order_by("id"))
        for match in matches[:-1]:
            self.score(match, 13, 9)
        response = self.client.delete(f"/api/match/{matches[-1].id}")
        self.assertEqual(response.status_code, 200, response.content)
        self.assert_ranked_by_power(matches[:-1])
        quarter = Match.objects.get(bracket__name="1-8", placeholder_seed_1=1, sequence_number=1)
        self.assertEqual(quarter.team_1_id, self.seeding()[1])

    def test_deleting_a_played_game_after_the_brackets_start_keeps_the_seeding(self) -> None:
        self.play_power_games()
        quarter = Match.objects.get(bracket__name="1-8", placeholder_seed_1=1, sequence_number=1)
        self.score(quarter, 5, 13)  # the 8 seed's upset moves it to seed 1
        seeding = self.seeding()
        played = not_none(Match.objects.filter(pool=self.pool).first())
        response = self.client.delete(f"/api/match/{played.id}")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.seeding(), seeding)

    def test_deleting_a_played_game_before_placement_starts_reranks_and_reseeds(self) -> None:
        games = self.play_power_games()
        played = not_none(Match.objects.filter(pool=self.pool).order_by("id").last())
        response = self.client.delete(f"/api/match/{played.id}")
        self.assertEqual(response.status_code, 200, response.content)

        expected = power_ratings(games[:-1], self.team_ids)
        self.pool.refresh_from_db()
        results = {int(team): row for team, row in self.pool.results.items()}
        for team in self.team_ids:
            self.assertEqual(results[team]["rating"], round_half_up(expected[team]["rating"]), team)
        ranked = sorted(self.team_ids, key=lambda team: results[team]["rank"])
        seeding = self.seeding()
        self.assertEqual([seeding[seed] for seed in range(1, 32)], ranked)
        quarter = Match.objects.get(bracket__name="1-8", placeholder_seed_1=1, sequence_number=1)
        self.assertEqual((quarter.team_1_id, quarter.team_2_id), (ranked[0], ranked[7]))

    def test_generating_fixtures_ranks_a_pool_finished_by_a_deleted_game(self) -> None:
        matches = list(Match.objects.filter(pool=self.pool).order_by("id"))
        for match in matches[:-1]:
            self.score(match, 13, 9)
        matches[-1].delete()  # as from Django admin, which runs no hooks
        populate_fixtures(self.beach.id)
        self.assert_ranked_by_power(matches[:-1])
        quarter = Match.objects.get(bracket__name="1-8", placeholder_seed_1=1, sequence_number=1)
        self.assertEqual(quarter.team_1_id, self.seeding()[1])

    def test_correcting_a_score_mid_phase_reranks(self) -> None:
        matches = list(Match.objects.filter(pool=self.pool).order_by("id"))
        self.score(matches[0], 9, 13)  # entered the wrong way round
        for match in matches[1:-1]:
            self.score(match, 13, 9)
        response = self.correct(matches[0], 13, 9)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(
            (response.json()["score_team_1"], response.json()["score_team_2"]), (13, 9)
        )
        self.assert_ranked_by_power(matches[:-1])

    def test_correcting_the_last_game_after_the_brackets_fill_reseeds_them(self) -> None:
        games = self.play_power_games()
        before = self.seeding()
        last = not_none(Match.objects.filter(pool=self.pool).order_by("id").last())
        response = self.correct(last, 1, 13)  # the 28 seed won it, not the 2 seed
        self.assertEqual(response.status_code, 200, response.content)

        expected = power_ratings([*games[:-1], (*games[-1][:2], 1, 13)], self.team_ids)
        ranked = sorted(self.team_ids, key=lambda team: -expected[team]["rating"])
        seeding = self.seeding()
        self.assertEqual([seeding[seed] for seed in range(1, 32)], ranked)
        self.assertNotEqual(seeding, before)
        quarters = Match.objects.filter(bracket__name="1-8", sequence_number=1)
        self.assertEqual(
            sorted((m.team_1_id, m.team_2_id) for m in quarters),
            sorted((seeding[s], seeding[9 - s]) for s in (1, 2, 3, 4)),
        )
        play_offs = Match.objects.filter(cross_pool__isnull=False, sequence_number=1)
        self.assertEqual(
            sorted((m.team_1_id, m.team_2_id) for m in play_offs),
            sorted((seeding[a], seeding[b]) for a, b in ((26, 31), (27, 30), (28, 29))),
        )

    def test_a_score_cannot_be_corrected_once_a_placement_game_is_played(self) -> None:
        self.play_power_games()
        quarter = Match.objects.get(bracket__name="1-8", placeholder_seed_1=1, sequence_number=1)
        self.score(quarter, 13, 5)
        seeding = self.seeding()
        last = not_none(Match.objects.filter(pool=self.pool).order_by("id").last())
        response = self.correct(last, 1, 13)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn("Placement Bracket Phase has started", response.json()["message"])
        self.assertEqual(self.seeding(), seeding)

    def test_only_a_manager_can_correct_a_score(self) -> None:
        match = not_none(Match.objects.filter(pool=self.pool).first())
        self.score(match, 13, 9)
        self.user.is_staff = False
        self.user.save()
        response = self.correct(match, 9, 13)
        self.assertEqual(response.status_code, 401, response.content)
        match.refresh_from_db()
        self.assertEqual((match.score_team_1, match.score_team_2), (13, 9))

    def assert_ranked_by_power(self, matches: list[Match]) -> None:
        games = [(m.team_1_id, m.team_2_id, 13, 9) for m in matches]
        ratings = power_ratings(games, self.team_ids)
        self.pool.refresh_from_db()
        results = {int(team): row for team, row in self.pool.results.items()}
        for team in self.team_ids:
            self.assertEqual(results[team]["rating"], round_half_up(ratings[team]["rating"]), team)
            self.assertEqual(
                results[team]["rating_exact"], round_half_up(ratings[team]["rating"], 6)
            )
        by_rank = sorted(self.team_ids, key=lambda team: results[team]["rank"])
        self.assertEqual(
            [results[team]["rating"] for team in by_rank],
            sorted((row["rating"] for row in results.values()), reverse=True),
        )
        seeding = self.seeding()
        self.assertEqual([seeding[seed] for seed in range(1, self.num_teams + 1)], by_rank)

    def test_the_sheet_loads_and_runs_as_drawn(self) -> None:
        event = self.beach.event
        event.start_date, event.end_date = datetime.date(2027, 1, 8), datetime.date(2027, 1, 10)
        event.save()
        for n in range(2, 8):
            TournamentField.objects.create(name=f"Field {n}", tournament=self.beach)
        response = self.client.post(
            f"/api/tournament/{self.beach.id}/update-schedule",
            {
                "schedule_file": SimpleUploadedFile(
                    "sheet.csv", BEACH_SHEET.read_bytes(), content_type="text/csv"
                )
            },
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["message"], "Successfully updated 124 matches")

        games = Match.objects.filter(tournament=self.beach)
        self.assertEqual(games.filter(pool=self.pool).count(), 78)
        self.assertEqual(games.exclude(pool=self.pool).count(), 46)
        self.assertFalse(games.filter(Q(time__isnull=True) | Q(field__isnull=True)).exists())
        self.assertEqual(set(games.values_list("duration_mins", flat=True)), {45})

        def slot(game: Match) -> tuple[Any, str]:
            return game.time, game.field.name if game.field else ""

        self.assertEqual(
            slot(games.get(pool=self.pool, name="T13 vs T14")),
            (parse_match_time("2027-01-08T07:00"), "Field 1"),
        )
        self.assertEqual(
            slot(games.get(cross_pool__isnull=False, placeholder_seed_1=27)),
            (parse_match_time("2027-01-09T17:20"), "Field 1"),
        )
        self.assertEqual(
            slot(games.get(bracket__name="1-8", placeholder_seed_1=1, placeholder_seed_2=2)),
            (parse_match_time("2027-01-10T16:25"), "Field 1"),
        )
        self.assertEqual(
            slot(games.get(position_pool__name="E", name="E1 vs E2")),
            (parse_match_time("2027-01-10T07:55"), "Field 7"),
        )

        conflicts = schedule_conflicts(self.beach)
        self.assertEqual(conflicts["stage_order_violations"], [])
        # The sheet's one slip: the 18 v 19 winner plays 17 v 18 ten minutes later.
        self.assertEqual(len(conflicts["rest_violations"]), 1, conflicts["rest_violations"])
        self.assertEqual(conflicts["rest_violations"][0]["gap_mins"], 10)
        rested = games.filter(time=parse_match_time("2027-01-10T07:55"), field__name="Field 5")
        self.assertEqual(rested.get().placeholder_seed_1, 18)

        self.play_power_games()
        # 1-8 starts on the pool's results alone; the play-in hasn't been played.
        self.assertFalse(games.filter(cross_pool__isnull=False, status="COM").exists())
        quarters = games.filter(bracket__name="1-8", sequence_number=1)
        self.assertEqual(quarters.count(), 4)
        self.assertFalse(quarters.filter(Q(team_1__isnull=True) | Q(team_2__isnull=True)).exists())

        while game := games.filter(status=Match.Status.SCHEDULED).order_by("time").first():
            self.score(game, 13, 10)
        final = self.seeding()
        self.assertEqual(sorted(final), list(range(1, 32)))
        self.assertEqual(sorted(final.values()), self.team_ids)

    def test_power_ranking_seeds_every_placement_bracket(self) -> None:
        games = self.play_power_games()
        expected = power_ratings(games, self.team_ids)
        ranked = sorted(self.team_ids, key=lambda team: -expected[team]["rating"])
        seeding = self.seeding()
        self.assertEqual([seeding[seed] for seed in range(1, 32)], ranked)

        self.pool.refresh_from_db()
        for rank, team in enumerate(ranked, start=1):
            row = self.pool.results[str(team)]
            self.assertEqual(row["rank"], rank)
            self.assertEqual(row["rating"], round_half_up(expected[team]["rating"]))
            # The standings show the rating as the sum of the other two columns.
            self.assertEqual(round(row["opp_rating"] + row["avg_diff"], 2), row["rating"], team)

        def teams_of(**stage: Any) -> list[tuple[int | None, int | None]]:
            return [
                (m.team_1_id, m.team_2_id)
                for m in Match.objects.filter(sequence_number=1, **stage).order_by(
                    "placeholder_seed_1"
                )
            ]

        by_seed = seeding.__getitem__
        self.assertEqual(
            teams_of(bracket__name="1-8"),
            [(by_seed(s), by_seed(9 - s)) for s in (1, 2, 3, 4)],
        )
        self.assertEqual(
            teams_of(cross_pool__isnull=False),
            [(by_seed(26), by_seed(31)), (by_seed(27), by_seed(30)), (by_seed(28), by_seed(29))],
        )
        # Seed 25 waits in the 25-28 bracket for the 28v29 winner.
        self.assertEqual(teams_of(bracket__name="25-28"), [(by_seed(25), None), (None, None)])

    def test_every_placement_is_decided_on_the_field(self) -> None:
        self.play_power_games()
        after_power = self.seeding()
        # Seed 29 beats 28 in the play-off, so it moves into the 25-28 bracket.
        upset = Match.objects.get(cross_pool__isnull=False, placeholder_seed_1=28)
        self.score(upset, 10, 13)
        self.assertEqual(self.seeding()[28], after_power[29])

        while (match := Match.objects.filter(status=Match.Status.SCHEDULED).first()) is not None:
            self.score(match, 13, 10)

        self.assertFalse(Match.objects.filter(tournament=self.beach).exclude(status="COM").exists())
        final = self.seeding()
        self.assertEqual(sorted(final), list(range(1, 32)))
        self.assertEqual(sorted(final.values()), self.team_ids)
        # Higher seeds won every remaining game, so the bracket phase kept the order,
        # apart from the play-off upset.
        swapped = {28: after_power[29], 29: after_power[28]}
        self.assertEqual(final, {**after_power, **swapped})
        # Each team played two or three placement games.
        placement = Match.objects.filter(tournament=self.beach, pool__isnull=True)
        for team in self.team_ids:
            played = placement.filter(Q(team_1_id=team) | Q(team_2_id=team)).count()
            self.assertIn(played, (2, 3), team)


class TestPowerRankingWhileUnlinked(PowerRankingFormatBase):
    num_teams = 4

    def test_a_deletion_that_splits_the_teams_hides_the_ranking_again(self) -> None:
        response = self.create_power_pool([(1, 2), (2, 3), (3, 4), (1, 4)])
        self.assertEqual(response.status_code, 200, response.content)
        pool = Pool.objects.get(id=response.json()["id"])
        start_results, start_seeding = pool.results, self.seeding()
        self.post("start")
        matches = list(
            Match.objects.filter(pool=pool).order_by("placeholder_seed_1", "placeholder_seed_2")
        )
        one_two, one_four, bridge, _ = matches  # 2 v 3 links 3 to the rest
        for match in (one_two, one_four, bridge):
            self.score(match, 13, 9)
        pool.refresh_from_db()
        self.assertTrue(all("rating" in row for row in pool.results.values()))

        response = self.client.delete(f"/api/match/{bridge.id}")
        self.assertEqual(response.status_code, 200, response.content)
        pool.refresh_from_db()
        self.assertEqual(pool.results, start_results)
        self.assertEqual(self.seeding(), start_seeding)

    def test_deleting_the_unplayed_games_ranks_a_pool_still_split(self) -> None:
        response = self.create_power_pool([(1, 2), (2, 3), (3, 4), (1, 4)])
        self.assertEqual(response.status_code, 200, response.content)
        pool = Pool.objects.get(id=response.json()["id"])
        self.post("start")
        one_two, one_four, two_three, three_four = Match.objects.filter(pool=pool).order_by(
            "placeholder_seed_1", "placeholder_seed_2"
        )
        self.score(one_two, 13, 9)
        self.score(three_four, 13, 9)
        for unplayed in (one_four, two_three):
            response = self.client.delete(f"/api/match/{unplayed.id}")
            self.assertEqual(response.status_code, 200, response.content)
        # Every game left is in, so the pool is ranked even though it never linked up.
        pool.refresh_from_db()
        self.assertTrue(all("rating" in row for row in pool.results.values()))

    def test_a_team_left_without_games_waits_for_no_one_and_ranks_last(self) -> None:
        response = self.create_power_pool([(1, 2), (2, 3), (1, 3), (3, 4), (1, 4)])
        self.assertEqual(response.status_code, 200, response.content)
        pool = Pool.objects.get(id=response.json()["id"])
        self.post("start")
        one_two, one_three, one_four, two_three, three_four = Match.objects.filter(
            pool=pool
        ).order_by("placeholder_seed_1", "placeholder_seed_2")
        no_show = not_none(one_four.team_2_id)
        for unplayed in (one_four, three_four):  # seed 4 didn't turn up
            response = self.client.delete(f"/api/match/{unplayed.id}")
            self.assertEqual(response.status_code, 200, response.content)
        self.score(one_two, 13, 9)
        self.score(two_three, 13, 9)
        # 1, 2 and 3 are linked with a game still to play: rank them, the no-show last.
        pool.refresh_from_db()
        self.assertTrue(all("rating" in row for row in pool.results.values()))
        self.assertEqual(pool.results[str(no_show)]["rank"], 4)
        self.assertEqual(self.seeding()[4], no_show)

        self.score(one_three, 13, 9)
        pool.refresh_from_db()
        self.assertEqual(pool.results[str(no_show)]["rank"], 4)
        self.assertEqual(self.seeding()[4], no_show)


class TestPowerRatingColumns(PowerRankingFormatBase):
    num_teams = 8

    def test_each_rating_is_the_sum_of_its_two_shown_parts(self) -> None:
        fixtures = [(1, 5), (2, 6), (3, 7), (4, 8), (1, 6), (2, 7), (3, 8), (4, 5)]
        response = self.create_power_pool(fixtures)
        self.assertEqual(response.status_code, 200, response.content)
        pool = Pool.objects.get(id=response.json()["id"])
        self.post("start")
        scores = [(13, 5), (11, 13), (13, 12), (9, 13), (13, 7), (13, 10), (8, 13)]
        matches = Match.objects.filter(pool=pool).order_by("id")
        for match, (score_1, score_2) in zip(matches, scores, strict=False):
            self.score(match, score_1, score_2)
        # Here one team's parts come to -1.875 and -2.00: rounded apart, they'd show
        # -1.88 + -2.00 beside a rating of -3.87.
        pool.refresh_from_db()
        for team, row in pool.results.items():
            self.assertEqual(round(row["opp_rating"] + row["avg_diff"], 2), row["rating"], team)


class TestPowerPoolBeforeTheStart(PowerRankingFormatBase):
    num_teams = 4

    def test_deleting_every_game_before_the_start_keeps_the_tournament_a_draft(self) -> None:
        response = self.create_power_pool([(1, 2), (2, 3), (3, 4)])
        self.assertEqual(response.status_code, 200, response.content)
        self.post("bracket", {"name": "1-4", "sequence_number": 1})
        status = Tournament.objects.get(id=self.beach.id).status
        for match in Match.objects.filter(pool__isnull=False):
            response = self.client.delete(f"/api/match/{match.id}")
            self.assertEqual(response.status_code, 200, response.content)
        self.beach.refresh_from_db()
        self.assertEqual(self.beach.status, status)
        bracket = Match.objects.filter(bracket__isnull=False, team_1__isnull=False)
        self.assertFalse(bracket.exists())


class TestPowerPoolAfterEveryGame(PowerRankingFormatBase):
    num_teams = 4

    def test_deleting_a_played_game_once_all_are_in_re_ranks(self) -> None:
        # With no brackets yet, the last score marks the tournament completed.
        response = self.create_power_pool([(1, 2), (2, 3), (3, 4), (1, 4)])
        pool = Pool.objects.get(id=response.json()["id"])
        self.post("start")
        games = list(Match.objects.filter(pool=pool).order_by("id"))
        for match, (score_1, score_2) in zip(
            games, [(15, 1), (15, 5), (15, 9), (0, 15)], strict=True
        ):
            self.score(match, score_1, score_2)
        self.beach.refresh_from_db()
        self.assertEqual(self.beach.status, Tournament.Status.COMPLETED)
        pool.refresh_from_db()
        before = {team: row["rating"] for team, row in pool.results.items()}
        response = self.client.delete(f"/api/match/{games[0].id}")
        self.assertEqual(response.status_code, 200, response.content)
        pool.refresh_from_db()
        after = {team: row["rating"] for team, row in pool.results.items()}
        self.assertNotEqual(before, after)


class TestPowerPoolTies(PowerRankingFormatBase):
    num_teams = 4

    def test_a_power_pool_draws_its_lots_when_it_is_made(self) -> None:
        power = Pool.objects.get(id=self.create_power_pool([(1, 2), (2, 3), (3, 4)]).json()["id"])
        self.assertEqual(
            set(map(int, power.lots)), set(self.beach.teams.values_list("id", flat=True))
        )
        self.assertEqual(sorted(power.lots.values()), [1, 2, 3, 4])

    def test_reseeding_before_the_start_gives_every_pool_team_a_lot(self) -> None:
        pool = build_pool(
            self.beach,
            name="T",
            sequence_number=1,
            seeding=[1, 2, 3],
            ranking=Pool.Ranking.POWER,
            fixtures=[(1, 2), (2, 3)],
        )
        seeding = {int(seed): team for seed, team in self.beach.initial_seeding.items()}
        seeding[3], seeding[4] = seeding[4], seeding[3]  # a team from outside the pool
        applied, error = update_tournament_seeding(self.beach, seeding)
        self.assertTrue(applied, error)
        pool.refresh_from_db()
        self.assertEqual(set(pool.lots), set(map(str, pool.initial_seeding.values())))
        self.assertEqual(sorted(pool.lots.values()), [1, 2, 3])

    def test_a_tie_no_step_splits_goes_to_the_lot_and_says_so(self) -> None:
        # A loop of 10-9 wins: every rating 0, one win each, the same points scored.
        pool = Pool.objects.get(
            id=self.create_power_pool([(1, 2), (2, 3), (3, 4), (1, 4)]).json()["id"]
        )
        teams = [self.beach.initial_seeding[str(seed)] for seed in range(1, 5)]
        pool.lots = {str(team): lot for team, lot in zip(teams, [3, 1, 4, 2], strict=True)}
        pool.save()
        self.post("start")
        for match in Match.objects.filter(pool=pool):
            # 1 beats 2, 2 beats 3, 3 beats 4 and 4 beats 1.
            upset = (match.placeholder_seed_1, match.placeholder_seed_2) == (1, 4)
            self.score(match, *((9, 10) if upset else (10, 9)))
        pool.refresh_from_db()
        rows = sorted(pool.results.values(), key=lambda row: row["rank"])
        by_team = {int(team): row for team, row in pool.results.items()}
        self.assertEqual([by_team[team]["rank"] for team in teams], [3, 1, 4, 2])
        self.assertEqual([row["tie_break"] for row in rows], ["lot", "lot", "lot", None])
        self.assertEqual([row["lot"] for row in rows], [1, 2, 3, 4])
        self.assertTrue(all(row["rating_exact"] == 0 for row in rows))


class TestPowerPoolValidation(PowerRankingFormatBase):
    num_teams = 4

    def assert_refused(self, fixtures: list[tuple[int, int]], message: str) -> None:
        response = self.create_power_pool(fixtures)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn(message, response.json()["message"])
        self.assertFalse(Pool.objects.filter(tournament=self.beach).exists())

    def test_fixtures_are_named_low_seed_first_like_a_round_robin(self) -> None:
        response = self.create_power_pool([(2, 1), (4, 3), (3, 2)])
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(
            sorted(Match.objects.values_list("name", "placeholder_seed_1", "placeholder_seed_2")),
            [("T1 vs T2", 1, 2), ("T2 vs T3", 2, 3), ("T3 vs T4", 3, 4)],
        )

    def test_the_schedule_prefers_the_exact_label_over_its_other_spelling(self) -> None:
        # Hand-added matches are named by seed with "v"; generated ones by place with "vs".
        response = self.create_power_pool([(1, 2), (2, 3), (3, 4)], ranking="WIN")
        pool_id = response.json()["id"]
        hand_added = Match.objects.create(
            tournament=self.beach,
            pool_id=pool_id,
            sequence_number=1,
            placeholder_seed_1=1,
            placeholder_seed_2=4,
            name="T2 v T3",
        )
        csv = "Date,Start Time,End Time,Field 1\r\n08/01/2027,07:00:00,07:45:00,T2 v T3\r\n"
        response = self.client.post(
            f"/api/tournament/{self.beach.id}/update-schedule",
            {"schedule_file": SimpleUploadedFile("s.csv", csv.encode(), content_type="text/csv")},
        )
        self.assertEqual(response.status_code, 200, response.content)
        hand_added.refresh_from_db()
        self.assertEqual(hand_added.time, parse_match_time("2027-01-08T07:00"))
        self.assertIsNone(Match.objects.get(name="T2 vs T3").time)

    def test_refuses_seeds_outside_the_pool(self) -> None:
        self.assert_refused([(1, 2), (3, 4), (2, 3), (4, 5)], "seed 5 is not in the pool")

    def test_refuses_a_team_playing_itself(self) -> None:
        self.assert_refused([(1, 2), (3, 4), (2, 3), (3, 3)], "plays itself")

    def test_refuses_a_repeated_game(self) -> None:
        self.assert_refused([(1, 2), (3, 4), (2, 3), (3, 2)], "2 vs 3 is listed twice")

    def test_refuses_a_team_without_games(self) -> None:
        self.assert_refused([(1, 2), (2, 3)], "Seed 4 has no games")

    def test_refuses_teams_without_games_naming_each(self) -> None:
        self.assert_refused([(1, 2)], "Seeds 3 and 4 have no games")

    def test_refuses_power_fixtures_that_split_the_teams(self) -> None:
        self.assert_refused([(1, 2), (3, 4)], "so their Power Ratings can't be compared")

    def test_a_split_is_fine_when_ranked_by_wins(self) -> None:
        response = self.create_power_pool([(1, 2), (3, 4)], ranking="WIN")
        self.assertEqual(response.status_code, 200, response.content)

    def test_a_wins_pool_score_cannot_be_corrected(self) -> None:
        response = self.create_power_pool([(1, 2), (3, 4)], ranking="WIN")
        self.post("start")
        match = Match.objects.filter(pool_id=response.json()["id"]).order_by("id")[0]
        self.score(match, 13, 9)
        response = self.correct(match, 9, 13)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn("Power Ranking", response.json()["message"])

    def test_a_correction_needs_a_finished_game_and_no_negative_scores(self) -> None:
        response = self.create_power_pool([(1, 2), (2, 3), (3, 4)])
        self.post("start")
        match = Match.objects.filter(pool_id=response.json()["id"]).order_by("id")[0]
        self.assertEqual(self.correct(match, 13, 9).status_code, 400)
        self.score(match, 13, 9)
        self.assertEqual(self.correct(match, -1, 9).status_code, 422)

    def test_refuses_an_unknown_ranking(self) -> None:
        response = self.create_power_pool([], ranking="ELO")
        self.assertEqual(response.status_code, 422, response.content)

    def test_no_fixtures_means_round_robin(self) -> None:
        response = self.client.post(
            f"/api/tournament/pool/{self.beach.id}",
            {"name": "A", "sequence_number": 1, "seeding": [1, 2, 3, 4], "ranking": "PWR"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(Match.objects.filter(pool_id=response.json()["id"]).count(), 6)
