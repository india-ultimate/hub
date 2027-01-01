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

import math
from collections.abc import Callable, Hashable, Iterable, Mapping
from itertools import combinations, groupby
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


def round_half_up(value: float, digits: int = 2) -> float:
    """`value` to `digits` places as the browser shows it: halves away from zero.

    Float noise is snapped off first, at a thousandth of a millionth, so it can't
    tip a half either way (7.1249999999, or an exact tie at 0.2578125 that the
    solver returns a hair either side); then it works in whole millionths, so
    the arithmetic is exact. Python's round() sends
    halves to the even digit (7.125 -> 7.12) where the page would show 7.13.
    Mirrors roundHalfUp in frontend/src/powerRating.js.
    """
    micro = math.floor(round(abs(value) * 1e6, 3) + 0.5)
    scale = 10 ** (6 - digits)
    rounded = ((micro + scale // 2) // scale) / 10**digits
    return -rounded if value < 0 and rounded else rounded


def rank_by_power(
    games: Iterable[tuple[Team, Team, int, int]],
    teams: Iterable[Team],
    ratings: Mapping[Team, PowerRow],
    lots: Mapping[Team, int],
) -> tuple[list[Team], dict[Team, str]]:
    """`teams` by Power Rating, exact ties broken by the format's steps in order.

    Head-to-head (win share in games among the tied teams, only if each pair has
    met), win percentage, strength of schedule (average opponent rating), average
    points scored, then the lot drawn when the pool was made. A step that splits a
    tied group restarts from head-to-head within each part. Also returns, for each
    team ranked just above a team it was tied with, the step that decided it.
    """
    games = list(games)
    teams = list(dict.fromkeys(teams))
    record = {team: {"played": 0, "won": 0.0, "scored": 0} for team in teams}
    for team_1, team_2, score_1, score_2 in games:
        for team, own, other in ((team_1, score_1, score_2), (team_2, score_2, score_1)):
            if team in record:
                row = record[team]
                row["played"] += 1
                row["scored"] += own
                row["won"] += 1 if own > other else 0.5 if own == other else 0

    def exact(value: float) -> float:
        return round_half_up(value, 6)  # float noise must not split a tie

    def per_game(team: Team, key: str) -> float:
        played = record[team]["played"]
        return record[team][key] / played if played else 0.0

    steps: dict[str, Callable[[Team], float]] = {
        "win percentage": lambda team: exact(per_game(team, "won")),
        "strength of schedule": lambda team: exact(
            ratings[team]["rating"] - ratings[team]["avg_diff"]
        ),
        "points scored": lambda team: exact(per_game(team, "scored")),
    }
    reasons: dict[Team, str] = {}

    def head_to_head(group: list[Team]) -> Callable[[Team], float] | None:
        members = set(group)
        among = [g for g in games if g[0] in members and g[1] in members and g[0] != g[1]]
        met = {frozenset(g[:2]) for g in among}
        if any(frozenset(pair) not in met for pair in combinations(group, 2)):
            return None
        share = {team: [0.0, 0] for team in group}
        for team_1, team_2, score_1, score_2 in among:
            for team, own, other in ((team_1, score_1, score_2), (team_2, score_2, score_1)):
                share[team][0] += 1 if own > other else 0.5 if own == other else 0
                share[team][1] += 1
        return lambda team: exact(share[team][0] / share[team][1])

    def split(group: list[Team], key: Callable[[Team], float], step: str) -> list[Team] | None:
        parts = [list(part) for _, part in groupby(sorted(group, key=key, reverse=True), key)]
        if len(parts) == 1:
            return None
        ranked: list[Team] = []
        for i, part in enumerate(parts):
            ranked += settle(part)
            if i < len(parts) - 1:
                reasons[ranked[-1]] = step
        return ranked

    def settle(group: list[Team]) -> list[Team]:
        if len(group) == 1:
            return group
        h2h = head_to_head(group)
        for step, key in ([("head-to-head", h2h)] if h2h else []) + list(steps.items()):
            ranked = split(group, key, step)
            if ranked:
                return ranked
        by_lot = sorted(group, key=lambda team: (lots.get(team, len(teams) + 1), teams.index(team)))
        for team in by_lot[:-1]:
            reasons[team] = "lot"
        return by_lot

    def rating(team: Team) -> float:
        return exact(ratings[team]["rating"])

    ranked: list[Team] = []
    for _, group in groupby(sorted(teams, key=rating, reverse=True), rating):
        ranked += settle(list(group))
    return ranked, reasons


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
