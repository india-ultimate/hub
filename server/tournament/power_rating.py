"""Power ratings: the least-squares fit of every game's score differential.

Each team gets a rating so that, for every game, rating(team 1) - rating(team 2) is
as close as possible to the actual margin (in the sum-of-squares sense). At that fit a
team's rating is exactly its average opponent rating plus its average margin, which is
how the format is explained to players.

Ratings are only defined up to a constant within each group of teams linked by games,
so every such group is centred on zero (the minimum-norm solution). Early in a
tournament, before all teams are connected, groups that have not met are therefore
not comparable yet; build_pool refuses fixtures that would leave them that way.
"""

from collections.abc import Hashable, Iterable
from typing import TypedDict, TypeVar

Team = TypeVar("Team", bound=Hashable)


class PowerRow(TypedDict):
    rating: float
    avg_diff: float
    opp_rating: float


def power_ratings(
    games: Iterable[tuple[Team, Team, int, int]], teams: Iterable[Team]
) -> dict[Team, PowerRow]:
    """Rate `teams` from `games` given as (team 1, team 2, score 1, score 2)."""
    games = list(games)
    order = list(dict.fromkeys(teams))
    opponents: dict[Team, list[Team]] = {team: [] for team in order}
    margins: dict[Team, list[int]] = {team: [] for team in order}
    for team_1, team_2, score_1, score_2 in games:
        opponents[team_1].append(team_2)
        opponents[team_2].append(team_1)
        margins[team_1].append(score_1 - score_2)
        margins[team_2].append(score_2 - score_1)

    ratings: dict[Team, float] = {}
    for group in _connected_groups(order, opponents):
        ratings.update(_solve_group(group, opponents, margins))

    rows: dict[Team, PowerRow] = {}
    for team in order:
        played = len(margins[team])
        rows[team] = {
            "rating": ratings[team],
            "avg_diff": sum(margins[team]) / played if played else 0.0,
            "opp_rating": sum(ratings[o] for o in opponents[team]) / played if played else 0.0,
        }
    return rows


def connected_groups(teams: Iterable[Team], pairs: Iterable[tuple[Team, Team]]) -> list[list[Team]]:
    """Teams split into groups linked, directly or through others, by `pairs`."""
    order = list(dict.fromkeys(teams))
    opponents: dict[Team, list[Team]] = {team: [] for team in order}
    for team_1, team_2 in pairs:
        opponents[team_1].append(team_2)
        opponents[team_2].append(team_1)
    return _connected_groups(order, opponents)


def _connected_groups(order: list[Team], opponents: dict[Team, list[Team]]) -> list[list[Team]]:
    seen: set[Team] = set()
    groups = []
    for start in order:
        if start in seen:
            continue
        seen.add(start)
        group, frontier = [start], [start]
        while frontier:
            for other in opponents[frontier.pop()]:
                if other not in seen:
                    seen.add(other)
                    group.append(other)
                    frontier.append(other)
        groups.append(group)
    return groups


def _solve_group(
    group: list[Team], opponents: dict[Team, list[Team]], margins: dict[Team, list[int]]
) -> dict[Team, float]:
    # Normal equations L r = b (L: games-played Laplacian, b: summed margins) are
    # singular by one constant; adding 1 to every entry pins the sum of r at zero
    # because the margins in a connected group already sum to zero.
    index = {team: i for i, team in enumerate(group)}
    size = len(group)
    rows = [[1.0] * size + [float(sum(margins[team]))] for team in group]
    for team, i in index.items():
        rows[i][i] += len(opponents[team])
        for other in opponents[team]:
            rows[i][index[other]] -= 1

    # Gaussian elimination with partial pivoting; groups are tournament-sized.
    for col in range(size):
        pivot = max(range(col, size), key=lambda r: abs(rows[r][col]))
        rows[col], rows[pivot] = rows[pivot], rows[col]
        for r in range(size):
            if r != col and rows[r][col]:
                factor = rows[r][col] / rows[col][col]
                rows[r] = [a - factor * b for a, b in zip(rows[r], rows[col], strict=True)]
    return {team: rows[i][size] / rows[i][i] for team, i in index.items()}
