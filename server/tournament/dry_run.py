"""Play a tournament through with made-up scores, to prove the format and the
schedule hold up, and save nothing.

Every game is scored with the same two calls the score API and the agent make,
inside a transaction that is always rolled back.
"""

import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from itertools import groupby
from typing import Any

from django.db import transaction

from server.tournament.models import Match, Tournament
from server.tournament.utils import (
    populate_fixtures,
    start_tournament,
    update_match_score_and_results,
)
from server.tournament_agent.domain.validate import schedule_conflicts

# (game, is team 1 the better seed?, the scenario's own random source) -> scores
Scorer = Callable[[Match, bool, random.Random], tuple[int, int]]


def _win(team_1_wins: bool, winner: int, loser: int) -> tuple[int, int]:
    return (winner, loser) if team_1_wins else (loser, winner)


def _level_in_pools(game: Match, favourite_1: bool, _rng: random.Random) -> tuple[int, int]:
    if game.pool_id or game.position_pool_id or game.swiss_round_id:
        return 12, 12
    return _win(favourite_1, 15, 13)


def _random(game: Match, _favourite_1: bool, rng: random.Random) -> tuple[int, int]:
    return _win(rng.choice((True, False)), 15, rng.randint(5, 14))


@dataclass(frozen=True)
class Scenario:
    name: str
    label: str
    score: Scorer
    seed: int = 0


SCENARIOS = (
    Scenario("favourites", "Better seed wins 15-10", lambda g, f, r: _win(f, 15, 10)),
    Scenario("upsets", "Worse seed wins 15-10", lambda g, f, r: _win(not f, 15, 10)),
    Scenario(
        "close", "Every game 15-14, winner alternates", lambda g, f, r: _win(g.id % 2 == 0, 15, 14)
    ),
    Scenario("level", "Pool games end level 12-12", _level_in_pools),
    Scenario("forfeits", "Better seed wins 15-0", lambda g, f, r: _win(f, 15, 0)),
    *(Scenario(f"random-{n}", f"Random scores, run {n}", _random, seed=n) for n in (1, 2, 3)),
)


def _when(game: Match) -> str:
    if game.time is None:
        return "with no time"
    field = f", {game.field.name}" if game.field else ""
    # Match times are wall-clock, stored as UTC: print the digits as they are.
    return f"at {game.time:%H:%M} on {game.time:%a %d %b}{field}"


def _problem(code: str, severity: str, message: str, game: Match | None = None) -> dict[str, Any]:
    return {
        "code": code,
        "severity": severity,
        "message": message,
        "match_id": game.id if game else None,
        "match": (game.name or f"match {game.id}") if game else None,
    }


class _Run:
    def __init__(self, tournament: Tournament, scenario: Scenario) -> None:
        self.tournament = tournament
        self.scenario = scenario
        # Seeded on purpose: the same tournament must give the same report.
        self.rng = random.Random(scenario.seed)  # noqa: S311
        self.problems: list[dict[str, Any]] = []
        self.played = 0

    def seed_of(self) -> dict[int, int]:
        self.tournament.refresh_from_db(fields=["current_seeding"])
        return {int(team): int(seed) for seed, team in self.tournament.current_seeding.items()}

    def play(self, games: list[Match]) -> bool:
        """Score games that share a start, then fill what they feed.

        Fixtures are filled once per batch, not per game: games at one start cannot
        feed each other, and filling is most of the cost of a run.
        False when scoring raised: the run cannot go on from a half-scored game.
        """
        seeds = self.seed_of()
        for game in games:
            favourite_1 = seeds.get(game.team_1_id or 0, 999) <= seeds.get(game.team_2_id or 0, 999)
            score_1, score_2 = self.scenario.score(game, favourite_1, self.rng)
            try:
                update_match_score_and_results(game, score_1, score_2)
            except Exception as error:
                return self.crashed(
                    f"Scoring {game.name} {score_1}-{score_2} failed: {error}", game
                )
            self.played += 1
        try:
            populate_fixtures(self.tournament.id)
        except Exception as error:
            return self.crashed(f"Filling the next games failed: {error}")
        return True

    def crashed(self, message: str, game: Match | None = None) -> bool:
        self.problems.append(_problem("crashed", "error", message, game))
        return False

    def ready(self, ids: list[int]) -> list[Match]:
        return list(
            Match.objects.filter(id__in=ids, status=Match.Status.SCHEDULED)
            .exclude(team_1=None)
            .exclude(team_2=None)
            .select_related("field")
            .order_by("time", "id")
        )

    def catch_up(self, held: list[int]) -> bool:
        """Play held games whose teams have turned up. False if scoring broke."""
        while playable := self.ready(held):
            for game in playable:
                held.remove(game.id)
            if not self.play(playable):
                return False
        return True

    def run(self) -> dict[str, Any]:
        if self.tournament.status != Tournament.Status.LIVE:
            start_tournament(self.tournament)
        games = list(
            Match.objects.filter(tournament=self.tournament)
            .exclude(status=Match.Status.COMPLETED)
            .select_related("field")
        )
        timed = sorted((g for g in games if g.time), key=lambda g: (g.time, g.id))
        untimed = [g for g in games if not g.time]
        held: list[int] = []
        broke = False

        def start(g: Match) -> datetime | None:
            return g.time

        for _time, slot in groupby(timed, key=start):
            ids = [g.id for g in slot]
            ready = {g.id for g in self.ready(ids)}
            for game in Match.objects.filter(id__in=ids).select_related("field").order_by("id"):
                if game.status == Match.Status.YET_TO_FIX and game.id not in ready:
                    self.problems.append(
                        _problem(
                            "teams_not_known",
                            "error",
                            f"{game.name} is due {_when(game)} but its teams are not known yet.",
                            game,
                        )
                    )
                    held.append(game.id)
            held.extend(ready)
            if not self.catch_up(held):
                broke = True
                break

        if not broke:
            for game in untimed:
                self.problems.append(
                    _problem("no_time", "warning", f"{game.name} has no time or field.", game)
                )
            held.extend(g.id for g in untimed)
            broke = not self.catch_up(held)

        if not broke:
            for game in Match.objects.filter(id__in=held).order_by("time", "id"):
                self.problems.append(
                    _problem(
                        "never_filled",
                        "error",
                        f"{game.name} never gets its teams, so it cannot be played.",
                        game,
                    )
                )
        return self.finish(games_left=len(held))

    def finish(self, games_left: int) -> dict[str, Any]:
        tournament = self.tournament
        tournament.refresh_from_db()
        team_ids = set(tournament.teams.values_list("id", flat=True))
        placed = {int(team) for team in tournament.current_seeding.values()} & team_ids
        if games_left == 0:
            if tournament.status != Tournament.Status.COMPLETED:
                self.problems.append(
                    _problem(
                        "not_completed",
                        "error",
                        "Every game was played but the tournament did not finish.",
                    )
                )
            if placed != team_ids or len(tournament.current_seeding) != len(team_ids):
                self.problems.append(
                    _problem(
                        "not_placed",
                        "error",
                        f"Only {len(placed)} of {len(team_ids)} teams have one final place each.",
                    )
                )

        # Every game now has real teams, so this finds the clashes that only happen
        # when these teams win.
        conflicts = schedule_conflicts(tournament)
        for clash in conflicts["team_overlaps"]:
            self.problems.append(
                _problem(
                    "double_booked",
                    "error",
                    f"{clash['subject']} plays {clash['matches'][0]} and {clash['matches'][1]} at once.",
                )
                | {"matches": clash["matches"]}
            )
        for rest in conflicts["rest_violations"]:
            self.problems.append(
                _problem(
                    "short_rest",
                    "warning",
                    f"{rest['team']} gets {rest['gap_mins']} minutes between "
                    f"{rest['matches'][0]} and {rest['matches'][1]}.",
                )
                | {"matches": rest["matches"]}
            )
        return {
            "name": self.scenario.name,
            "label": self.scenario.label,
            "ok": not any(p["severity"] == "error" for p in self.problems),
            "games_played": self.played,
            "games_left": games_left,
            "placed": len(placed) if games_left == 0 else 0,
            "problems": self.problems,
        }


def _summary(scenarios: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each distinct problem once, with how many scenarios hit it."""
    seen: dict[tuple[Any, ...], dict[str, Any]] = {}
    for scenario in scenarios:
        for problem in scenario["problems"]:
            key = (problem["code"], problem["match_id"], tuple(problem.get("matches", ())))
            if key in seen:
                seen[key]["scenarios"] += 1
            else:
                seen[key] = {**problem, "scenarios": 1}
    rank = {"error": 0, "warning": 1}
    return sorted(seen.values(), key=lambda p: rank[p["severity"]])


def dry_run(tournament: Tournament) -> dict[str, Any]:
    if tournament.status == Tournament.Status.COMPLETED:
        raise ValueError("This tournament is over, so there is nothing left to play.")
    notes = []
    if tournament.status == Tournament.Status.LIVE:
        notes.append(
            "The tournament is live: only the games left were played, and scores "
            "entered during the run waited for it to finish."
        )
    scenarios = []
    for scenario in SCENARIOS:
        with transaction.atomic():
            scenarios.append(_Run(Tournament.objects.get(pk=tournament.pk), scenario).run())
            transaction.set_rollback(True)
    return {
        "ok": all(s["ok"] for s in scenarios),
        "notes": notes,
        "scenarios": scenarios,
        "summary": _summary(scenarios),
    }
