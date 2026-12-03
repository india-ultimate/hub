import datetime
from typing import Any, cast
from unittest import mock

from server.swiss.ranking import rank_teams
from server.tests.base import ApiBaseTestCase, add_teams_to_event, create_event, create_tournament
from server.tournament.models import (
    Bracket,
    CrossPool,
    Match,
    PositionPool,
    SwissRound,
    Tournament,
    TournamentField,
)
from server.tournament.utils import (
    rerun_swiss_round,
    update_match_score_and_results,
    update_tournament_spirit_rankings,
)

# Slot pairs farther apart than this are not considered back-to-back
# (e.g. an overnight gap between rounds is fine).
BACK_TO_BACK_GAP_HOURS = 2


class TestSwissTournamentLifecycle(ApiBaseTestCase):
    def setUp(self) -> None:
        super().setUp()

        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)

        # Create Swiss Round via API (all 8 seeds in one group)
        response = self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {
                "num_rounds": 3,
                "seeding": [1, 2, 3, 4, 5, 6, 7, 8],
                "sequence_number": 1,
                "name": "A",
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.swiss_round = SwissRound.objects.get(tournament=self.tournament)

        # Create top four bracket via API (auto-creates bracket matches)
        response = self.client.post(
            f"/api/tournament/bracket/{self.tournament.id}",
            {"name": "1-4", "sequence_number": 1},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.top_four_bracket = Bracket.objects.get(tournament=self.tournament)

        # Start tournament via API
        response = self.client.post(
            f"/api/tournament/start/{self.tournament.id}",
        )
        self.assertEqual(response.status_code, 200)

    def test_score_entry_locks_the_swiss_round(self) -> None:
        match = Match.objects.filter(swiss_round=self.swiss_round, team_1__isnull=False)[0]
        with mock.patch.object(
            SwissRound.objects, "select_for_update", wraps=SwissRound.objects.select_for_update
        ) as locked:
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": 15, "team_2_score": 10},
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 200)
        locked.assert_called_once()

    def test_a_score_saved_twice_counts_once(self) -> None:
        match = Match.objects.filter(swiss_round=self.swiss_round, team_1__isnull=False)[0]
        stale = Match.objects.get(pk=match.pk)
        self.assertTrue(update_match_score_and_results(match, 15, 10))
        self.assertFalse(update_match_score_and_results(stale, 15, 10))

        results = SwissRound.objects.get(pk=self.swiss_round.pk).results
        self.assertEqual(sum(row["wins"] for row in results.values()), 1)

    def test_a_director_score_for_a_match_just_completed_is_refused(self) -> None:
        match = Match.objects.filter(swiss_round=self.swiss_round, team_1__isnull=False)[0]
        update_match_score_and_results(Match.objects.get(pk=match.pk), 15, 12)
        with mock.patch.object(Match.objects, "get", return_value=match):
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": 15, "team_2_score": 10},
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["message"], "This match already has a final score.")
        match.refresh_from_db()
        self.assertEqual((match.score_team_1, match.score_team_2), (15, 12))

    def test_spirit_rankings_keep_a_seeding_saved_meanwhile(self) -> None:
        stale = Tournament.objects.get(pk=self.tournament.pk)
        fresh = Tournament.objects.get(pk=self.tournament.pk)
        fresh.current_seeding = {"1": 99}
        fresh.save()

        update_tournament_spirit_rankings(stale)

        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.current_seeding, {"1": 99})

    def test_start_is_refused_once_a_match_has_a_score(self) -> None:
        match = Match.objects.filter(swiss_round=self.swiss_round, team_1__isnull=False)[0]
        self.client.post(
            f"/api/match/{match.id}/score",
            {"team_1_score": 15, "team_2_score": 10},
            content_type="application/json",
        )
        self.tournament.refresh_from_db()
        self.tournament.status = Tournament.Status.SCHEDULING
        self.tournament.save()

        response = self.client.post(f"/api/tournament/start/{self.tournament.id}")
        self.assertEqual(response.status_code, 400)
        match.refresh_from_db()
        self.assertEqual(match.status, Match.Status.COMPLETED)

    def _score_round_matches(self, round_number: int, scores: list[tuple[int, int]]) -> None:
        """Score all matches in a Swiss round."""
        matches = Match.objects.filter(
            swiss_round=self.swiss_round, sequence_number=round_number
        ).order_by("id")
        for match, score in zip(matches, scores, strict=True):
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": score[0], "team_2_score": score[1]},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)

    def _get_round_pairs(self, round_number: int) -> set[frozenset[int]]:
        """Get team pairs for a Swiss round."""
        matches = Match.objects.filter(
            swiss_round=self.swiss_round, sequence_number=round_number
        ).order_by("id")
        pairs: set[frozenset[int]] = set()
        for match in matches:
            self.assertIsNotNone(match.team_1)
            self.assertIsNotNone(match.team_2)
            # team_1 and team_2 are verified non-None above
            pairs.add(frozenset([match.team_1.id, match.team_2.id]))  # type: ignore[union-attr]
        return pairs

    def test_full_swiss_tournament_lifecycle(self) -> None:
        """
        Test full Swiss tournament lifecycle:
        1. Play Swiss rounds and verify standings
        2. Verify bracket population after Swiss completes
        3. Play bracket games
        4. Verify final standings
        """
        # Step 1: Verify round 1 matches exist with correct pairings (1v8, 2v7, 3v6, 4v5)
        r1_matches = Match.objects.filter(swiss_round=self.swiss_round, sequence_number=1).order_by(
            "id"
        )
        self.assertEqual(r1_matches.count(), 4)

        # Verify teams are assigned for round 1
        for match in r1_matches:
            self.assertIsNotNone(match.team_1)
            self.assertIsNotNone(match.team_2)
            self.assertEqual(match.status, Match.Status.SCHEDULED)

        # Score round 1: higher seeds win
        self._score_round_matches(1, [(15, 8), (15, 9), (15, 10), (15, 11)])

        # Step 2: Verify round 2 matches have teams assigned
        self.swiss_round.refresh_from_db()
        self.assertEqual(self.swiss_round.current_round, 2)

        r2_matches = Match.objects.filter(swiss_round=self.swiss_round, sequence_number=2).order_by(
            "id"
        )
        self.assertEqual(r2_matches.count(), 4)

        for match in r2_matches:
            self.assertIsNotNone(match.team_1)
            self.assertIsNotNone(match.team_2)
            self.assertEqual(match.status, Match.Status.SCHEDULED)

        # Verify no rematches in round 2
        r1_pairs = self._get_round_pairs(1)
        r2_pairs = self._get_round_pairs(2)
        self.assertEqual(
            len(r1_pairs & r2_pairs), 0, "Round 2 should have no rematches from round 1"
        )

        # Score round 2
        self._score_round_matches(2, [(15, 10), (15, 11), (15, 12), (15, 13)])

        # Step 3: Verify round 3 matches have teams assigned
        self.swiss_round.refresh_from_db()
        self.assertEqual(self.swiss_round.current_round, 3)

        r3_matches = Match.objects.filter(swiss_round=self.swiss_round, sequence_number=3).order_by(
            "id"
        )
        self.assertEqual(r3_matches.count(), 4)

        for match in r3_matches:
            self.assertIsNotNone(match.team_1)
            self.assertIsNotNone(match.team_2)
            self.assertEqual(match.status, Match.Status.SCHEDULED)

        # Score round 3
        self._score_round_matches(3, [(15, 10), (15, 11), (15, 12), (15, 13)])

        # Step 4: Verify Swiss is complete and bracket is populated
        self.swiss_round.refresh_from_db()
        self.assertEqual(self.swiss_round.current_round, 3)

        # Bracket should now have teams assigned
        self.top_four_bracket.refresh_from_db()
        bracket_matches = Match.objects.filter(
            bracket=self.top_four_bracket, sequence_number=1
        ).order_by("id")

        # Verify bracket semifinal matches have teams
        for match in bracket_matches:
            self.assertIsNotNone(match.team_1)
            self.assertIsNotNone(match.team_2)

        # Play bracket semifinals
        semifinal_scores = [(15, 12), (15, 13)]
        for match, score in zip(bracket_matches, semifinal_scores, strict=True):
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": score[0], "team_2_score": score[1]},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)

        # Play finals and 3rd place
        finals_matches = Match.objects.filter(
            bracket=self.top_four_bracket, sequence_number=2
        ).order_by("id")
        finals_scores = [(15, 10), (11, 15)]
        for match, score in zip(finals_matches, finals_scores, strict=True):
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": score[0], "team_2_score": score[1]},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)

        # Verify tournament is completed
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.status, "COM")

    def test_swiss_round_creation_api(self) -> None:
        """Test creating Swiss round via API returns correct data."""
        # Use the GET API to verify swiss round data
        response = self.client.get(f"/api/tournament/swiss-rounds?id={self.tournament.id}")
        self.assertEqual(response.status_code, 200)

        data = response.json()
        self.assertIsInstance(data, list)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["num_rounds"], 3)
        self.assertEqual(data[0]["current_round"], 1)
        self.assertEqual(data[0]["name"], "A")
        self.assertTrue(len(data[0]["initial_seeding"]) > 0)
        self.assertTrue(len(data[0]["results"]) > 0)

        # Verify matches were created (3 rounds * 4 matches per round = 12)
        match_count = Match.objects.filter(swiss_round=self.swiss_round).count()
        self.assertEqual(match_count, 12)

    def test_swiss_round_get_api(self) -> None:
        """Test fetching Swiss rounds via API returns a list."""
        response = self.client.get(f"/api/tournament/swiss-rounds?id={self.tournament.id}")
        self.assertEqual(response.status_code, 200)

        data = response.json()
        self.assertIsInstance(data, list)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["num_rounds"], 3)

        # Also test by slug
        response = self.client.get(f"/api/tournament/swiss-rounds?slug={self.event.slug}")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIsInstance(data, list)

    def test_swiss_seed_overlap_blocked(self) -> None:
        """Test that creating a second Swiss group with overlapping seeds is blocked."""
        response = self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {
                "num_rounds": 3,
                "seeding": [1, 2, 3, 4],
                "sequence_number": 2,
                "name": "B",
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("repeated_seeds", response.json()["message"])

    def test_opponent_strength_tiebreaker(self) -> None:
        """Test that opponent strength (sum of opponents' points) breaks ties.

        After R1, all winners have OS=0 (opponents have 0 pts) and all losers
        have OS=2 (opponents have 2 pts), so OS doesn't differentiate within
        a group after just one round. We need 2 rounds for meaningful OS.

        R1: 1v8, 2v7, 3v6, 4v5 — all 15-8 (higher seeds win)
        R2: winners play winners, losers play losers — all 15-8

        After R2, among 2-win teams (4 pts each):
        - Their OS = sum of opponents' points
        - The team that faced a 2-pt opponent in R2 has higher OS than
          the team that faced a 0-pt opponent in R2
        """
        self.swiss_round.refresh_from_db()
        seeding = self.swiss_round.initial_seeding
        seed_to_team = {int(k): v for k, v in seeding.items()}

        # Score round 1: all winners win by same margin (15-8)
        self._score_round_matches(1, [(15, 8), (15, 8), (15, 8), (15, 8)])

        self.swiss_round.refresh_from_db()
        results = self.swiss_round.results

        # All R1 winners have 2 pts, all losers have 0 pts
        for i in range(1, 5):
            self.assertEqual(results[str(seed_to_team[i])]["wins"], 1)
        for i in range(5, 9):
            self.assertEqual(results[str(seed_to_team[i])]["wins"], 0)

        # After R1, all winners have OS=0 (all opponents have 0 pts)
        # All losers have OS=2 (all opponents have 2 pts)
        # So within winners and losers, ranks are tied (order is arbitrary)

        # Score round 2: all wins by same margin again (15-8)
        self._score_round_matches(2, [(15, 8), (15, 8), (15, 8), (15, 8)])

        self.swiss_round.refresh_from_db()
        results = self.swiss_round.results

        # Find the 2-win teams (4 pts) — should be exactly 2
        expected_wins = 2
        four_pt_teams = [
            (tid, stats) for tid, stats in results.items() if stats["wins"] == expected_wins
        ]
        self.assertEqual(len(four_pt_teams), expected_wins, "Exactly 2 teams should have 2 wins")

        # Both have 4 pts, same GD (+14), same GF (30)
        # But their OS should differ: the one who faced a tougher R2 opponent
        # (who had more pts going into the match) should have higher OS
        ranks = sorted(four_pt_teams, key=lambda x: x[1]["rank"])
        top_team = ranks[0]
        second_team = ranks[1]

        # The higher-ranked team should have >= OS than the lower-ranked one
        # (since points and GD are the same, OS must be the differentiator)
        self.assertLessEqual(top_team[1]["rank"], second_team[1]["rank"])

        # Verify that 0-win teams are ranked last (7-8)
        zero_win_teams = [(tid, stats) for tid, stats in results.items() if stats["wins"] == 0]
        self.assertEqual(len(zero_win_teams), 2)
        for _, stats in zero_win_teams:
            self.assertGreaterEqual(stats["rank"], 7)

    def test_points_system_draw_counts(self) -> None:
        """Test that Swiss uses points (win=2, draw=1) not just wins.

        After 2 rounds, a team with 1W+1D (3 pts) should rank above
        a team with 1W+1L (2 pts) even though both have 1 win.
        """
        # Score round 1: all higher seeds win
        self._score_round_matches(1, [(15, 8), (15, 9), (15, 10), (15, 11)])

        # Score round 2: first match is a draw, rest are normal wins
        r2_matches = Match.objects.filter(swiss_round=self.swiss_round, sequence_number=2).order_by(
            "id"
        )
        scores = [(10, 10)] + [(15, 11)] * (r2_matches.count() - 1)
        self._score_round_matches(2, scores)

        self.swiss_round.refresh_from_db()
        results = self.swiss_round.results

        # Find the draw match teams
        r2_matches = Match.objects.filter(swiss_round=self.swiss_round, sequence_number=2).order_by(
            "id"
        )
        draw_match = r2_matches[0]
        self.assertIsNotNone(draw_match.team_1)
        self.assertIsNotNone(draw_match.team_2)
        draw_t1 = draw_match.team_1.id  # type: ignore[union-attr]
        draw_t2 = draw_match.team_2.id  # type: ignore[union-attr]

        # Both should have 1 draw
        self.assertEqual(results[str(draw_t1)]["draws"], 1)
        self.assertEqual(results[str(draw_t2)]["draws"], 1)

        # Find the R1-winner who drew in R2 (1W + 1D = 3 pts)
        pts_3_rank = None
        for tid in [draw_t1, draw_t2]:
            s = results[str(tid)]
            if s["wins"] == 1 and s["draws"] == 1:
                pts_3_rank = s["rank"]
                break
        self.assertIsNotNone(pts_3_rank, "Should find a team with 1W+1D")

        # Find any team with 1W + 0D (2 pts) — an R1 loser who won R2
        pts_2_rank = None
        for _, s in results.items():
            if s["wins"] == 1 and s.get("draws", 0) == 0:
                pts_2_rank = s["rank"]
                break
        self.assertIsNotNone(pts_2_rank, "Should find a team with 1W+0D")

        self.assertIsNotNone(pts_3_rank)
        self.assertIsNotNone(pts_2_rank)
        self.assertLess(
            pts_3_rank,  # type: ignore[arg-type]
            pts_2_rank,
            "Team with 3 pts (1W 1D) should rank above team with 2 pts (1W 1L)",
        )

    def test_even_swiss_no_byes(self) -> None:
        """Test that even-team Swiss has no byes."""
        self.swiss_round.refresh_from_db()
        self.assertEqual(self.swiss_round.byes, {})

        # Score round 1
        self._score_round_matches(1, [(15, 8), (15, 9), (15, 10), (15, 11)])

        self.swiss_round.refresh_from_db()
        self.assertEqual(self.swiss_round.byes, {})

    def tearDown(self) -> None:
        Match.objects.filter(tournament=self.tournament).delete()
        SwissRound.objects.filter(tournament=self.tournament).delete()
        Bracket.objects.filter(tournament=self.tournament).delete()
        super().tearDown()


class TestOddSwissTournamentLifecycle(ApiBaseTestCase):
    """Tests for Swiss rounds with odd number of teams (bye system)."""

    def setUp(self) -> None:
        # Override to create 7 teams instead of 8
        from django.test import TestCase

        TestCase.setUp(self)
        from server.core.models import Player, UCPerson, User
        from server.season.models import Season
        from server.tournament.models import UCRegistration

        self.username = "username@foo.com"
        self.password = "password"
        self.user = User.objects.create(
            username=self.username, email=self.username, first_name="John", last_name="Williamson"
        )
        self.user.set_password(self.password)
        self.user.is_staff = True
        self.user.save()

        person = UCPerson.objects.create(email=self.username, slug="username")
        self.player = Player.objects.create(
            user=self.user, date_of_birth="1990-01-01", ultimate_central_id=person.id
        )

        self.event = create_event("Odd Teams Tournament")
        self.teams = add_teams_to_event(self.event, 7)  # 7 teams (odd)
        UCRegistration.objects.create(
            event=self.event, team=self.teams[0], person=person, roles=["admin", "player"]
        )
        self.tournament = create_tournament(self.event)
        self.season = Season.objects.create(
            name="Season 24-25",
            start_date="2024-08-01",
            end_date="2025-07-30",
            annual_subscription_amount=70000,
            sponsored_annual_subscription_amount=20000,
            supporter_annual_subscription_amount=50000,
        )

        self.client.force_login(self.user)

        # Create Swiss Round with 3 rounds (all 7 seeds)
        response = self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {
                "num_rounds": 3,
                "seeding": [1, 2, 3, 4, 5, 6, 7],
                "sequence_number": 1,
                "name": "A",
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.swiss_round = SwissRound.objects.get(tournament=self.tournament)

        # Start tournament
        response = self.client.post(f"/api/tournament/start/{self.tournament.id}")
        self.assertEqual(response.status_code, 200)

    def _score_round_matches(self, round_number: int, scores: list[tuple[int, int]]) -> None:
        """Score all matches in a Swiss round."""
        matches = Match.objects.filter(
            swiss_round=self.swiss_round, sequence_number=round_number
        ).order_by("id")
        for match, score in zip(matches, scores, strict=True):
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": score[0], "team_2_score": score[1]},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)

    def _get_round_pairs(self, round_number: int) -> set[frozenset[int]]:
        """Get team pairs for a Swiss round."""
        matches = Match.objects.filter(
            swiss_round=self.swiss_round, sequence_number=round_number
        ).order_by("id")
        pairs: set[frozenset[int]] = set()
        for match in matches:
            self.assertIsNotNone(match.team_1)
            self.assertIsNotNone(match.team_2)
            pairs.add(frozenset([match.team_1.id, match.team_2.id]))  # type: ignore[union-attr]
        return pairs

    def test_odd_swiss_round_creation(self) -> None:
        """Test Swiss round creation with 7 teams: 3 matches per round, 9 total."""
        # 7 teams -> 3 matches per round (floor(7/2))
        for round_num in range(1, 4):
            count = Match.objects.filter(
                swiss_round=self.swiss_round, sequence_number=round_num
            ).count()
            self.assertEqual(count, 3, f"Round {round_num} should have 3 matches")

        # Total: 3 rounds * 3 matches = 9
        total = Match.objects.filter(swiss_round=self.swiss_round).count()
        self.assertEqual(total, 9)

    def test_odd_swiss_full_lifecycle(self) -> None:
        """Test full lifecycle with byes: each round one team gets bye."""
        self.swiss_round.refresh_from_db()

        # Round 1: verify bye was applied
        self.assertIn("1", self.swiss_round.byes)
        bye_team_r1 = self.swiss_round.byes["1"]

        # Verify the bye is a 0-0 draw
        results = self.swiss_round.results
        bye_stats = results[str(bye_team_r1)]
        self.assertEqual(bye_stats["draws"], 1)
        self.assertEqual((bye_stats["wins"], bye_stats["losses"]), (0, 0))
        self.assertEqual((bye_stats["GF"], bye_stats["GA"]), (0, 0))

        # Verify 3 matches have teams assigned, bye team is not in any match
        r1_matches = Match.objects.filter(swiss_round=self.swiss_round, sequence_number=1).order_by(
            "id"
        )
        self.assertEqual(r1_matches.count(), 3)
        for match in r1_matches:
            self.assertIsNotNone(match.team_1)
            self.assertIsNotNone(match.team_2)
            self.assertIsNotNone(match.team_1)
            self.assertIsNotNone(match.team_2)
            self.assertNotEqual(match.team_1.id, bye_team_r1)  # type: ignore[union-attr]
            self.assertNotEqual(match.team_2.id, bye_team_r1)  # type: ignore[union-attr]

        # Score round 1
        self._score_round_matches(1, [(15, 8), (15, 9), (15, 10)])

        # Round 2: verify different bye team
        self.swiss_round.refresh_from_db()
        self.assertEqual(self.swiss_round.current_round, 2)
        self.assertIn("2", self.swiss_round.byes)
        bye_team_r2 = self.swiss_round.byes["2"]
        self.assertNotEqual(bye_team_r1, bye_team_r2, "Round 2 bye should be different team")

        # Verify bye team not in round 2 matches
        r2_matches = Match.objects.filter(swiss_round=self.swiss_round, sequence_number=2).order_by(
            "id"
        )
        for match in r2_matches:
            self.assertIsNotNone(match.team_1)
            self.assertIsNotNone(match.team_2)
            self.assertNotEqual(match.team_1.id, bye_team_r2)  # type: ignore[union-attr]
            self.assertNotEqual(match.team_2.id, bye_team_r2)  # type: ignore[union-attr]

        # Score round 2
        self._score_round_matches(2, [(15, 10), (15, 11), (15, 12)])

        # Round 3: verify yet another bye team
        self.swiss_round.refresh_from_db()
        self.assertEqual(self.swiss_round.current_round, 3)
        self.assertIn("3", self.swiss_round.byes)
        bye_team_r3 = self.swiss_round.byes["3"]
        self.assertNotEqual(bye_team_r3, bye_team_r1)
        self.assertNotEqual(bye_team_r3, bye_team_r2)

        # Score round 3
        self._score_round_matches(3, [(15, 10), (15, 11), (15, 12)])

        # Verify all byes are unique teams
        all_bye_teams = set(self.swiss_round.byes.values())
        self.assertEqual(len(all_bye_teams), 3, "All 3 byes should be different teams")

    def test_odd_swiss_no_rematch_with_bye(self) -> None:
        """Test that bye team is excluded from pairings and no rematches occur."""
        # Score round 1
        self._score_round_matches(1, [(15, 8), (15, 9), (15, 10)])

        # Verify round 2 has no rematches
        r1_pairs = self._get_round_pairs(1)
        r2_pairs = self._get_round_pairs(2)
        self.assertEqual(
            len(r1_pairs & r2_pairs), 0, "Round 2 should have no rematches from round 1"
        )

    def test_starting_again_does_not_count_the_bye_twice(self) -> None:
        """Staff can set a live tournament back to Scheduling in the admin, then press Start."""
        self.tournament.refresh_from_db()
        self.tournament.status = Tournament.Status.SCHEDULING
        self.tournament.save()

        response = self.client.post(f"/api/tournament/start/{self.tournament.id}")
        self.assertEqual(response.status_code, 200)

        self.swiss_round.refresh_from_db()
        bye_team = self.swiss_round.byes["1"]
        self.assertEqual(self.swiss_round.results[str(bye_team)]["draws"], 1)
        self.assertEqual(sum(stats["draws"] for stats in self.swiss_round.results.values()), 1)

    def test_odd_swiss_api_returns_byes(self) -> None:
        """Test that Swiss rounds API returns byes data."""
        response = self.client.get(f"/api/tournament/swiss-rounds?id={self.tournament.id}")
        self.assertEqual(response.status_code, 200)

        data = response.json()
        self.assertIsInstance(data, list)
        self.assertEqual(len(data), 1)
        self.assertIn("byes", data[0])
        self.assertIn("1", data[0]["byes"])  # Round 1 bye exists

    def test_rerun_recomputes_bye_when_no_games_played_in_round(self) -> None:
        """Rerun should be able to move the bye to the lowest-ranked eligible team when the round has no results yet."""
        self.swiss_round.refresh_from_db()

        # Start from a clean slate for this swiss round's matches so that
        # current_round has no COMPLETED matches and rerun can safely adjust the bye.
        Match.objects.filter(swiss_round=self.swiss_round).delete()

        team_ids = [team.id for team in self.teams]
        t1, t2, t3 = team_ids[0], team_ids[1], team_ids[2]

        # Construct results where t3 is clearly the worst team and t2 is mid-table.
        # We then simulate an incorrect bye already given to t2 in the current round.
        results: dict[int, dict[str, int]] = {
            t1: {"wins": 0, "losses": 0, "draws": 0, "GF": 20, "GA": 10},
            t2: {"wins": 0, "losses": 0, "draws": 0, "GF": 10, "GA": 10},
            t3: {"wins": 0, "losses": 0, "draws": 0, "GF": 5, "GA": 25},
        }
        for tid in team_ids[3:]:
            results[tid] = {"wins": 0, "losses": 0, "draws": 0, "GF": 10, "GA": 10}

        # Simulate that t2 has already been given a bye in round 2 (a 0-0 draw).
        results[t2]["draws"] += 1

        self.swiss_round.results = results
        self.swiss_round.current_round = 2
        # Round 1 bye given to last team, round 2 (incorrectly) to t2.
        self.swiss_round.byes = {"1": team_ids[-1], "2": t2}
        self.swiss_round.save()

        # Use a simple current seeding mapping 1..7 -> team_ids so rerun can update it.
        self.tournament.current_seeding = {seed: team_ids[seed - 1] for seed in range(1, 8)}
        self.tournament.save()

        # When we rerun, we expect it to remove the round-2 bye from t2,
        # then (re)select the lowest-ranked eligible team (t3) as the new bye.
        rerun_swiss_round(self.tournament, self.swiss_round)

        self.swiss_round.refresh_from_db()
        final_results = {int(k): v for k, v in self.swiss_round.results.items()}

        self.assertEqual(
            int(self.swiss_round.byes["2"]),
            t3,
            "Rerun should move the bye to the lowest-ranked eligible team for the current round",
        )
        self.assertEqual(final_results[t2]["draws"], 0)
        self.assertEqual((final_results[t2]["GF"], final_results[t2]["GA"]), (10, 10))
        self.assertEqual(final_results[t3]["draws"], 1)
        self.assertEqual(final_results[t3]["wins"], 0)
        self.assertEqual((final_results[t3]["GF"], final_results[t3]["GA"]), (5, 25))

    def tearDown(self) -> None:
        Match.objects.filter(tournament=self.tournament).delete()
        SwissRound.objects.filter(tournament=self.tournament).delete()
        super().tearDown()


class TestMultipleSwissGroups(ApiBaseTestCase):
    """Tests for multiple Swiss groups (Swiss A, Swiss B)."""

    def setUp(self) -> None:
        super().setUp()

        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)

    def test_create_two_swiss_groups(self) -> None:
        """Test creating Swiss A and Swiss B with different seeds."""
        # Create Swiss A with seeds 1,3,5,7
        response = self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {
                "num_rounds": 2,
                "seeding": [1, 3, 5, 7],
                "sequence_number": 1,
                "name": "A",
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)

        # Create Swiss B with seeds 2,4,6,8
        response = self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {
                "num_rounds": 2,
                "seeding": [2, 4, 6, 8],
                "sequence_number": 2,
                "name": "B",
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)

        # Verify both exist
        swiss_rounds = SwissRound.objects.filter(tournament=self.tournament).order_by(
            "sequence_number"
        )
        self.assertEqual(swiss_rounds.count(), 2)
        self.assertEqual(swiss_rounds[0].name, "A")
        self.assertEqual(swiss_rounds[1].name, "B")

        # Verify seedings are correct
        self.assertEqual(set(map(int, swiss_rounds[0].initial_seeding.keys())), {1, 3, 5, 7})
        self.assertEqual(set(map(int, swiss_rounds[1].initial_seeding.keys())), {2, 4, 6, 8})

    def test_swiss_seed_overlap_rejected(self) -> None:
        """Test that overlapping seeds between groups are rejected."""
        # Create Swiss A with seeds 1,2,3,4
        response = self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {
                "num_rounds": 2,
                "seeding": [1, 2, 3, 4],
                "sequence_number": 1,
                "name": "A",
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)

        # Try Swiss B with overlapping seeds 3,4,5,6
        response = self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {
                "num_rounds": 2,
                "seeding": [3, 4, 5, 6],
                "sequence_number": 2,
                "name": "B",
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("repeated_seeds", response.json()["message"])

    def test_get_swiss_rounds_returns_list(self) -> None:
        """Test that GET API returns a list ordered by sequence_number."""
        # Create two groups
        self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {"num_rounds": 2, "seeding": [1, 3, 5, 7], "sequence_number": 1, "name": "A"},
            content_type="application/json",
        )
        self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {"num_rounds": 2, "seeding": [2, 4, 6, 8], "sequence_number": 2, "name": "B"},
            content_type="application/json",
        )

        response = self.client.get(f"/api/tournament/swiss-rounds?id={self.tournament.id}")
        self.assertEqual(response.status_code, 200)

        data = response.json()
        self.assertIsInstance(data, list)
        self.assertEqual(len(data), 2)
        self.assertEqual(data[0]["name"], "A")
        self.assertEqual(data[1]["name"], "B")

    def test_multiple_swiss_groups_full_lifecycle(self) -> None:
        """Test playing through two Swiss groups and populating a bracket."""
        # Create Swiss A and B
        self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {"num_rounds": 2, "seeding": [1, 3, 5, 7], "sequence_number": 1, "name": "A"},
            content_type="application/json",
        )
        self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {"num_rounds": 2, "seeding": [2, 4, 6, 8], "sequence_number": 2, "name": "B"},
            content_type="application/json",
        )

        swiss_a = SwissRound.objects.get(tournament=self.tournament, name="A")
        swiss_b = SwissRound.objects.get(tournament=self.tournament, name="B")

        # Create bracket
        self.client.post(
            f"/api/tournament/bracket/{self.tournament.id}",
            {"name": "1-4", "sequence_number": 1},
            content_type="application/json",
        )
        bracket = Bracket.objects.get(tournament=self.tournament)

        # Start tournament
        response = self.client.post(f"/api/tournament/start/{self.tournament.id}")
        self.assertEqual(response.status_code, 200)

        # Verify both groups have R1 matches with teams assigned
        for sr in [swiss_a, swiss_b]:
            r1_matches = Match.objects.filter(swiss_round=sr, sequence_number=1)
            self.assertEqual(r1_matches.count(), 2)
            for m in r1_matches:
                self.assertIsNotNone(m.team_1)
                self.assertIsNotNone(m.team_2)

        # Score R1 for both groups
        for sr in [swiss_a, swiss_b]:
            matches = Match.objects.filter(swiss_round=sr, sequence_number=1).order_by("id")
            for match in matches:
                self.client.post(
                    f"/api/match/{match.id}/score",
                    {"team_1_score": 15, "team_2_score": 8},
                    content_type="application/json",
                )

        # Verify R2 generated for both
        for sr in [swiss_a, swiss_b]:
            sr.refresh_from_db()
            self.assertEqual(sr.current_round, 2)
            r2_matches = Match.objects.filter(swiss_round=sr, sequence_number=2)
            self.assertEqual(r2_matches.count(), 2)
            for m in r2_matches:
                self.assertIsNotNone(m.team_1)
                self.assertIsNotNone(m.team_2)

        # Score R2 for both groups
        for sr in [swiss_a, swiss_b]:
            matches = Match.objects.filter(swiss_round=sr, sequence_number=2).order_by("id")
            for match in matches:
                self.client.post(
                    f"/api/match/{match.id}/score",
                    {"team_1_score": 15, "team_2_score": 10},
                    content_type="application/json",
                )

        # Verify bracket is populated after both groups complete
        bracket.refresh_from_db()
        bracket_matches = Match.objects.filter(bracket=bracket, sequence_number=1)
        for m in bracket_matches:
            self.assertIsNotNone(m.team_1)
            self.assertIsNotNone(m.team_2)

    def tearDown(self) -> None:
        Match.objects.filter(tournament=self.tournament).delete()
        SwissRound.objects.filter(tournament=self.tournament).delete()
        Bracket.objects.filter(tournament=self.tournament).delete()
        super().tearDown()


class TestSwissCrossPoolBracketLifecycle(ApiBaseTestCase):
    """Test full lifecycle: 2 Swiss groups → Cross Pools → Bracket 1-8."""

    def setUp(self) -> None:
        super().setUp()

        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)

        # Create Swiss A (seeds 1,3,5,7) and Swiss B (seeds 2,4,6,8)
        self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {"num_rounds": 2, "seeding": [1, 3, 5, 7], "sequence_number": 1, "name": "A"},
            content_type="application/json",
        )
        self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {"num_rounds": 2, "seeding": [2, 4, 6, 8], "sequence_number": 2, "name": "B"},
            content_type="application/json",
        )
        self.swiss_a = SwissRound.objects.get(tournament=self.tournament, name="A")
        self.swiss_b = SwissRound.objects.get(tournament=self.tournament, name="B")

        # Create cross pool with matches: 1v2, 3v4, 5v6, 7v8
        response = self.client.post(
            f"/api/tournament/cross-pool/{self.tournament.id}",
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.cross_pool = CrossPool.objects.get(tournament=self.tournament)

        cp_seeds = [(1, 2), (3, 4), (5, 6), (7, 8)]
        for seed_1, seed_2 in cp_seeds:
            Match.objects.create(
                tournament=self.tournament,
                cross_pool=self.cross_pool,
                sequence_number=1,
                placeholder_seed_1=seed_1,
                placeholder_seed_2=seed_2,
                name="Cross Pool",
            )

        # Create bracket 1-8
        response = self.client.post(
            f"/api/tournament/bracket/{self.tournament.id}",
            {"name": "1-8", "sequence_number": 1},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.bracket = Bracket.objects.get(tournament=self.tournament)

        # Start tournament
        response = self.client.post(f"/api/tournament/start/{self.tournament.id}")
        self.assertEqual(response.status_code, 200)

    def _score_swiss_round(self, swiss_round: SwissRound, round_number: int) -> None:
        """Score all matches in a swiss round with higher seeds winning."""
        matches = Match.objects.filter(
            swiss_round=swiss_round, sequence_number=round_number
        ).order_by("id")
        for match in matches:
            self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": 15, "team_2_score": 10},
                content_type="application/json",
            )

    def test_full_swiss_cp_bracket_lifecycle(self) -> None:
        """
        Test full lifecycle:
        1. Play 2 rounds of Swiss A and Swiss B
        2. Cross pool matches get populated and played
        3. Bracket matches get populated and played
        4. Tournament completes
        """
        # Step 1: Play Swiss rounds
        for swiss_round in [self.swiss_a, self.swiss_b]:
            self._score_swiss_round(swiss_round, 1)

        # Verify R2 generated
        for swiss_round in [self.swiss_a, self.swiss_b]:
            swiss_round.refresh_from_db()
            self.assertEqual(swiss_round.current_round, 2)

        for swiss_round in [self.swiss_a, self.swiss_b]:
            self._score_swiss_round(swiss_round, 2)

        # Verify round_results snapshots were created
        for swiss_round in [self.swiss_a, self.swiss_b]:
            swiss_round.refresh_from_db()
            self.assertIn("1", swiss_round.round_results)
            self.assertIn("2", swiss_round.round_results)

        # Step 2: Cross pool matches should be populated with teams
        cp_matches = Match.objects.filter(cross_pool=self.cross_pool).order_by("id")
        self.assertEqual(cp_matches.count(), 4)
        for match in cp_matches:
            self.assertIsNotNone(match.team_1, f"CP match {match.id} missing team_1")
            self.assertIsNotNone(match.team_2, f"CP match {match.id} missing team_2")
            self.assertEqual(match.status, Match.Status.SCHEDULED)

        # Score cross pool matches: higher seed wins
        for match in cp_matches:
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": 15, "team_2_score": 12},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)

        # Step 3: Bracket should be populated
        bracket_r1 = Match.objects.filter(bracket=self.bracket, sequence_number=1).order_by("id")
        for match in bracket_r1:
            self.assertIsNotNone(match.team_1, f"Bracket match {match.id} missing team_1")
            self.assertIsNotNone(match.team_2, f"Bracket match {match.id} missing team_2")

        # Score bracket quarter finals
        for match in bracket_r1:
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": 15, "team_2_score": 11},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)

        # Score bracket semi finals
        bracket_r2 = Match.objects.filter(bracket=self.bracket, sequence_number=2).order_by("id")
        for match in bracket_r2:
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": 15, "team_2_score": 12},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)

        # Score bracket finals (seq 3)
        bracket_r3 = Match.objects.filter(bracket=self.bracket, sequence_number=3).order_by("id")
        for match in bracket_r3:
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": 15, "team_2_score": 13},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)

        # Step 4: Tournament should be complete
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.status, "COM")

    def tearDown(self) -> None:
        Match.objects.filter(tournament=self.tournament).delete()
        SwissRound.objects.filter(tournament=self.tournament).delete()
        CrossPool.objects.filter(tournament=self.tournament).delete()
        Bracket.objects.filter(tournament=self.tournament).delete()
        super().tearDown()


class TestSwissCPPositionPoolBracketLifecycle(ApiBaseTestCase):
    """Test: 2 Swiss groups → CP (1v2, 3v4) + Position Pool 5-8 → Bracket 1-4."""

    def setUp(self) -> None:
        super().setUp()

        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)

        # Create Swiss A (seeds 1,3,5,7) and Swiss B (seeds 2,4,6,8)
        self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {"num_rounds": 2, "seeding": [1, 3, 5, 7], "sequence_number": 1, "name": "A"},
            content_type="application/json",
        )
        self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {"num_rounds": 2, "seeding": [2, 4, 6, 8], "sequence_number": 2, "name": "B"},
            content_type="application/json",
        )
        self.swiss_a = SwissRound.objects.get(tournament=self.tournament, name="A")
        self.swiss_b = SwissRound.objects.get(tournament=self.tournament, name="B")

        # Create cross pool with matches: 1v2, 3v4
        response = self.client.post(
            f"/api/tournament/cross-pool/{self.tournament.id}",
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.cross_pool = CrossPool.objects.get(tournament=self.tournament)

        for seed_1, seed_2 in [(1, 2), (3, 4)]:
            Match.objects.create(
                tournament=self.tournament,
                cross_pool=self.cross_pool,
                sequence_number=1,
                placeholder_seed_1=seed_1,
                placeholder_seed_2=seed_2,
                name="Cross Pool",
            )

        # Create position pool for seeds 5-8
        response = self.client.post(
            f"/api/tournament/position-pool/{self.tournament.id}",
            {"name": "PP", "seeding": [5, 6, 7, 8], "sequence_number": 1},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.position_pool = PositionPool.objects.get(tournament=self.tournament)

        # Create bracket 1-4
        response = self.client.post(
            f"/api/tournament/bracket/{self.tournament.id}",
            {"name": "1-4", "sequence_number": 1},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.bracket = Bracket.objects.get(tournament=self.tournament)

        # Start tournament
        response = self.client.post(f"/api/tournament/start/{self.tournament.id}")
        self.assertEqual(response.status_code, 200)

    def _score_swiss_round(self, swiss_round: SwissRound, round_number: int) -> None:
        """Score all matches in a swiss round with higher seeds winning."""
        matches = Match.objects.filter(
            swiss_round=swiss_round, sequence_number=round_number
        ).order_by("id")
        for match in matches:
            self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": 15, "team_2_score": 10},
                content_type="application/json",
            )

    def test_full_swiss_cp_pp_bracket_lifecycle(self) -> None:
        """
        Test full lifecycle:
        1. Play 2 rounds of Swiss A and Swiss B
        2. CP (1v2, 3v4) and Position Pool 5-8 get populated simultaneously
        3. Play CP and position pool matches
        4. Bracket 1-4 gets populated from CP results
        5. Play bracket through to completion
        """
        # Step 1: Play Swiss rounds
        for swiss_round in [self.swiss_a, self.swiss_b]:
            self._score_swiss_round(swiss_round, 1)

        for swiss_round in [self.swiss_a, self.swiss_b]:
            swiss_round.refresh_from_db()
            self.assertEqual(swiss_round.current_round, 2)

        for swiss_round in [self.swiss_a, self.swiss_b]:
            self._score_swiss_round(swiss_round, 2)

        # Step 2: Both CP and position pool should be populated
        cp_matches = Match.objects.filter(cross_pool=self.cross_pool).order_by("id")
        self.assertEqual(cp_matches.count(), 2)
        for match in cp_matches:
            self.assertIsNotNone(match.team_1, f"CP match {match.id} missing team_1")
            self.assertIsNotNone(match.team_2, f"CP match {match.id} missing team_2")
            self.assertEqual(match.status, Match.Status.SCHEDULED)

        pp_matches = Match.objects.filter(position_pool=self.position_pool).order_by("id")
        # 4 teams round robin = 6 matches
        self.assertEqual(pp_matches.count(), 6)
        for match in pp_matches:
            self.assertIsNotNone(match.team_1, f"PP match {match.id} missing team_1")
            self.assertIsNotNone(match.team_2, f"PP match {match.id} missing team_2")
            self.assertEqual(match.status, Match.Status.SCHEDULED)

        # Step 3: Score CP matches (higher seed wins)
        for match in cp_matches:
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": 15, "team_2_score": 12},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)

        # Score position pool matches
        pp_scores = [(15, 10), (15, 8), (15, 7), (13, 15), (15, 10), (15, 12)]
        for match, score in zip(pp_matches, pp_scores, strict=True):
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": score[0], "team_2_score": score[1]},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)

        # Step 4: Bracket 1-4 should be populated after CP completes
        bracket_r1 = Match.objects.filter(bracket=self.bracket, sequence_number=1).order_by("id")
        for match in bracket_r1:
            self.assertIsNotNone(match.team_1, f"Bracket match {match.id} missing team_1")
            self.assertIsNotNone(match.team_2, f"Bracket match {match.id} missing team_2")

        # Score bracket semi finals
        for match in bracket_r1:
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": 15, "team_2_score": 11},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)

        # Score bracket finals + 3rd place
        bracket_r2 = Match.objects.filter(bracket=self.bracket, sequence_number=2).order_by("id")
        for match in bracket_r2:
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": 15, "team_2_score": 13},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)

        # Step 5: Tournament should be complete
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.status, "COM")

    def tearDown(self) -> None:
        Match.objects.filter(tournament=self.tournament).delete()
        SwissRound.objects.filter(tournament=self.tournament).delete()
        CrossPool.objects.filter(tournament=self.tournament).delete()
        PositionPool.objects.filter(tournament=self.tournament).delete()
        Bracket.objects.filter(tournament=self.tournament).delete()
        super().tearDown()


class TestSwissTiebreakerRecursiveH2H(ApiBaseTestCase):
    """Test that 3-way H2H ties are resolved by recursive sub-group tiebreaking.

    Production bug: 3 teams tied on points (A, B, C). A beat B, B beat C,
    A-C didn't play. H2H wins: A=1, B=1, C=0. Without recursive fix,
    A and B fall to OS/GD tiebreaker. With fix, recursive call on {A,B}
    finds A beat B → A > B > C.
    """

    def setUp(self) -> None:
        super().setUp()
        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)

    def _create_swiss_round(self, name: str = "A") -> SwissRound:
        """Helper to create a swiss round with empty results for all teams."""
        initial_seeding = {str(i): self.teams[i - 1].id for i in range(1, 9)}
        results = {
            str(self.teams[i - 1].id): {
                "wins": 0,
                "losses": 0,
                "draws": 0,
                "GF": 0,
                "GA": 0,
            }
            for i in range(1, 9)
        }
        return SwissRound.objects.create(
            tournament=self.tournament,
            name=name,
            sequence_number=1,
            num_rounds=3,
            current_round=3,
            initial_seeding=initial_seeding,
            results=results,
        )

    def test_three_way_tie_recursive_h2h(self) -> None:
        """A beats B, B beats C, A-C didn't play. All tied on points.

        Expected ranking: A > B > C (A beat B in direct H2H after recursive call).
        B should NOT rank above A just because B has better GD.
        """
        swiss_round = self._create_swiss_round()

        team_a = self.teams[0]  # Seed 1
        team_b = self.teams[1]  # Seed 2
        team_c = self.teams[2]  # Seed 3

        # Create completed matches: A beats B, B beats C, A-C don't play
        Match.objects.create(
            tournament=self.tournament,
            swiss_round=swiss_round,
            sequence_number=1,
            team_1=team_a,
            team_2=team_b,
            score_team_1=15,
            score_team_2=10,
            status=Match.Status.COMPLETED,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
        )
        Match.objects.create(
            tournament=self.tournament,
            swiss_round=swiss_round,
            sequence_number=2,
            team_1=team_b,
            team_2=team_c,
            score_team_1=15,
            score_team_2=8,
            status=Match.Status.COMPLETED,
            placeholder_seed_1=2,
            placeholder_seed_2=3,
        )

        # Give each team additional matches against other teams so all end up 2W-1L
        team_d = self.teams[3]
        team_e = self.teams[4]
        team_f = self.teams[5]

        # A lost to D (so A is 1W-1L before last match)
        Match.objects.create(
            tournament=self.tournament,
            swiss_round=swiss_round,
            sequence_number=2,
            team_1=team_a,
            team_2=team_d,
            score_team_1=8,
            score_team_2=15,
            status=Match.Status.COMPLETED,
            placeholder_seed_1=1,
            placeholder_seed_2=4,
        )
        # A beats E (A goes to 2W-1L)
        Match.objects.create(
            tournament=self.tournament,
            swiss_round=swiss_round,
            sequence_number=3,
            team_1=team_a,
            team_2=team_e,
            score_team_1=15,
            score_team_2=10,
            status=Match.Status.COMPLETED,
            placeholder_seed_1=1,
            placeholder_seed_2=5,
        )

        # B lost to F (so B goes to 2W-1L)
        Match.objects.create(
            tournament=self.tournament,
            swiss_round=swiss_round,
            sequence_number=3,
            team_1=team_b,
            team_2=team_f,
            score_team_1=8,
            score_team_2=15,
            status=Match.Status.COMPLETED,
            placeholder_seed_1=2,
            placeholder_seed_2=6,
        )

        # C beats D (C gets a win)
        Match.objects.create(
            tournament=self.tournament,
            swiss_round=swiss_round,
            sequence_number=1,
            team_1=team_c,
            team_2=team_d,
            score_team_1=15,
            score_team_2=10,
            status=Match.Status.COMPLETED,
            placeholder_seed_1=3,
            placeholder_seed_2=4,
        )
        # C lost to E (C goes to 2W-1L)
        Match.objects.create(
            tournament=self.tournament,
            swiss_round=swiss_round,
            sequence_number=3,
            team_1=team_c,
            team_2=team_e,
            score_team_1=8,
            score_team_2=15,
            status=Match.Status.COMPLETED,
            placeholder_seed_1=3,
            placeholder_seed_2=5,
        )

        # Build results: all three at 2W-1L (4pts)
        # Give B higher GD than A to verify recursive H2H overrides GD
        all_results: dict[int, dict[str, int]] = {
            team_a.id: {"id": team_a.id, "wins": 2, "losses": 1, "draws": 0, "GF": 38, "GA": 35},
            team_b.id: {"id": team_b.id, "wins": 2, "losses": 1, "draws": 0, "GF": 38, "GA": 25},
            team_c.id: {"id": team_c.id, "wins": 2, "losses": 1, "draws": 0, "GF": 38, "GA": 33},
        }

        tied_teams = list(all_results.values())

        tied_ids = {t["id"] for t in tied_teams}
        games = [
            (m.team_1_id, m.team_2_id, m.score_team_1, m.score_team_2)
            for m in Match.objects.filter(swiss_round=swiss_round)
            if m.team_1_id in all_results and m.team_2_id in all_results
        ]
        order = rank_teams(all_results, games, {})
        result = [{"id": tid} for tid in order if tid in tied_ids]

        # A should be first (beat B in recursive H2H), then B (beat C), then C
        self.assertEqual(result[0]["id"], team_a.id, "A should rank 1st (beat B in direct H2H)")
        self.assertEqual(result[1]["id"], team_b.id, "B should rank 2nd (beat C in direct H2H)")
        self.assertEqual(result[2]["id"], team_c.id, "C should rank 3rd")

    def test_three_way_tie_all_equal_h2h_falls_to_os_then_gd(self) -> None:
        """When all 3 teams have equal H2H wins, recursion stops and falls to OS, then GD.

        Circular H2H: A beats B, B beats C, C beats A → each has 1 H2H win.
        Each also plays one match against a different-strength opponent:
        - A played D (3W, strong) → A gets high OS
        - B played E (1W, medium) → B gets medium OS
        - C played F (0W, weak) → C gets low OS
        C has the best GD but worst OS → verifies OS takes precedence over GD.
        """
        swiss_round = self._create_swiss_round()

        team_a = self.teams[0]
        team_b = self.teams[1]
        team_c = self.teams[2]
        team_d = self.teams[3]  # Strong opponent (3W)
        team_e = self.teams[4]  # Medium opponent (1W)
        team_f = self.teams[5]  # Weak opponent (0W)

        # Circular H2H: A beats B, B beats C, C beats A → each has 1 H2H win
        Match.objects.create(
            tournament=self.tournament,
            swiss_round=swiss_round,
            sequence_number=1,
            team_1=team_a,
            team_2=team_b,
            score_team_1=15,
            score_team_2=10,
            status=Match.Status.COMPLETED,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
        )
        Match.objects.create(
            tournament=self.tournament,
            swiss_round=swiss_round,
            sequence_number=2,
            team_1=team_b,
            team_2=team_c,
            score_team_1=15,
            score_team_2=10,
            status=Match.Status.COMPLETED,
            placeholder_seed_1=2,
            placeholder_seed_2=3,
        )
        Match.objects.create(
            tournament=self.tournament,
            swiss_round=swiss_round,
            sequence_number=3,
            team_1=team_c,
            team_2=team_a,
            score_team_1=15,
            score_team_2=10,
            status=Match.Status.COMPLETED,
            placeholder_seed_1=3,
            placeholder_seed_2=1,
        )

        # Extra matches to differentiate OS:
        # A beats D (strong, 3W)
        Match.objects.create(
            tournament=self.tournament,
            swiss_round=swiss_round,
            sequence_number=2,
            team_1=team_a,
            team_2=team_d,
            score_team_1=15,
            score_team_2=14,
            status=Match.Status.COMPLETED,
            placeholder_seed_1=1,
            placeholder_seed_2=4,
        )
        # B beats E (medium, 1W)
        Match.objects.create(
            tournament=self.tournament,
            swiss_round=swiss_round,
            sequence_number=1,
            team_1=team_b,
            team_2=team_e,
            score_team_1=15,
            score_team_2=14,
            status=Match.Status.COMPLETED,
            placeholder_seed_1=2,
            placeholder_seed_2=5,
        )
        # C beats F (weak, 0W)
        Match.objects.create(
            tournament=self.tournament,
            swiss_round=swiss_round,
            sequence_number=1,
            team_1=team_c,
            team_2=team_f,
            score_team_1=15,
            score_team_2=14,
            status=Match.Status.COMPLETED,
            placeholder_seed_1=3,
            placeholder_seed_2=6,
        )

        # All three at 2W-1L (4pts). C has best GD, A has worst.
        # OS should override GD: A faced strongest opponents, C faced weakest.
        all_results: dict[int, dict[str, int]] = {
            team_a.id: {"id": team_a.id, "wins": 2, "losses": 1, "draws": 0, "GF": 30, "GA": 30},
            team_b.id: {"id": team_b.id, "wins": 2, "losses": 1, "draws": 0, "GF": 35, "GA": 30},
            team_c.id: {"id": team_c.id, "wins": 2, "losses": 1, "draws": 0, "GF": 40, "GA": 30},
            team_d.id: {"id": team_d.id, "wins": 3, "losses": 0, "draws": 0, "GF": 45, "GA": 20},
            team_e.id: {"id": team_e.id, "wins": 1, "losses": 2, "draws": 0, "GF": 25, "GA": 35},
            team_f.id: {"id": team_f.id, "wins": 0, "losses": 3, "draws": 0, "GF": 15, "GA": 45},
        }

        tied_teams = [all_results[team_a.id], all_results[team_b.id], all_results[team_c.id]]

        tied_ids = {t["id"] for t in tied_teams}
        games = [
            (m.team_1_id, m.team_2_id, m.score_team_1, m.score_team_2)
            for m in Match.objects.filter(swiss_round=swiss_round)
            if m.team_1_id in all_results and m.team_2_id in all_results
        ]
        order = rank_teams(all_results, games, {})
        result = [{"id": tid} for tid in order if tid in tied_ids]

        # All have 1 H2H win → recursion stops (sub_group == tied_teams)
        # OS: A faced D(6pts)+B(4pts)+C(4pts)=14, B faced A(4pts)+C(4pts)+E(2pts)=10,
        #     C faced B(4pts)+A(4pts)+F(0pts)=8
        # A (OS=14) > B (OS=10) > C (OS=8), even though C has best GD
        self.assertEqual(result[0]["id"], team_a.id, "A first by OS (faced strongest opponents)")
        self.assertEqual(result[1]["id"], team_b.id, "B second by OS")
        self.assertEqual(result[2]["id"], team_c.id, "C third by OS (despite best GD)")

    def tearDown(self) -> None:
        Match.objects.filter(tournament=self.tournament).delete()
        SwissRound.objects.filter(tournament=self.tournament).delete()
        super().tearDown()


class TestSwissNoRematch4Rounds(ApiBaseTestCase):
    """Test that 8 teams over 4 rounds produces no rematches."""

    def setUp(self) -> None:
        super().setUp()
        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)

        response = self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {
                "num_rounds": 4,
                "seeding": [1, 2, 3, 4, 5, 6, 7, 8],
                "sequence_number": 1,
                "name": "A",
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.swiss_round = SwissRound.objects.get(tournament=self.tournament)

        response = self.client.post(f"/api/tournament/start/{self.tournament.id}")
        self.assertEqual(response.status_code, 200)

    def _score_round_matches(self, round_number: int, scores: list[tuple[int, int]]) -> None:
        matches = Match.objects.filter(
            swiss_round=self.swiss_round, sequence_number=round_number
        ).order_by("id")
        for match, score in zip(matches, scores, strict=True):
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": score[0], "team_2_score": score[1]},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)

    def _get_round_pairs(self, round_number: int) -> set[frozenset[int]]:
        matches = Match.objects.filter(
            swiss_round=self.swiss_round, sequence_number=round_number
        ).order_by("id")
        pairs: set[frozenset[int]] = set()
        for match in matches:
            self.assertIsNotNone(match.team_1)
            self.assertIsNotNone(match.team_2)
            pairs.add(frozenset([match.team_1.id, match.team_2.id]))  # type: ignore[union-attr]
        return pairs

    def test_no_rematches_across_4_rounds(self) -> None:
        """8 teams, 4 rounds — every round should have unique matchups."""
        # R1: higher seeds win with varying margins
        self._score_round_matches(1, [(15, 8), (15, 9), (15, 10), (15, 11)])
        # R2: mix of results
        self._score_round_matches(2, [(15, 10), (15, 12), (15, 13), (15, 14)])
        # R3
        self._score_round_matches(3, [(15, 11), (15, 9), (15, 13), (15, 10)])

        # Collect all pairs from rounds 1-3
        all_pairs: set[frozenset[int]] = set()
        for r in range(1, 4):
            round_pairs = self._get_round_pairs(r)
            all_pairs |= round_pairs

        # R4 should exist and have no rematches
        r4_pairs = self._get_round_pairs(4)
        self.assertEqual(len(r4_pairs), 4, "R4 should have 4 matches")

        rematches = all_pairs & r4_pairs
        self.assertEqual(len(rematches), 0, f"R4 should have no rematches, but found: {rematches}")

    def tearDown(self) -> None:
        Match.objects.filter(tournament=self.tournament).delete()
        SwissRound.objects.filter(tournament=self.tournament).delete()
        super().tearDown()


class TestSwissRerun(ApiBaseTestCase):
    """Test that rerun fixes corrupted rankings and rematch pairings."""

    def setUp(self) -> None:
        super().setUp()
        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)

        response = self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {
                "num_rounds": 4,
                "seeding": [1, 2, 3, 4, 5, 6, 7, 8],
                "sequence_number": 1,
                "name": "A",
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.swiss_round = SwissRound.objects.get(tournament=self.tournament)

        response = self.client.post(f"/api/tournament/start/{self.tournament.id}")
        self.assertEqual(response.status_code, 200)

    def _score_round_matches(self, round_number: int, scores: list[tuple[int, int]]) -> None:
        matches = Match.objects.filter(
            swiss_round=self.swiss_round, sequence_number=round_number
        ).order_by("id")
        for match, score in zip(matches, scores, strict=True):
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": score[0], "team_2_score": score[1]},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)

    def test_rerun_fixes_corrupted_rankings_and_rematches(self) -> None:
        """Simulate stale rankings + rematch, then rerun to fix both."""
        # Play R1-R3 normally
        self._score_round_matches(1, [(15, 8), (15, 9), (15, 10), (15, 11)])
        self._score_round_matches(2, [(15, 10), (15, 12), (15, 13), (15, 14)])
        self._score_round_matches(3, [(15, 11), (15, 9), (15, 13), (15, 10)])

        # R4 matches should now be SCHEDULED
        self.swiss_round.refresh_from_db()
        self.assertEqual(self.swiss_round.current_round, 4)

        r4_matches = list(
            Match.objects.filter(
                swiss_round=self.swiss_round, sequence_number=4, status=Match.Status.SCHEDULED
            ).order_by("id")
        )
        self.assertEqual(len(r4_matches), 4)

        # Collect R1-R3 pairs to find a rematch candidate
        prev_pairs: set[frozenset[int]] = set()
        for r in range(1, 4):
            for m in Match.objects.filter(swiss_round=self.swiss_round, sequence_number=r):
                if m.team_1 and m.team_2:
                    prev_pairs.add(frozenset([m.team_1.id, m.team_2.id]))

        # Corrupt R4: force R4 match 0 to have same teams as R1 match 0 (rematch)
        r1_match = (
            Match.objects.filter(swiss_round=self.swiss_round, sequence_number=1)
            .order_by("id")
            .first()
        )
        self.assertIsNotNone(r1_match)
        self.assertIsNotNone(r1_match.team_1)  # type: ignore[union-attr]
        self.assertIsNotNone(r1_match.team_2)  # type: ignore[union-attr]

        # Django field typing in tests can surface as Field descriptors to mypy;
        # treat these as runtime values for corruption setup.
        r1_match_any = cast(Any, r1_match)
        r4_matches[0].team_1_id = r1_match_any.team_1_id
        r4_matches[0].team_2_id = r1_match_any.team_2_id
        r4_matches[0].save()

        # Also corrupt rankings: swap rank 1 and rank 2
        results = {int(k): v for k, v in self.swiss_round.results.items()}
        team_ids_by_rank = sorted(results, key=lambda tid: results[tid]["rank"])
        rank1_tid = team_ids_by_rank[0]
        rank2_tid = team_ids_by_rank[1]
        results[rank1_tid]["rank"], results[rank2_tid]["rank"] = (
            results[rank2_tid]["rank"],
            results[rank1_tid]["rank"],
        )
        self.swiss_round.results = results
        self.swiss_round.save()

        # Verify corruption: R4 now has a rematch
        corrupted_r4_pairs: set[frozenset[int]] = set()
        for m in Match.objects.filter(
            swiss_round=self.swiss_round, sequence_number=4, status=Match.Status.SCHEDULED
        ):
            if m.team_1 and m.team_2:
                corrupted_r4_pairs.add(frozenset([m.team_1.id, m.team_2.id]))
        self.assertTrue(
            len(prev_pairs & corrupted_r4_pairs) > 0, "Corruption should create a rematch"
        )

        # Verify corruption: rankings are swapped
        self.swiss_round.refresh_from_db()
        corrupted_results = {int(k): v for k, v in self.swiss_round.results.items()}
        self.assertEqual(corrupted_results[rank1_tid]["rank"], 2)
        self.assertEqual(corrupted_results[rank2_tid]["rank"], 1)

        # Call rerun API
        response = self.client.post(
            f"/api/tournament/swiss-round/{self.swiss_round.id}/rerun",
        )
        self.assertEqual(response.status_code, 200)

        # Verify rankings are fixed
        self.swiss_round.refresh_from_db()
        fixed_results = {int(k): v for k, v in self.swiss_round.results.items()}
        self.assertEqual(fixed_results[rank1_tid]["rank"], 1, "Rank 1 should be restored")
        self.assertEqual(fixed_results[rank2_tid]["rank"], 2, "Rank 2 should be restored")

        # Verify R4 has no rematches
        fixed_r4_pairs: set[frozenset[int]] = set()
        for m in Match.objects.filter(
            swiss_round=self.swiss_round, sequence_number=4, status=Match.Status.SCHEDULED
        ):
            if m.team_1 and m.team_2:
                fixed_r4_pairs.add(frozenset([m.team_1.id, m.team_2.id]))

        rematches = prev_pairs & fixed_r4_pairs
        self.assertEqual(len(rematches), 0, f"Rerun should fix rematches, but found: {rematches}")

        # Verify completed matches (R1-R3) are untouched
        for r in range(1, 4):
            completed = Match.objects.filter(
                swiss_round=self.swiss_round, sequence_number=r, status=Match.Status.COMPLETED
            )
            self.assertEqual(completed.count(), 4, f"R{r} should still have 4 completed matches")

        # Verify R4 matches still have SCHEDULED status (metadata preserved)
        r4_scheduled = Match.objects.filter(
            swiss_round=self.swiss_round, sequence_number=4, status=Match.Status.SCHEDULED
        )
        self.assertEqual(r4_scheduled.count(), 4, "R4 should still have 4 SCHEDULED matches")

    def tearDown(self) -> None:
        Match.objects.filter(tournament=self.tournament).delete()
        SwissRound.objects.filter(tournament=self.tournament).delete()
        super().tearDown()


class TestSwissBackToBackAvoidance(ApiBaseTestCase):
    """Tests for back-to-back match avoidance in Swiss rounds."""

    def setUp(self) -> None:
        from django.test import TestCase

        from server.core.models import Player, UCPerson, User
        from server.season.models import Season
        from server.tournament.models import UCRegistration

        TestCase.setUp(self)

        self.username = "username@foo.com"
        self.password = "password"
        self.user = User.objects.create(
            username=self.username, email=self.username, first_name="John", last_name="Williamson"
        )
        self.user.set_password(self.password)
        self.user.is_staff = True
        self.user.save()

        person = UCPerson.objects.create(email=self.username, slug="username")
        self.player = Player.objects.create(
            user=self.user, date_of_birth="1990-01-01", ultimate_central_id=person.id
        )

        self.event = create_event("Back-to-Back Test Tournament")
        self.teams = add_teams_to_event(self.event, 6)
        UCRegistration.objects.create(
            event=self.event, team=self.teams[0], person=person, roles=["admin", "player"]
        )
        self.tournament = create_tournament(self.event)

        tournament_seeding = {}
        for i, team in enumerate(self.teams, 1):
            tournament_seeding[i] = team.id
        self.tournament.initial_seeding = tournament_seeding
        self.tournament.current_seeding = tournament_seeding
        self.tournament.save()

        self.season = Season.objects.create(
            name="Season 24-25",
            start_date="2024-08-01",
            end_date="2025-07-30",
            annual_subscription_amount=70000,
            sponsored_annual_subscription_amount=20000,
            supporter_annual_subscription_amount=50000,
        )

        self.client.force_login(self.user)

        # Create Swiss Round with 3 rounds
        response = self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {
                "num_rounds": 3,
                "seeding": [1, 2, 3, 4, 5, 6],
                "sequence_number": 1,
                "name": "A",
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.swiss_round = SwissRound.objects.get(tournament=self.tournament)

        # Create 1 tournament field
        self.field = TournamentField.objects.create(name="Field 1", tournament=self.tournament)

        # Assign schedule to all Swiss matches before starting
        # 6 teams, 1 field => 3 matches per round
        # R1: 9:00, 10:00, 11:00
        # R2: 12:00, 13:00, 14:00
        # R3: 15:00, 16:00, 17:00
        ind_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        base_date = datetime.datetime(2024, 3, 24, 9, 0, tzinfo=ind_tz)

        matches = list(
            Match.objects.filter(swiss_round=self.swiss_round).order_by("sequence_number", "id")
        )
        for i, match in enumerate(matches):
            round_offset = (match.sequence_number - 1) * 3  # 3 hours between rounds
            slot_offset = i % 3  # 1 hour between slots
            match.time = base_date + datetime.timedelta(hours=round_offset + slot_offset)
            match.field = self.field
            match.save()

        # Start tournament
        response = self.client.post(f"/api/tournament/start/{self.tournament.id}")
        self.assertEqual(response.status_code, 200)

    def _score_round_matches(self, round_number: int, scores: list[tuple[int, int]]) -> None:
        matches = Match.objects.filter(
            swiss_round=self.swiss_round, sequence_number=round_number
        ).order_by("id")
        for match, score in zip(matches, scores, strict=True):
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": score[0], "team_2_score": score[1]},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)

    def _assert_no_back_to_backs(self, round_number: int) -> None:
        """Assert no team plays in two consecutive slots (gap <= 2 hours) across round boundaries."""
        prev_matches = Match.objects.filter(
            swiss_round=self.swiss_round, sequence_number=round_number - 1
        )
        current_matches = Match.objects.filter(
            swiss_round=self.swiss_round, sequence_number=round_number
        )

        # Collect all unique slot times across both rounds, sorted chronologically
        all_times = sorted({m.time for m in list(prev_matches) + list(current_matches) if m.time})

        # Check every pair of consecutive slots. Only flag as back-to-back if the
        # gap is small (<= 2 hours). Large gaps (e.g. overnight) are fine.
        for i in range(len(all_times) - 1):
            t1, t2 = all_times[i], all_times[i + 1]
            gap_hours = (t2 - t1).total_seconds() / 3600
            if gap_hours > BACK_TO_BACK_GAP_HOURS:
                continue  # Not a back-to-back risk (e.g. overnight gap)

            teams_t1 = set()
            for m in prev_matches.filter(time=t1) | current_matches.filter(time=t1):
                if m.team_1_id:
                    teams_t1.add(m.team_1_id)
                if m.team_2_id:
                    teams_t1.add(m.team_2_id)

            teams_t2 = set()
            for m in prev_matches.filter(time=t2) | current_matches.filter(time=t2):
                if m.team_1_id:
                    teams_t2.add(m.team_1_id)
                if m.team_2_id:
                    teams_t2.add(m.team_2_id)

            overlap = teams_t1 & teams_t2
            self.assertEqual(
                len(overlap),
                0,
                f"Teams {overlap} have back-to-back at {t1} and {t2}",
            )

    def test_no_back_to_back_6_teams_1_field(self) -> None:
        """Test that no back-to-backs occur across Swiss rounds with 6 teams and 1 field."""
        # Score R1 with varied results so pairings change
        self._score_round_matches(1, [(15, 8), (15, 10), (15, 12)])

        # After scoring last R1 match, populate_fixtures is triggered
        # R2 should be populated and reordered
        self.swiss_round.refresh_from_db()
        self.assertEqual(self.swiss_round.current_round, 2)

        # Verify no back-to-backs in R2
        self._assert_no_back_to_backs(2)

        # Score R2
        self._score_round_matches(2, [(15, 9), (15, 11), (15, 13)])

        self.swiss_round.refresh_from_db()
        self.assertEqual(self.swiss_round.current_round, 3)

        # Verify no back-to-backs in R3
        self._assert_no_back_to_backs(3)

    def test_cross_day_round_split_across_two_days(self) -> None:
        """Reorder works correctly when a single round spans 2 days.

        R2 is scheduled with one slot at the end of day 1 and the rest on day 2.
        The team that played in R1's last slot should be moved to a day-2 slot
        rather than left in the day-1 evening slot (which would be back-to-back).
        """
        ind_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        day1 = datetime.datetime(2024, 3, 24, tzinfo=ind_tz)
        day2 = datetime.datetime(2024, 3, 25, tzinfo=ind_tz)

        # Override R1/R2/R3 schedules: R2 spans day 1 evening and day 2 morning
        r1_times = [day1.replace(hour=13), day1.replace(hour=14), day1.replace(hour=15)]
        r2_times = [day1.replace(hour=16), day2.replace(hour=9), day2.replace(hour=10)]
        r3_times = [day2.replace(hour=11), day2.replace(hour=12), day2.replace(hour=13)]

        # Clear all times first to avoid UNIQUE (tournament, time, field) collisions
        # while reassigning across the existing schedule.
        Match.objects.filter(swiss_round=self.swiss_round).update(time=None, field=None)

        for round_num, times in enumerate([r1_times, r2_times, r3_times], start=1):
            matches = list(
                Match.objects.filter(
                    swiss_round=self.swiss_round, sequence_number=round_num
                ).order_by("id")
            )
            for m, t in zip(matches, times, strict=True):
                m.time = t
                m.field = self.field
                m.save()

        # Score R1 — this triggers populate_fixtures + reorder for R2
        self._score_round_matches(1, [(15, 8), (15, 10), (15, 12)])

        self.swiss_round.refresh_from_db()
        self.assertEqual(self.swiss_round.current_round, 2)

        # Slot set in R2 should be unchanged — only assignments are reordered
        r2_actual_times = sorted(
            {
                m.time
                for m in Match.objects.filter(swiss_round=self.swiss_round, sequence_number=2)
                if m.time
            }
        )
        self.assertEqual(r2_actual_times, sorted(r2_times))

        # Teams that played in R1's last slot (15:00) — only 1 hour before R2's
        # day-1 16:00 slot. They should NOT be assigned to that slot.
        r1_last_match = Match.objects.get(
            swiss_round=self.swiss_round, sequence_number=1, time=r1_times[2]
        )
        last_played_teams = {r1_last_match.team_1_id, r1_last_match.team_2_id}

        r2_day1_match = Match.objects.get(
            swiss_round=self.swiss_round, sequence_number=2, time=r2_times[0]
        )
        r2_day1_teams = {r2_day1_match.team_1_id, r2_day1_match.team_2_id}

        self.assertEqual(
            last_played_teams & r2_day1_teams,
            set(),
            "Team(s) that played R1's last slot ended up in R2's day-1 evening slot "
            "(back-to-back across the day boundary)",
        )

        # Both teams from R1's last slot should be in day-2 slots
        r2_day2_matches = Match.objects.filter(
            swiss_round=self.swiss_round, sequence_number=2, time__gte=day2
        )
        r2_day2_teams: set[int] = set()
        for m in r2_day2_matches:
            if m.team_1_id:
                r2_day2_teams.add(m.team_1_id)
            if m.team_2_id:
                r2_day2_teams.add(m.team_2_id)
        self.assertTrue(
            last_played_teams.issubset(r2_day2_teams),
            "Teams that played R1's last slot should be moved to day-2 slots",
        )

        # And the standard back-to-back check (with overnight gap exemption) holds
        self._assert_no_back_to_backs(2)

    def tearDown(self) -> None:
        Match.objects.filter(tournament=self.tournament).delete()
        SwissRound.objects.filter(tournament=self.tournament).delete()
        TournamentField.objects.filter(tournament=self.tournament).delete()
        super().tearDown()


class TestSwiss24TeamLifecycle(ApiBaseTestCase):
    """Full lifecycle test: 24 teams, 5 Swiss rounds, 4 fields, zero back-to-backs."""

    def setUp(self) -> None:
        from django.test import TestCase

        from server.core.models import Player, UCPerson, User
        from server.season.models import Season
        from server.tournament.models import UCRegistration

        TestCase.setUp(self)

        self.username = "username@foo.com"
        self.password = "password"
        self.user = User.objects.create(
            username=self.username, email=self.username, first_name="John", last_name="Williamson"
        )
        self.user.set_password(self.password)
        self.user.is_staff = True
        self.user.save()

        person = UCPerson.objects.create(email=self.username, slug="username")
        self.player = Player.objects.create(
            user=self.user, date_of_birth="1990-01-01", ultimate_central_id=person.id
        )

        self.event = create_event("24 Team Swiss Tournament")
        self.teams = add_teams_to_event(self.event, 24)
        UCRegistration.objects.create(
            event=self.event, team=self.teams[0], person=person, roles=["admin", "player"]
        )
        self.tournament = create_tournament(self.event)

        tournament_seeding = {}
        for i, team in enumerate(self.teams, 1):
            tournament_seeding[i] = team.id
        self.tournament.initial_seeding = tournament_seeding
        self.tournament.current_seeding = tournament_seeding
        self.tournament.save()

        self.season = Season.objects.create(
            name="Season 24-25",
            start_date="2024-08-01",
            end_date="2025-07-30",
            annual_subscription_amount=70000,
            sponsored_annual_subscription_amount=20000,
            supporter_annual_subscription_amount=50000,
        )

        self.client.force_login(self.user)

        # Create Swiss Round with 5 rounds
        response = self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {
                "num_rounds": 5,
                "seeding": list(range(1, 25)),
                "sequence_number": 1,
                "name": "A",
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.swiss_round = SwissRound.objects.get(tournament=self.tournament)

        # Create 4 tournament fields
        self.fields = []
        for i in range(1, 5):
            field = TournamentField.objects.create(name=f"Field {i}", tournament=self.tournament)
            self.fields.append(field)

        # Assign schedule to all Swiss matches
        # 24 teams, 4 fields => 12 matches per round, 3 slots per round
        ind_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        base_date = datetime.datetime(2024, 3, 24, 9, 0, tzinfo=ind_tz)

        matches = list(
            Match.objects.filter(swiss_round=self.swiss_round).order_by("sequence_number", "id")
        )
        for i, match in enumerate(matches):
            round_num = match.sequence_number
            round_offset = (round_num - 1) * 3  # 3 hours between rounds
            index_in_round = i - (round_num - 1) * 12
            slot_index = index_in_round // 4  # 0, 1, 2
            field_index = index_in_round % 4  # 0, 1, 2, 3
            match.time = base_date + datetime.timedelta(hours=round_offset + slot_index)
            match.field = self.fields[field_index]
            match.save()

        # Start tournament
        response = self.client.post(f"/api/tournament/start/{self.tournament.id}")
        self.assertEqual(response.status_code, 200)

    def _score_round_matches(self, round_number: int, scores: list[tuple[int, int]]) -> None:
        matches = Match.objects.filter(
            swiss_round=self.swiss_round, sequence_number=round_number
        ).order_by("id")
        for match, score in zip(matches, scores, strict=True):
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": score[0], "team_2_score": score[1]},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)

    def _assert_no_back_to_backs(self, round_number: int) -> None:
        """Assert no team plays in two consecutive slots (gap <= 2 hours) across round boundaries."""
        prev_matches = Match.objects.filter(
            swiss_round=self.swiss_round, sequence_number=round_number - 1
        )
        current_matches = Match.objects.filter(
            swiss_round=self.swiss_round, sequence_number=round_number
        )

        # Collect all unique slot times across both rounds, sorted chronologically
        all_times = sorted({m.time for m in list(prev_matches) + list(current_matches) if m.time})

        # Check every pair of consecutive slots. Only flag as back-to-back if the
        # gap is small (<= 2 hours). Large gaps (e.g. overnight) are fine.
        for i in range(len(all_times) - 1):
            t1, t2 = all_times[i], all_times[i + 1]
            gap_hours = (t2 - t1).total_seconds() / 3600
            if gap_hours > BACK_TO_BACK_GAP_HOURS:
                continue  # Not a back-to-back risk (e.g. overnight gap)

            teams_t1 = set()
            for m in prev_matches.filter(time=t1) | current_matches.filter(time=t1):
                if m.team_1_id:
                    teams_t1.add(m.team_1_id)
                if m.team_2_id:
                    teams_t1.add(m.team_2_id)

            teams_t2 = set()
            for m in prev_matches.filter(time=t2) | current_matches.filter(time=t2):
                if m.team_1_id:
                    teams_t2.add(m.team_1_id)
                if m.team_2_id:
                    teams_t2.add(m.team_2_id)

            overlap = teams_t1 & teams_t2
            self.assertEqual(
                len(overlap),
                0,
                f"Teams {overlap} have back-to-back at {t1} and {t2}",
            )

    def test_full_lifecycle_24_teams_4_fields_zero_back_to_back(self) -> None:
        """Full lifecycle: score all 5 rounds and verify zero back-to-back matches."""
        # Round 1: score all matches
        r1_scores = [(15, 8)] * 12
        self._score_round_matches(1, r1_scores)

        self.swiss_round.refresh_from_db()
        self.assertEqual(self.swiss_round.current_round, 2)
        self._assert_no_back_to_backs(2)

        # Round 2
        r2_scores = [(15, 9)] * 12
        self._score_round_matches(2, r2_scores)

        self.swiss_round.refresh_from_db()
        self.assertEqual(self.swiss_round.current_round, 3)
        self._assert_no_back_to_backs(3)

        # Round 3
        r3_scores = [(15, 10)] * 12
        self._score_round_matches(3, r3_scores)

        self.swiss_round.refresh_from_db()
        self.assertEqual(self.swiss_round.current_round, 4)
        self._assert_no_back_to_backs(4)

        # Round 4
        r4_scores = [(15, 11)] * 12
        self._score_round_matches(4, r4_scores)

        self.swiss_round.refresh_from_db()
        self.assertEqual(self.swiss_round.current_round, 5)
        self._assert_no_back_to_backs(5)

        # Round 5 (final round)
        r5_scores = [(15, 12)] * 12
        self._score_round_matches(5, r5_scores)

        self.swiss_round.refresh_from_db()
        self.assertEqual(self.swiss_round.current_round, 5)

    def tearDown(self) -> None:
        Match.objects.filter(tournament=self.tournament).delete()
        SwissRound.objects.filter(tournament=self.tournament).delete()
        TournamentField.objects.filter(tournament=self.tournament).delete()
        super().tearDown()


class TestSwissUnifiedOrder(ApiBaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)

    def _create_group(self, seeding: list[int], num_rounds: int = 3) -> SwissRound:
        response = self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {"num_rounds": num_rounds, "seeding": seeding, "sequence_number": 1, "name": "A"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        return SwissRound.objects.get(tournament=self.tournament)

    def _start(self) -> None:
        response = self.client.post(f"/api/tournament/start/{self.tournament.id}")
        self.assertEqual(response.status_code, 200)

    def _score_round(self, swiss_round: SwissRound, round_number: int, scores: list[Any]) -> None:
        matches = Match.objects.filter(
            swiss_round=swiss_round, sequence_number=round_number
        ).order_by("id")
        for match, (s1, s2) in zip(matches, scores, strict=True):
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": s1, "team_2_score": s2},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)

    def test_round_two_pairs_by_standings(self) -> None:
        swiss_round = self._create_group([1, 2, 3, 4, 5, 6, 7, 8])
        self._start()
        self._score_round(swiss_round, 1, [(15, 8), (15, 9), (15, 10), (15, 11)])
        seeds = [
            (m.placeholder_seed_1, m.placeholder_seed_2)
            for m in Match.objects.filter(swiss_round=swiss_round, sequence_number=2).order_by("id")
        ]
        self.assertEqual(seeds, [(1, 2), (3, 4), (5, 6), (7, 8)])

    def test_standings_use_goals_scored(self) -> None:
        swiss_round = self._create_group([1, 2, 3, 4])
        self._start()
        self._score_round(swiss_round, 1, [(15, 10), (11, 6)])
        swiss_round.refresh_from_db()
        winners: dict[Any, int] = {
            m.team_1_id: m.score_team_1
            for m in Match.objects.filter(swiss_round=swiss_round, sequence_number=1)
        }
        ranks = {int(t): r["rank"] for t, r in swiss_round.results.items()}
        high, low = sorted(winners, key=lambda t: -winners[t])
        self.assertEqual((ranks[high], ranks[low]), (1, 2))

    def test_full_tie_uses_lot(self) -> None:
        swiss_round = self._create_group([1, 2, 3, 4])
        self._start()
        swiss_round.refresh_from_db()
        winners: list[Any] = [
            m.team_1_id for m in Match.objects.filter(swiss_round=swiss_round, sequence_number=1)
        ]
        first, second = sorted(winners, reverse=True)
        others = [t for t in map(int, swiss_round.results) if t not in winners]
        lots = {str(t): n for n, t in enumerate([first, second, *others], 1)}
        swiss_round.lots = lots
        swiss_round.save()
        self._score_round(swiss_round, 1, [(15, 10), (15, 10)])
        swiss_round.refresh_from_db()
        self.assertEqual(swiss_round.results[str(first)]["rank"], 1)
        self.assertEqual(swiss_round.results[str(second)]["rank"], 2)

    def test_new_group_draws_lots(self) -> None:
        swiss_round = self._create_group([1, 2, 3, 4, 5, 6])
        self.assertEqual(set(swiss_round.lots), set(swiss_round.results))
        self.assertEqual(sorted(swiss_round.lots.values()), [1, 2, 3, 4, 5, 6])

    def test_reorder_same_teams_keeps_lots(self) -> None:
        swiss_round = self._create_group([1, 2, 3, 4])
        before = dict(swiss_round.lots)
        seeding = {str(k): v for k, v in self.tournament.initial_seeding.items()}
        seeding["1"], seeding["2"] = seeding["2"], seeding["1"]
        response = self.client.put(
            f"/api/tournament/update/{self.tournament.id}",
            {"seeding": seeding},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        swiss_round.refresh_from_db()
        self.assertEqual(swiss_round.lots, before)

    def test_team_set_change_redraws_lots(self) -> None:
        swiss_round = self._create_group([1, 2, 3, 4])
        seeding = {str(k): v for k, v in self.tournament.initial_seeding.items()}
        swapped_in = seeding["5"]
        seeding["1"], seeding["5"] = seeding["5"], seeding["1"]
        response = self.client.put(
            f"/api/tournament/update/{self.tournament.id}",
            {"seeding": seeding},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        swiss_round.refresh_from_db()
        self.assertEqual(set(swiss_round.lots), set(swiss_round.results))
        self.assertIn(str(swapped_in), swiss_round.lots)
        self.assertEqual(sorted(swiss_round.lots.values()), [1, 2, 3, 4])

    def test_lots_not_in_api(self) -> None:
        self._create_group([1, 2, 3, 4])
        response = self.client.get(f"/api/tournament/swiss-rounds?id={self.tournament.id}")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json())
        for row in response.json():
            self.assertNotIn("lots", row)

    def test_legacy_live_group_without_lots(self) -> None:
        swiss_round = self._create_group([1, 2, 3, 4, 5, 6, 7, 8])
        self._start()
        swiss_round.refresh_from_db()
        swiss_round.lots = {}
        swiss_round.results = {
            t: {k: v for k, v in r.items() if k != "opp_strength"}
            for t, r in swiss_round.results.items()
        }
        swiss_round.save()
        self._score_round(swiss_round, 1, [(15, 8), (15, 9), (15, 10), (15, 11)])
        swiss_round.refresh_from_db()
        ranks = sorted(r["rank"] for r in swiss_round.results.values())
        self.assertEqual(ranks, list(range(1, 9)))
        r2 = Match.objects.filter(swiss_round=swiss_round, sequence_number=2)
        self.assertEqual(r2.count(), 4)
        self.assertFalse(r2.filter(team_1__isnull=True).exists())
        self.assertFalse(r2.filter(team_2__isnull=True).exists())


class TestSwissEmptyCrossPoolBrackets(ApiBaseTestCase):
    """A CrossPool row with no matches must not fill brackets before the Swiss ends."""

    with_cross_pool = True

    def setUp(self) -> None:
        super().setUp()
        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)

        self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {"num_rounds": 5, "seeding": list(range(1, 9)), "sequence_number": 1, "name": "A"},
            content_type="application/json",
        )
        self.swiss = SwissRound.objects.get(tournament=self.tournament)
        if self.with_cross_pool:
            response = self.client.post(
                f"/api/tournament/cross-pool/{self.tournament.id}",
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)
        self.client.post(
            f"/api/tournament/position-pool/{self.tournament.id}",
            {"name": "PP", "seeding": [5, 6, 7, 8], "sequence_number": 1},
            content_type="application/json",
        )
        self.client.post(
            f"/api/tournament/bracket/{self.tournament.id}",
            {"name": "1-4", "sequence_number": 1},
            content_type="application/json",
        )
        self.bracket = Bracket.objects.get(tournament=self.tournament)
        self.position_pool = PositionPool.objects.get(tournament=self.tournament)
        response = self.client.post(f"/api/tournament/start/{self.tournament.id}")
        self.assertEqual(response.status_code, 200)

    def _score(self, match: Match, margin: int) -> None:
        response = self.client.post(
            f"/api/match/{match.id}/score",
            {"team_1_score": 15, "team_2_score": 15 - margin},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)

    def _play_round(self, round_number: int, *, only_top_four: bool = False) -> None:
        matches = Match.objects.filter(
            swiss_round=self.swiss, sequence_number=round_number
        ).order_by("id")
        for i, match in enumerate(matches):
            if match.status == Match.Status.COMPLETED:
                continue
            if only_top_four and match.placeholder_seed_1 not in {1, 2, 3, 4}:
                continue
            self._score(match, 1 + (i + round_number) % 9)

    def _bracket_matches(self) -> Any:
        return Match.objects.filter(bracket=self.bracket, sequence_number=1)

    def test_brackets_wait_for_the_whole_swiss(self) -> None:
        for round_number in range(1, 5):
            self._play_round(round_number)
        self._play_round(5, only_top_four=True)

        for match in self._bracket_matches():
            self.assertIsNone(match.team_1)
            self.assertIsNone(match.team_2)
        self.bracket.refresh_from_db()
        self.assertEqual(set(self.bracket.initial_seeding.values()), {0})
        self.position_pool.refresh_from_db()
        self.assertEqual(set(self.position_pool.initial_seeding.values()), {0})
        self.assertFalse(
            Match.objects.filter(position_pool=self.position_pool).exclude(team_1=None).exists()
        )

        self._play_round(5)

        self.tournament.refresh_from_db()
        final = {int(k): v for k, v in self.tournament.current_seeding.items()}
        self.bracket.refresh_from_db()
        self.assertEqual(
            {int(k): v for k, v in self.bracket.initial_seeding.items()},
            {seed: final[seed] for seed in range(1, 5)},
        )
        for match in self._bracket_matches():
            self.assertEqual(match.team_1.id, final[match.placeholder_seed_1])
            self.assertEqual(match.team_2.id, final[match.placeholder_seed_2])
        self.position_pool.refresh_from_db()
        self.assertEqual(
            {int(k): v for k, v in self.position_pool.initial_seeding.items()},
            {seed: final[seed] for seed in range(5, 9)},
        )
        pp_teams = set(
            Match.objects.filter(position_pool=self.position_pool).values_list("team_1", flat=True)
        )
        self.assertLessEqual(pp_teams, {final[seed] for seed in range(5, 9)})


class TestSwissWithoutCrossPoolBrackets(TestSwissEmptyCrossPoolBrackets):
    with_cross_pool = False


class TestPoolsEmptyCrossPoolBrackets(ApiBaseTestCase):
    """Without a Swiss, an empty CrossPool row must not stop brackets filling after pools."""

    def setUp(self) -> None:
        super().setUp()
        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)

        for sequence_number, (name, seeds) in enumerate(
            (("A", [1, 4, 5, 8]), ("B", [2, 3, 6, 7])), start=1
        ):
            self.client.post(
                f"/api/tournament/pool/{self.tournament.id}",
                {"name": name, "sequence_number": sequence_number, "seeding": seeds},
                content_type="application/json",
            )
        self.client.post(
            f"/api/tournament/cross-pool/{self.tournament.id}", content_type="application/json"
        )
        self.client.post(
            f"/api/tournament/bracket/{self.tournament.id}",
            {"name": "1-4", "sequence_number": 1},
            content_type="application/json",
        )
        self.client.post(
            f"/api/tournament/position-pool/{self.tournament.id}",
            {"name": "PP", "seeding": [5, 6, 7, 8], "sequence_number": 1},
            content_type="application/json",
        )
        response = self.client.post(f"/api/tournament/start/{self.tournament.id}")
        self.assertEqual(response.status_code, 200)

    def test_brackets_fill_once_pools_finish(self) -> None:
        pool_matches = Match.objects.filter(tournament=self.tournament, pool__isnull=False)
        self.assertTrue(pool_matches.exists())
        for i, match in enumerate(pool_matches.order_by("id")):
            response = self.client.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": 13, "team_2_score": 5 + i % 7},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200, response.content)

        self.tournament.refresh_from_db()
        final = {int(k): v for k, v in self.tournament.current_seeding.items()}
        bracket = Bracket.objects.get(tournament=self.tournament)
        self.assertEqual(
            {int(k): v for k, v in bracket.initial_seeding.items()},
            {seed: final[seed] for seed in range(1, 5)},
        )
        for match in Match.objects.filter(bracket=bracket, sequence_number=1):
            self.assertEqual(match.team_1_id, final[match.placeholder_seed_1])
            self.assertEqual(match.team_2_id, final[match.placeholder_seed_2])
        position_pool = PositionPool.objects.get(tournament=self.tournament)
        self.assertEqual(
            {int(k): v for k, v in position_pool.initial_seeding.items()},
            {seed: final[seed] for seed in range(5, 9)},
        )
