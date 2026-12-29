from django.test import SimpleTestCase

from server.tournament.power_rating import power_ratings

# NOCS 2026-27 Nationals Swiss results (27 teams, 65 games), team names replaced by
# numbers. Teams 1-8 are the top eight of the Beach Nationals format note, in its order.
NOCS_GAMES = [
    (1, 2, 11, 12), (22, 21, 8, 11), (6, 4, 6, 10), (8, 5, 11, 12), (26, 3, 8, 12),
    (25, 10, 13, 8), (9, 7, 6, 12), (11, 22, 8, 12), (12, 17, 13, 3), (15, 24, 6, 13),
    (16, 20, 9, 11), (26, 18, 13, 3), (13, 23, 13, 6), (27, 14, 5, 13), (17, 19, 6, 9),
    (12, 16, 13, 8), (1, 26, 13, 5), (18, 24, 7, 12), (2, 7, 12, 7), (24, 27, 13, 3),
    (19, 10, 9, 10), (16, 11, 9, 5), (8, 14, 13, 5), (17, 23, 8, 9), (13, 18, 8, 7),
    (26, 9, 8, 7), (25, 20, 12, 11), (7, 21, 6, 8), (22, 20, 11, 7), (9, 1, 4, 13),
    (23, 11, 4, 13), (20, 13, 9, 6), (19, 18, 5, 13), (17, 15, 8, 7), (24, 16, 8, 9),
    (8, 6, 9, 10), (4, 5, 12, 8), (2, 21, 13, 5), (25, 3, 5, 13), (7, 10, 11, 4),
    (5, 21, 9, 8), (11, 8, 6, 13), (14, 13, 11, 10), (27, 15, 12, 8), (25, 6, 9, 10),
    (10, 9, 4, 9), (14, 12, 8, 10), (3, 4, 10, 9), (4, 1, 9, 12), (23, 8, 5, 13),
    (22, 12, 8, 10), (16, 4, 7, 12), (5, 6, 9, 10), (26, 19, 13, 2), (21, 14, 9, 8),
    (2, 3, 12, 10), (5, 20, 13, 6), (25, 18, 13, 2), (1, 27, 13, 0), (13, 6, 3, 10),
    (2, 15, 13, 0), (3, 11, 13, 3), (9, 12, 9, 8), (17, 10, 2, 13), (24, 22, 8, 9),
]  # fmt: skip

# The format note's table: team -> (avg score differential, avg opponent rating, rating)
PUBLISHED = {
    1: (6.40, 2.42, 8.82),
    2: (5.80, 2.95, 8.75),
    3: (4.20, 3.53, 7.73),
    4: (1.80, 4.79, 6.59),
    5: (0.80, 3.17, 3.97),
    6: (1.20, 2.62, 3.82),
    7: (1.50, 2.21, 3.71),
    8: (4.20, -0.90, 3.30),
}


class TestPowerRatings(SimpleTestCase):
    def test_reproduces_the_published_open_nationals_table(self) -> None:
        rows = power_ratings(NOCS_GAMES, range(1, 28))
        top_eight = sorted(rows, key=lambda team: -rows[team]["rating"])[:8]
        self.assertEqual(top_eight, list(range(1, 9)))
        for team, (avg_diff, opp_rating, rating) in PUBLISHED.items():
            row = rows[team]
            self.assertAlmostEqual(row["avg_diff"], avg_diff, places=2)
            self.assertAlmostEqual(row["opp_rating"], opp_rating, places=2)
            self.assertAlmostEqual(row["rating"], rating, places=2)

    def test_rating_is_average_opponent_rating_plus_average_margin(self) -> None:
        rows = power_ratings(NOCS_GAMES, range(1, 28))
        self.assertAlmostEqual(sum(row["rating"] for row in rows.values()), 0, places=9)
        for row in rows.values():
            self.assertAlmostEqual(row["rating"], row["opp_rating"] + row["avg_diff"], places=9)

    def test_teams_that_never_met_are_compared_through_common_opponents(self) -> None:
        # A beats B by 4, B beats C by 3: A is rated seven points above C.
        rows = power_ratings([("A", "B", 13, 9), ("B", "C", 13, 10)], ["A", "B", "C"])
        self.assertAlmostEqual(rows["A"]["rating"] - rows["C"]["rating"], 7)

    def test_groups_that_have_not_met_are_each_centred_on_zero(self) -> None:
        rows = power_ratings([(1, 2, 13, 9), (3, 4, 13, 7)], [1, 2, 3, 4])
        self.assertEqual(
            [round(rows[team]["rating"], 9) for team in (1, 2, 3, 4)], [2.0, -2.0, 3.0, -3.0]
        )

    def test_a_team_without_games_is_rated_zero(self) -> None:
        rows = power_ratings([(1, 2, 13, 11)], [1, 2, 3])
        self.assertEqual(rows[3], {"rating": 0.0, "avg_diff": 0.0, "opp_rating": 0.0})
        self.assertEqual(power_ratings([], [1]), {1: rows[3]})

    def test_rematches_count_every_game(self) -> None:
        rows = power_ratings([(1, 2, 13, 5), (2, 1, 13, 11)], [1, 2])
        # Margins of +8 and -2 average +3: team 1 is rated three points above team 2.
        self.assertAlmostEqual(rows[1]["rating"] - rows[2]["rating"], 3)
