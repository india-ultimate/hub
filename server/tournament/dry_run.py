"""Play a tournament through with made-up scores, to prove the format and the
schedule hold up, and save nothing.

Every game is scored with the same two calls the score API and the agent make,
on a copy of the tournament made inside a transaction that is always rolled back.
The real tournament's rows are only read. The only locks a run takes on real rows
are the key-share locks Postgres puts on the rows the copy links to (its teams, the
event's series and payment account, players named in spirit scores), for the run's
few seconds. Score entry never waits on them, but an edit that locks one of those
rows (a team merge, or a roster change from a ticket) waits for the run to end. One test per
tournament runs at a time, and on Postgres each run gives up rather than wait
behind a real write.
"""

import logging
import random
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import groupby
from time import monotonic
from typing import Any
from uuid import uuid4

from django.core.cache import cache
from django.db import OperationalError, connection, models, transaction
from django.db.models import Q

from server.cache.store import safe
from server.tournament.models import (
    Bracket,
    CrossPool,
    Event,
    Match,
    Pool,
    PositionPool,
    SwissRound,
    Tournament,
    TournamentField,
)
from server.tournament.utils import (
    _check_stages_match_seeding,
    populate_fixtures,
    start_tournament,
    update_match_score_and_results,
)
from server.tournament_agent.domain.validate import DEFAULT_MATCH_MINS, schedule_conflicts

logger = logging.getLogger(__name__)
BREAKS = "Tell the Hub team: this would break during the tournament."


class DryRunRefusedError(ValueError):
    """A test that can't start, in words staff can act on."""


DRY_RUN_FAILED = (
    "The test could not finish. Nothing was saved. Please try again, "
    "and tell the Hub team if it keeps happening."
)
# Games named in a line that covers many.
NAMED = 3
# A test takes well under a minute; a worker killed mid-test frees its lock by then.
LOCK_SECONDS = 120
# Match's link to each stage, and the stage's model.
STAGE_MODELS: dict[str, type[models.Model]] = {
    "pool": Pool,
    "cross_pool": CrossPool,
    "bracket": Bracket,
    "position_pool": PositionPool,
    "swiss_round": SwissRound,
}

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
        "close",
        "Every game 15-14, winner alternates",
        # By the real id: the copy's ids change from test to test on Postgres.
        lambda g, f, r: _win(_REAL.get().get(g.id, g.id) % 2 == 0, 15, 14),
    ),
    Scenario("level", "Pool games end tied 12-12", _level_in_pools),
    Scenario("forfeits", "Better seed wins 15-0", lambda g, f, r: _win(f, 15, 0)),
    *(Scenario(f"random-{n}", f"Random scores, run {n}", _random, seed=n) for n in (1, 2, 3)),
)


def _when(game: Match) -> str:
    if game.time is None:
        return "no time"
    field = f", {game.field.name}" if game.field else ""
    # Match times are wall-clock, stored as UTC: print the digits as they are.
    return f"{game.time:%a %d %b %H:%M}{field}"


def _length(game: Match) -> timedelta:
    return timedelta(minutes=game.duration_mins or DEFAULT_MATCH_MINS)


def _end(game: Match) -> datetime:
    # Only timed games go on a field, so the fallback never applies.
    return (game.time or datetime.min.replace(tzinfo=UTC)) + _length(game)


# The run plays a copy: each copied game's id mapped to the real game's, for names.
_REAL: ContextVar[dict[int, int]] = ContextVar("dry_run_real_ids", default={})  # noqa: B039


def _name(game: Match) -> str:
    return game.name or f"match {_REAL.get().get(game.id, game.id)}"


def _problem(code: str, severity: str, message: str, game: Match | None = None) -> dict[str, Any]:
    return {
        "code": code,
        "severity": severity,
        "message": message,
        "match_id": game.id if game else None,
        "match": _name(game) if game else None,
    }


class _Run:
    def __init__(self, tournament: Tournament, scenario: Scenario, real_id: int = 0) -> None:
        self.tournament = tournament
        self.real_id = real_id or tournament.id  # the tournament this copy was made from
        self.scenario = scenario
        # Seeded on purpose: the same tournament must give the same report.
        self.rng = random.Random(scenario.seed)  # noqa: S311
        self.problems: list[dict[str, Any]] = []
        self.played = 0
        # Games not completed before the test began: only these can still change.
        self.open: set[int] = set()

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
                # A savepoint here, whatever the scorer does inside: on Postgres a
                # database error must not abort the run's transaction, or no report
                # could be built after it. The scorer has its own today; this keeps
                # it true if that changes.
                with transaction.atomic():
                    scored = update_match_score_and_results(game, score_1, score_2)
            except OperationalError:
                raise  # a timeout or deadlock: the database gave up, not the schedule
            except Exception:
                return self.crashed(
                    f"Hub could not score {_name(game)} ({score_1}-{score_2}).",
                    game,
                    any_run=f"Hub could not score {_name(game)}.",
                )
            # False when a real score landed first: this run did not play it.
            if scored:
                self.played += 1
        try:
            populate_fixtures(self.tournament.id)
        except OperationalError:
            raise
        except Exception:
            names = ", ".join(_name(game) for game in games)
            return self.crashed(
                f"Hub could not fill the games after {names}.", ids=tuple(g.id for g in games)
            )
        return True

    def crashed(
        self, message: str, game: Match | None = None, ids: tuple[int, ...] = (), any_run: str = ""
    ) -> bool:
        """Call from an except block: logs the traceback, reports it in plain words.
        `ids`: the games a fill crash came after, so crashes after other games stay apart.
        `any_run`: the message without this run's score, for the line merged across runs."""
        logger.exception(
            "Dry run %s of tournament %s: %s", self.scenario.name, self.real_id, message
        )
        problem = _problem("crashed", "error", f"{message} {BREAKS}", game)
        if any_run:
            problem["any_run"] = f"{any_run} {BREAKS}"
        self.problems.append(problem | {"match_ids": list(ids)} if ids else problem)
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
        """Play held games whose teams have turned up, with no clock: only for
        games with no time. False if scoring broke."""
        while playable := self.ready(held):
            for game in playable:
                held.remove(game.id)
            if not self.play(playable):
                return False
        return True

    def end_games(
        self, on_field: dict[int, datetime], held: list[int], by: datetime | None
    ) -> bool:
        """Score the games on field that end by `by` (all if None), in end order.
        A held game whose teams turn up goes on field then, for a full game.
        False if scoring broke."""
        while on_field and (by is None or min(on_field.values()) <= by):
            moment = min(on_field.values())
            ids = [gid for gid, end in on_field.items() if end == moment]
            for gid in ids:
                del on_field[gid]
            playing = self.ready(ids)
            # A game that lost a team while on field is held, not silently dropped.
            played = {game.id for game in playing}
            held.extend(gid for gid in ids if gid not in played)
            if not self.play(playing):
                return False
            for game in self.ready(held):
                held.remove(game.id)
                on_field[game.id] = moment + _length(game)
        return True

    def run(self) -> dict[str, Any]:
        if self.tournament.status != Tournament.Status.LIVE:
            start_tournament(self.tournament)
        games = list(
            Match.objects.filter(tournament=self.tournament)
            .exclude(status=Match.Status.COMPLETED)
            .select_related("field")
        )
        self.open = {g.id for g in games}
        # shortcut: start times are read once, though filling a Swiss round can swap
        # its games' times. A round gets its teams all at once and what it feeds waits
        # for the whole round, and ends are read fresh, so only which of the round's
        # games is named late can differ. Re-read times per fill if that matters.
        timed = sorted((g for g in games if g.time), key=lambda g: (g.time, g.id))
        untimed = [g for g in games if not g.time]
        fieldless = [g for g in timed if not g.field_id]
        if len(fieldless) == 1:
            game = fieldless[0]
            self.problems.append(
                _problem(
                    "no_field",
                    "warning",
                    f"{_name(game)} ({_when(game)}) has no field yet, "
                    "so Hub cannot check it for clashes or short rests.",
                    game,
                )
            )
        elif fieldless:
            # One line, so a schedule with no fields yet can't crowd out the errors.
            names = ", ".join(_name(g) for g in fieldless[:NAMED])
            more = f" and {len(fieldless) - NAMED} more" if len(fieldless) > NAMED else ""
            self.problems.append(
                _problem(
                    "no_field",
                    "warning",
                    f"{len(fieldless)} games have a time but no field yet ({names}{more}), "
                    "so Hub cannot check them for clashes or short rests.",
                )
                | {"match_ids": [g.id for g in fieldless]}
            )
        held: list[int] = []
        # Games due before their teams are known; reported at the end, as one line.
        late: dict[int, dict[str, Any]] = {}
        # Games that started with both teams, by when they end: Hub can only fill
        # the next games once a game is over, not when it starts.
        on_field: dict[int, datetime] = {}
        broke = False

        def start(g: Match) -> datetime | None:
            return g.time

        for time, slot in groupby(timed, key=start):
            if not self.end_games(on_field, held, by=time):
                broke = True
                break
            ids = [g.id for g in slot]
            ready = {g.id for g in self.ready(ids)}
            for game in (
                Match.objects.filter(id__in=ids)
                .exclude(status=Match.Status.COMPLETED)
                .select_related("field")
                .order_by("id")
            ):
                if game.id in ready:
                    on_field[game.id] = _end(game)
                    continue
                why = (
                    "has only one team"
                    if game.status == Match.Status.SCHEDULED
                    else "the games that decide its teams are not over yet"
                )
                late[game.id] = _problem(
                    "teams_not_known",
                    "error",
                    f"{_name(game)} ({_when(game)}) is due to start but {why}.",
                    game,
                )
                held.append(game.id)

        if not broke:
            broke = not self.end_games(on_field, held, by=None)

        if not broke:
            for game in untimed:
                self.problems.append(
                    _problem("no_time", "warning", f"{_name(game)} has no time yet.", game)
                )
            held.extend(g.id for g in untimed)
            broke = not self.catch_up(held)

        never = [] if broke else list(Match.objects.filter(id__in=held).order_by("time", "id"))
        # A game that never fills gets that line only: "not over yet" would be wrong.
        unfilled = {game.id for game in never}
        self.problems.extend(p for gid, p in late.items() if gid not in unfilled)
        for game in never:
            why = (
                "has only one team"
                if game.status == Match.Status.SCHEDULED
                else "never gets its teams"
            )
            self.problems.append(
                _problem(
                    "never_filled", "error", f"{_name(game)} {why}, so it cannot be played.", game
                )
            )
        left = (
            Match.objects.filter(id__in=[g.id for g in games])
            .exclude(status=Match.Status.COMPLETED)
            .count()
        )
        return self.finish(games_left=left, broke=broke)

    def finish(self, games_left: int, broke: bool) -> dict[str, Any]:
        tournament = self.tournament
        tournament.refresh_from_db()
        team_ids = set(tournament.teams.values_list("id", flat=True))
        placed = {int(team) for team in tournament.current_seeding.values()} & team_ids
        # After a crash the end state says nothing about the format: skip these.
        if games_left == 0 and not broke:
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
        by_id = Match.objects.filter(tournament=tournament).select_related("field").in_bulk()

        def both(ids: list[int]) -> str:
            # Names repeat, so say when and where each game is.
            game_a, game_b = by_id[ids[0]], by_id[ids[1]]
            return f"{_name(game_a)} ({_when(game_a)}) and {_name(game_b)} ({_when(game_b)})"

        for clash in conflicts["team_overlaps"]:
            if not self.open & set(clash["match_ids"]):
                continue  # both already played on a live event
            games = both(clash["match_ids"])
            self.problems.append(
                _problem(
                    "double_booked", "error", f"{clash['subject']} plays {games}, which overlap."
                )
                | {
                    "matches": [_name(by_id[i]) for i in clash["match_ids"]],
                    "match_ids": clash["match_ids"],
                    "team": clash["subject"],
                    "any_team": f"A team plays {games}, which overlap.",
                }
            )
        for rest in conflicts["rest_violations"]:
            if not self.open & set(rest["match_ids"]):
                continue
            games = both(rest["match_ids"])
            self.problems.append(
                _problem(
                    "short_rest",
                    "warning",
                    f"{rest['team']} gets {rest['gap_mins']} minutes between {games}.",
                )
                | {
                    "matches": [_name(by_id[i]) for i in rest["match_ids"]],
                    "match_ids": rest["match_ids"],
                    "team": rest["team"],
                    "any_team": f"A team gets {rest['gap_mins']} minutes between {games}.",
                }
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
    """Each distinct problem once, with how many scenarios hit it.

    A clash or short rest is a fact of the schedule: keyed on its pair of games and
    worded for any team, listing the teams it hit across runs. A crash names its runs.
    """
    seen: dict[tuple[Any, ...], dict[str, Any]] = {}
    hit_by: dict[tuple[Any, ...], dict[str, str]] = {}
    teams: dict[tuple[Any, ...], set[str]] = {}
    for scenario in scenarios:
        for problem in scenario["problems"]:
            key = (problem["code"], problem["match_id"], tuple(problem.get("match_ids", ())))
            seen.setdefault(key, problem)
            hit_by.setdefault(key, {})[scenario["name"]] = scenario["label"]
            if "team" in problem:
                teams.setdefault(key, set()).add(problem["team"])
    merged = []
    for key, problem in seen.items():
        line = {k: v for k, v in problem.items() if k not in ("team", "any_team", "any_run")}
        if key in teams:
            line["message"] = f"{problem['any_team']} Teams hit: {', '.join(sorted(teams[key]))}."
        if problem["code"] == "crashed":
            # Runs score a game differently, so the merged line gives no score.
            message = problem.get("any_run", problem["message"])
            runs = hit_by[key].values()
            named = f"all {len(runs)}" if len(runs) == len(scenarios) else "; ".join(runs)
            line["message"] = f"{message} Runs: {named}."
        merged.append(line | {"scenarios": len(hit_by[key])})
    rank = {"error": 0, "warning": 1}
    return sorted(merged, key=lambda p: rank[p["severity"]])


def _clone(row: models.Model, **changes: Any) -> Any:
    """Save a copy of a row with every field the same but these, and return it."""
    row.pk = None
    row._state.adding = True
    for name, value in changes.items():
        setattr(row, name, value)
    row.save()
    return row


def _copy(tournament: Tournament) -> tuple[Tournament, dict[int, int]]:
    """A copy of the tournament to play: its event, fields, stages and games, with the
    same teams. Returns it and each copied game's id mapped to the real game's.

    Every field is copied as it is, so a field added later comes along by itself.
    """
    event = _clone(Event.objects.get(pk=tournament.event_id), ultimate_central_id=None)
    copy = _clone(Tournament.objects.get(pk=tournament.pk), event=event)
    # Straight into the link table: adding teams the usual way reseeds the copy.
    links = Tournament.teams.through
    links.objects.bulk_create(
        links(tournament_id=copy.pk, team_id=team_id)
        for team_id in tournament.teams.values_list("id", flat=True)
    )
    field_ids = {
        field.pk: _clone(field, tournament=copy).pk
        for field in list(TournamentField.objects.filter(tournament=tournament))
    }
    stage_ids: dict[str, dict[int, int]] = {}
    for link, model in STAGE_MODELS.items():
        stage_ids[link] = {
            stage.pk: _clone(stage, tournament=copy).pk
            for stage in list(model._default_manager.filter(tournament=tournament))
        }
    # Saving a stage rewrites a managed Format table in the rules; keep them as they are.
    Tournament.objects.filter(pk=copy.pk).update(rules=tournament.rules)
    copy.refresh_from_db()

    games = list(Match.objects.filter(tournament=tournament).order_by("id"))
    copies = []
    for game in games:
        fields = {
            f.attname: getattr(game, f.attname)
            for f in Match._meta.concrete_fields
            if not f.primary_key
        }
        fields["tournament_id"] = copy.pk
        fields["field_id"] = field_ids.get(game.field_id) if game.field_id else None
        for link in STAGE_MODELS:
            fields[f"{link}_id"] = stage_ids[link].get(getattr(game, f"{link}_id"))
        # A one-to-one row (a spirit or suggested score) can't be shared: copy it too.
        for f in Match._meta.concrete_fields:
            if f.one_to_one and getattr(game, f.attname) is not None:
                fields[f.attname] = _clone(getattr(game, f.name)).pk
        copies.append(Match(**fields))
    Match.objects.bulk_create(copies)
    return copy, {new.pk: old.pk for new, old in zip(copies, games, strict=True)}


def _real_ids(problem: dict[str, Any], real: dict[int, int]) -> dict[str, Any]:
    """The problem as it applies to the real games, not the copy."""
    problem["match_id"] = real.get(problem["match_id"], problem["match_id"])
    if "match_ids" in problem:
        problem["match_ids"] = [real.get(i, i) for i in problem["match_ids"]]
    return problem


def _guards(outermost: bool) -> list[str]:
    """What each run sets on Postgres, so it gives up rather than hold up a real write."""
    limits = ["SET LOCAL lock_timeout = '2s'", "SET LOCAL statement_timeout = '30s'"]
    # One snapshot, so a score entered mid-copy cannot leave half a copy behind it.
    # SET TRANSACTION must be a transaction's first statement, so not in a savepoint.
    return ["SET TRANSACTION ISOLATION LEVEL REPEATABLE READ", *limits] if outermost else limits


def dry_run(tournament: Tournament) -> dict[str, Any]:
    if tournament.status == Tournament.Status.COMPLETED:
        raise DryRunRefusedError("This tournament is over, so there is nothing left to play.")
    games = Match.objects.filter(tournament=tournament)
    if not games.exists():
        raise DryRunRefusedError("Nothing to play yet: add stages and games first.")
    # start_tournament refuses these too, but its words are about starting for real.
    scored = Q(status=Match.Status.COMPLETED) | Q(score_team_1__gt=0) | Q(score_team_2__gt=0)
    if tournament.status != Tournament.Status.LIVE:
        if games.filter(scored).exists():
            raise DryRunRefusedError(
                "Some games already have scores, but the tournament hasn't started, so Hub "
                "can't play it from the start. Clear those scores, then run the test."
            )
        try:
            _check_stages_match_seeding(tournament)
        except ValueError as error:  # a stage to fix, in start's words
            message = str(error).replace("then start.", "then run the test.")
            raise DryRunRefusedError(message) from error
    notes = []
    if tournament.status == Tournament.Status.LIVE:
        notes.append(
            "The tournament is live, so only the games left were played. A score "
            "entered while the test runs is in the later runs only."
        )
    key = f"dry-run:{tournament.id}"
    mine = uuid4().hex  # so a test that outlives its lock can't free the next one's
    if not safe(lambda: cache.add(key, mine, LOCK_SECONDS), True):
        raise DryRunRefusedError(
            "A test of this tournament is already running. Try again in a couple of minutes."
        )
    started = monotonic()
    scenarios = []
    try:
        for scenario in SCENARIOS:
            outermost = not connection.in_atomic_block
            with transaction.atomic():
                if connection.vendor == "postgresql":
                    with connection.cursor() as cursor:
                        for sql in _guards(outermost):
                            cursor.execute(sql)
                copy, real = _copy(tournament)
                token = _REAL.set(real)
                try:
                    result = _Run(copy, scenario, tournament.id).run()
                finally:
                    _REAL.reset(token)
                transaction.set_rollback(True)
            result["problems"] = [_real_ids(p, real) for p in result["problems"]]
            scenarios.append(result)
    finally:
        try:  # not safe(): it skips every call while the cache is paused
            if cache.get(key) == mine:
                cache.delete(key)
        except Exception:
            logger.warning("Could not free the dry-run lock %s", key, exc_info=True)
    logger.info(
        "Dry run of tournament %s: %s runs in %.1fs",
        tournament.id,
        len(SCENARIOS),
        monotonic() - started,
    )
    summary = _summary(scenarios)
    # The merged-line wording is internal: drop it from each run's own list.
    for s in scenarios:
        s["problems"] = [
            {k: v for k, v in p.items() if k not in ("any_team", "any_run")} for p in s["problems"]
        ]
    return {
        "ok": all(s["ok"] for s in scenarios),
        "notes": notes,
        "scenarios": scenarios,
        "summary": summary,
    }
