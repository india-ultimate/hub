import contextlib
import datetime
import logging
import math
import os
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from typing import Any, cast

from django.db import IntegrityError, transaction
from django.db.models import Max, Q, QuerySet
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from server.core.models import Player, Team, UCPerson, User
from server.registration.windows import rostering_open
from server.series.models import Role, SeriesRegistration, is_playing_role
from server.subscription import eligibility
from server.swiss.pairing import draw_order, pair_teams, select_bye
from server.swiss.ranking import SwissGame, draw_lots, opponent_strength, rank_teams
from server.tournament.models import Event
from server.tournament.power_rating import (
    connected_groups,
    power_ratings,
    rank_by_power,
    round_half_up,
)
from server.types import message_response, validation_error_dict
from server.utils import ordinal_suffix

from .models import (
    Bracket,
    CrossPool,
    Match,
    Pool,
    PositionPool,
    Registration,
    SpiritScore,
    SwissRound,
    Tournament,
    TournamentField,
    UCRegistration,
)
from .schema import SpiritScoreUpdateSchema

logger = logging.getLogger(__name__)

ROLES_ELIGIBLE_TO_SUBMIT_SCORES = [
    "admin",
    "captain",
    "spirit captain",
    "coach",
    "assistant coach",
    "manager",
]
PLAYER_ROLE = "player"


# Exported Functions ####################


def update_tournament_seeding(
    tournament: Tournament, seeding: dict[int, int]
) -> tuple[bool, message_response | None]:
    """Validate and apply a new tournament seeding before the tournament starts.

    Pools and Swiss groups snapshot seed -> team_id (and per-team results) at
    creation time. Re-syncing those snapshots here lets staff re-seed freely
    at any point before the tournament starts, without having to delete and
    recreate the whole structure. Matches only hold placeholder seeds until
    the tournament starts, so they need no update.
    """
    if tournament.status in (Tournament.Status.LIVE, Tournament.Status.COMPLETED):
        return False, {
            "message": "Cannot update seeding after the tournament has started. "
            "Match results drive the current seeding once the tournament is live."
        }

    valid_seeds_and_teams, errors = validate_seeds_and_teams(tournament, seeding)
    if not valid_seeds_and_teams:
        message = "Cannot update standings, due to following errors: \n"
        message += "\n".join(f"{key}: {value}" for key, value in errors.items())
        return False, {"message": message}

    stages: list[Pool | SwissRound] = [
        *Pool.objects.filter(tournament=tournament),
        *SwissRound.objects.filter(tournament=tournament),
    ]
    used_seeds = {int(seed) for stage in stages for seed in stage.initial_seeding}
    unknown_seeds = used_seeds - set(map(int, seeding))
    if unknown_seeds:
        return False, {
            "message": f"A pool or Swiss group uses seed {max(unknown_seeds)}, but the "
            f"tournament has {len(seeding)} teams. Edit or delete it, then try again."
        }

    with transaction.atomic():
        tournament.initial_seeding = dict(sorted(seeding.items()))
        tournament.current_seeding = dict(sorted(seeding.items()))
        tournament.save()

        seed_to_team = {int(seed): team_id for seed, team_id in seeding.items()}

        for pool in Pool.objects.filter(tournament=tournament):
            new_seeding: dict[int, int] = {}
            new_results: dict[int, dict[str, int]] = {}
            for i, seed in enumerate(sorted(map(int, pool.initial_seeding.keys()))):
                team_id = seed_to_team[seed]
                new_seeding[seed] = team_id
                new_results[team_id] = {
                    "rank": i + 1,
                    "wins": 0,
                    "losses": 0,
                    "draws": 0,
                    "GF": 0,
                    "GA": 0,
                }
            pool.initial_seeding = new_seeding
            pool.results = new_results
            # A power pool's lots belong to teams: a team new to the pool needs one.
            if pool.ranking == Pool.Ranking.POWER and set(pool.lots) != set(
                map(str, new_seeding.values())
            ):
                pool.lots = _drawn_lots(new_seeding.values())
            pool.save()

        for swiss_round in SwissRound.objects.filter(tournament=tournament):
            new_swiss_seeding: dict[int, int] = {}
            new_swiss_results: dict[str, dict[str, int]] = {}
            for i, seed in enumerate(sorted(map(int, swiss_round.initial_seeding.keys()))):
                team_id = seed_to_team[seed]
                new_swiss_seeding[seed] = team_id
                new_swiss_results[str(team_id)] = {
                    "rank": i + 1,
                    "wins": 0,
                    "losses": 0,
                    "draws": 0,
                    "GF": 0,
                    "GA": 0,
                    "opp_strength": 0,
                }
            swiss_round.initial_seeding = new_swiss_seeding
            swiss_round.results = new_swiss_results
            if set(swiss_round.lots) != set(new_swiss_results):
                swiss_round.lots = _drawn_lots(new_swiss_results)
            swiss_round.save()

    return True, None


def a_to_z(teams: Iterable[Team]) -> list[int]:
    """Team ids A-Z the way the browser's localeCompare orders them.

    Accents sort with their letter and, for names that differ only in case, lower
    case comes first. shortcut: letters like Ø still sort apart; use ICU if that bites.
    """

    def key(team: Team) -> tuple[str, str, int]:
        bare = "".join(
            ch for ch in unicodedata.normalize("NFKD", team.name) if not unicodedata.combining(ch)
        )
        return bare.casefold(), team.name.swapcase(), team.id

    return [team.id for team in sorted(teams, key=key)]


def draw_tournament_seeding(tournament: Tournament) -> tuple[bool, message_response | None]:
    order = draw_order(tournament.teams.values_list("id", flat=True))
    seeding = dict(enumerate(order, start=1))
    return update_tournament_seeding(tournament, seeding)


def _order_covering_teams(tournament: Tournament) -> dict[int, int] | None:
    """The saved order, renumbered from 1, with any missing team drawn in at the end;
    a draw if it has none; None if there are no teams."""
    current = set(tournament.teams.values_list("id", flat=True))
    seeding = tournament.initial_seeding or {}
    try:
        saved = [int(seeding[s]) for s in sorted(seeding, key=int)]
    except (TypeError, ValueError, KeyError, IndexError, AttributeError):
        saved = []  # The admin form can save anything: draw, as before.
    # dict.fromkeys: a team saved twice (possible from the admin form) keeps its first seed.
    kept = list(dict.fromkeys(t for t in saved if t in current))
    order = dict(enumerate(kept + draw_order(sorted(current - set(kept))), start=1))
    # Saved even when unchanged: it also brings pools and Swiss rounds up to date.
    return order if current else None


def set_tournament_seeded(
    tournament: Tournament, seeded: bool
) -> tuple[bool, message_response | None]:
    if tournament.status in (Tournament.Status.LIVE, Tournament.Status.COMPLETED):
        return False, {"message": "Cannot change seeding after the tournament has started."}

    with transaction.atomic():
        locked = Tournament.objects.select_for_update().get(pk=tournament.pk)
        if locked.status in (Tournament.Status.LIVE, Tournament.Status.COMPLETED):
            return False, {"message": "Cannot change seeding after the tournament has started."}
        was_seeded = locked.seeded
        tournament.seeded = seeded
        tournament.save(update_fields=["seeded"])
        # Unseeded keeps the director's order; only teams it misses are placed.
        order = _order_covering_teams(locked) if was_seeded and not seeded else None
        if order:
            ok, error = update_tournament_seeding(tournament, order)
            if not ok:
                transaction.set_rollback(True)
                tournament.seeded = was_seeded
                return False, error
    return True, None


def create_pool_matches(
    tournament: Tournament, pool: Pool, fixtures: list[tuple[int, int]] | None = None
) -> None:
    """Everyone plays everyone, unless `fixtures` lists the games as seed pairs."""
    pool_seeding_list = list(map(int, pool.initial_seeding.keys()))
    # Names count teams within the pool ("A1 vs A2"), which the schedule CSV relies on.
    position = {seed: i for i, seed in enumerate(pool_seeding_list, start=1)}
    pairs = fixtures or [
        (seed_x, seed_y)
        for i, seed_x in enumerate(pool_seeding_list)
        for seed_y in pool_seeding_list[i + 1 :]
    ]

    for seed_x, seed_y in map(sorted, pairs):  # low seed first, as a round robin names them
        match = Match(
            name=f"{pool.name}{position[seed_x]} vs {pool.name}{position[seed_y]}",
            tournament=tournament,
            pool=pool,
            sequence_number=1,
            placeholder_seed_1=seed_x,
            placeholder_seed_2=seed_y,
        )

        match.save()


def check_fixtures(seeding: list[int], fixtures: list[tuple[int, int]], ranking: str) -> None:
    seeds = set(seeding)
    seen: set[tuple[int, int]] = set()
    for seed_1, seed_2 in fixtures:
        for seed in (seed_1, seed_2):
            if seed not in seeds:
                raise ValueError(f"Fixture {seed_1} vs {seed_2}: seed {seed} is not in the pool")
        if seed_1 == seed_2:
            raise ValueError(f"Fixture {seed_1} vs {seed_2}: a team plays itself")
        pair = (min(seed_1, seed_2), max(seed_1, seed_2))
        if pair in seen:
            raise ValueError(f"Fixture {pair[0]} vs {pair[1]} is listed twice")
        seen.add(pair)

    playing = {seed for pair in seen for seed in pair}
    idle = sorted(seeds - playing)
    if len(idle) == 1:
        raise ValueError(f"Seed {idle[0]} has no games, but every team needs one")
    if idle:
        listed = f"{', '.join(map(str, idle[:-1]))} and {idle[-1]}"
        raise ValueError(f"Seeds {listed} have no games, but every team needs one")

    groups = connected_groups(sorted(seeds), seen)
    if ranking == Pool.Ranking.POWER and len(groups) > 1:
        listed = "; ".join(", ".join(map(str, sorted(group))) for group in groups)
        raise ValueError(
            f"These fixtures split the teams into {len(groups)} groups that never meet, "
            f"directly or through common opponents, so their Power Ratings can't be "
            f"compared: {listed}"
        )


def create_bracket_matches(tournament: Tournament, bracket: Bracket) -> None:
    seeds = sorted(map(int, bracket.initial_seeding.keys()))
    start, end = seeds[0], seeds[-1]
    if ((end - start) + 1) % 2 == 0:
        create_bracket_sequence_matches(tournament, bracket, start, end, 1)


def create_position_pool_matches(tournament: Tournament, position_pool: PositionPool) -> None:
    position_pool_seeding_list = list(map(int, position_pool.initial_seeding.keys()))

    for i, seed_x in enumerate(position_pool_seeding_list):
        for j, seed_y in enumerate(position_pool_seeding_list[i + 1 :], i + 1):
            match = Match(
                name=f"{position_pool.name}{i + 1} vs {position_pool.name}{j + 1}",
                tournament=tournament,
                position_pool=position_pool,
                sequence_number=1,
                placeholder_seed_1=seed_x,
                placeholder_seed_2=seed_y,
            )

            match.save()


# Stage builders ####################
#
# Single source of truth for creating a stage and its matches. Both the staff API
# and the tournament agent's proposal apply path call these, so the two can never
# drift apart on seeding shape, results shape or validation. They raise ValueError
# with a staff-readable message; callers translate that to their own error type.


def _validation_message(prefix: str, errors: validation_error_dict) -> str:
    details = "\n".join(f"{key}: {value}" for key, value in errors.items())
    return f"{prefix}, due to following errors: \n{details}"


def _team_id_for_seed(tournament: Tournament, seed: int) -> int:
    # Seeds come back from the database as strings, but the m2m signal that rebuilds
    # seeding leaves int keys on the in-memory instance, so accept either.
    seeding = tournament.initial_seeding or {}
    team_id = seeding.get(str(seed), seeding.get(seed))
    if team_id is None:
        raise ValueError(f"Seed {seed} is not in the tournament seeding")
    return int(team_id)


def _seeded_results(
    tournament: Tournament, seeding: list[int], *, with_opp_strength: bool = False
) -> tuple[dict[int, int], dict[str, dict[str, int]]]:
    """Build (seed -> team_id, team_id -> zeroed standings row) in seeding order."""
    duplicates = sorted({seed for seed in seeding if seeding.count(seed) > 1})
    if duplicates:
        # Both dicts below are keyed, so a repeated seed would quietly overwrite
        # its own entry: the stage would come out a team short with ranks that
        # skip a number, and nothing downstream would flag it.
        raise ValueError(
            f"Seeding lists each seed once; {', '.join(str(s) for s in duplicates)} "
            f"{'is' if len(duplicates) == 1 else 'are'} repeated"
        )

    stage_seeding: dict[int, int] = {}
    results: dict[str, dict[str, int]] = {}
    for rank, seed in enumerate(seeding, start=1):
        team_id = _team_id_for_seed(tournament, seed)
        stage_seeding[seed] = team_id
        results[str(team_id)] = {
            "rank": rank,
            "wins": 0,
            "losses": 0,
            "draws": 0,
            "GF": 0,  # Goals For
            "GA": 0,  # Goals Against
            **({"opp_strength": 0} if with_opp_strength else {}),
        }
    return dict(sorted(stage_seeding.items())), results


def build_pool(
    tournament: Tournament,
    *,
    name: str,
    sequence_number: int,
    seeding: list[int],
    ranking: str = Pool.Ranking.WINS,
    fixtures: list[tuple[int, int]] | None = None,
) -> Pool:
    valid, errors = validate_new_pool(tournament=tournament, new_pool=set(seeding))
    if not valid:
        raise ValueError(_validation_message("Cannot create pools", errors))
    if fixtures:
        check_fixtures(seeding, fixtures, ranking)

    pool_seeding, results = _seeded_results(tournament, seeding)
    pool = Pool.objects.create(
        tournament=tournament,
        name=name,
        sequence_number=sequence_number,
        ranking=ranking,
        initial_seeding=pool_seeding,
        results=results,
        lots=_drawn_lots(pool_seeding.values()) if ranking == Pool.Ranking.POWER else {},
    )
    create_pool_matches(tournament, pool, fixtures)
    return pool


def build_swiss_round(
    tournament: Tournament,
    *,
    name: str,
    sequence_number: int,
    seeding: list[int],
    num_rounds: int,
) -> SwissRound:
    min_swiss_teams = 2
    if len(seeding) < min_swiss_teams:
        raise ValueError("Need at least 2 teams for a swiss group")
    if num_rounds < 1:
        raise ValueError("Number of rounds must be at least 1")

    valid, errors = validate_new_pool(tournament=tournament, new_pool=set(seeding))
    if not valid:
        raise ValueError(_validation_message("Cannot create swiss group", errors))

    swiss_seeding, results = _seeded_results(tournament, seeding, with_opp_strength=True)
    swiss_round = SwissRound.objects.create(
        tournament=tournament,
        name=name,
        sequence_number=sequence_number,
        num_rounds=num_rounds,
        # Round 1 exists as soon as the group does. Leaving this at 0 would make
        # populate_fixtures skip the group forever, so it must never be omitted.
        current_round=1,
        initial_seeding=swiss_seeding,
        results=results,
        byes={},
        lots=_drawn_lots(results),
    )
    create_swiss_round_matches(tournament, swiss_round)
    return swiss_round


def build_bracket(tournament: Tournament, *, name: str, sequence_number: int) -> Bracket:
    valid_name, name_error = validate_bracket_name(tournament, name)
    if not valid_name:
        raise ValueError((name_error or {}).get("message", "Invalid bracket name"))

    start, end = (int(part) for part in name.split("-"))
    seeding = dict.fromkeys(range(start, end + 1), 0)
    bracket = Bracket.objects.create(
        tournament=tournament,
        name=name,
        sequence_number=sequence_number,
        initial_seeding=dict(seeding),
        current_seeding=dict(seeding),
    )
    create_bracket_matches(tournament, bracket)
    return bracket


def build_position_pool(
    tournament: Tournament, *, name: str, sequence_number: int, seeding: list[int]
) -> PositionPool:
    # Seeds are placeholders until the feeding stage completes, and `results` is
    # keyed by team id — populate_fixtures fills both. Seeding it here with seed
    # keys would leave two incompatible key sets in one dict.
    position_pool = PositionPool.objects.create(
        tournament=tournament,
        name=name,
        sequence_number=sequence_number,
        initial_seeding=dict.fromkeys(sorted(seeding), 0),
        results={},
    )
    create_position_pool_matches(tournament, position_pool)
    return position_pool


def _check_stages_match_seeding(tournament: Tournament) -> None:
    # Pools and Swiss groups snapshot seed -> team when created; a team removed
    # since then would otherwise be written into the first matches.
    seeding = {str(seed): int(team) for seed, team in (tournament.initial_seeding or {}).items()}
    team_ids = set(tournament.teams.values_list("id", flat=True))
    pools = Pool.objects.filter(tournament=tournament).order_by("name")
    groups = SwissRound.objects.filter(tournament=tournament).order_by("name")
    stages: list[tuple[str, str, Pool | SwissRound]] = [
        *(("Pool", "pool", p) for p in pools),
        *(("Swiss group", "Swiss group", g) for g in groups),
    ]
    for label, kind, stage in stages:
        for seed, team_id in sorted(stage.initial_seeding.items(), key=lambda item: int(item[0])):
            if int(team_id) not in team_ids:
                problem = f"uses a team that is no longer in the tournament (seed {seed})"
            elif str(seed) not in seeding:
                problem = f"uses seed {seed}, which the tournament seeding no longer has"
            elif seeding[str(seed)] != int(team_id):
                problem = f"has a different team at seed {seed} than the tournament seeding"
            else:
                continue
            raise ValueError(
                f"{label} {stage.name} {problem}. Edit or delete the {kind}, then start."
            )


@transaction.atomic
def start_tournament(tournament: Tournament) -> None:
    """Assign teams into pool and Swiss round-1 matches, and go live."""
    locked = Tournament.objects.select_for_update().get(pk=tournament.pk)
    if locked.status in (Tournament.Status.LIVE, Tournament.Status.COMPLETED):
        # Re-running would reset completed matches back to Scheduled while keeping
        # their scores, leaving standings that no stage can be derived from again.
        raise ValueError("Tournament has already been started")

    scored = Match.objects.filter(tournament=tournament).filter(
        Q(status=Match.Status.COMPLETED) | Q(score_team_1__gt=0) | Q(score_team_2__gt=0)
    )
    if scored.exists():
        raise ValueError("Cannot start a tournament that already has match scores")

    _check_stages_match_seeding(tournament)

    for match in Match.objects.filter(tournament=tournament).exclude(pool__isnull=True):
        # Assign the ids rather than fetching each Team: only the foreign key is
        # stored, and going live should not cost two queries per pool match.
        match.team_1_id = _team_id_for_seed(tournament, match.placeholder_seed_1)
        match.team_2_id = _team_id_for_seed(tournament, match.placeholder_seed_2)
        match.status = Match.Status.SCHEDULED
        match.save()

    for swiss_round in SwissRound.objects.filter(tournament=tournament):
        assign_swiss_round_teams(tournament, swiss_round, 1)

    tournament.status = Tournament.Status.LIVE
    tournament.save()


def _drawn_lots(team_keys: Iterable[Any]) -> dict[str, int]:
    return {str(tid): lot for tid, lot in draw_lots(int(tid) for tid in team_keys).items()}


def swiss_games(swiss_round: SwissRound, team_ids: Iterable[int] | None = None) -> list[SwissGame]:
    team_ids = set(team_ids) if team_ids is not None else {int(t) for t in swiss_round.results}
    return [
        (m.team_1_id, m.team_2_id, m.score_team_1, m.score_team_2)
        for m in Match.objects.filter(
            swiss_round=swiss_round,
            status=Match.Status.COMPLETED,
            team_1__isnull=False,
            team_2__isnull=False,
        )
        if m.team_1_id in team_ids and m.team_2_id in team_ids
    ]


def _rank_swiss_round(swiss_round: SwissRound, results: dict[int, dict[str, int]]) -> list[int]:
    lots = {int(tid): lot for tid, lot in (swiss_round.lots or {}).items()}
    if set(lots) != set(results):
        logger.warning(
            "Swiss round %s: stored lots do not match its teams, ignoring them", swiss_round.pk
        )
        lots = {}
    return rank_teams(results, swiss_games(swiss_round, results), lots)


def _store_opp_strength(swiss_round: SwissRound, results: dict[int, dict[str, int]]) -> None:
    for tid, strength in opponent_strength(results, swiss_games(swiss_round, results)).items():
        results[tid]["opp_strength"] = strength


def select_bye_team(swiss_round: SwissRound) -> int:
    results = {int(tid): stats for tid, stats in swiss_round.results.items()}
    order = _rank_swiss_round(swiss_round, results)
    return select_bye(order, {int(tid) for tid in swiss_round.byes.values()})


def apply_bye(swiss_round: SwissRound, team_id: int, round_number: int) -> None:
    """Apply bye: a 0-0 draw (1 point), re-rank, update seeding."""
    results = {int(k): v for k, v in swiss_round.results.items()}

    results[team_id]["draws"] += 1

    # Re-rank all teams by points (win=2, draw=1) with Swiss tiebreakers
    pool_seeding_list = sorted(map(int, swiss_round.initial_seeding.keys()))
    tournament = swiss_round.tournament
    tournament_seeding = {int(k): v for k, v in tournament.current_seeding.items()}

    results, tournament_seeding = recompute_swiss_ranks(
        swiss_round, results, pool_seeding_list, tournament_seeding
    )

    _store_opp_strength(swiss_round, results)

    swiss_round.results = results
    byes = dict(swiss_round.byes)
    byes[str(round_number)] = team_id
    swiss_round.byes = byes
    swiss_round.save()

    tournament.current_seeding = tournament_seeding
    tournament.save()


def create_swiss_round_matches(tournament: Tournament, swiss_round: SwissRound) -> None:
    """Create all match slots for all Swiss rounds upfront.

    Round 1: Real pairings (seed 1 vs seed N, seed 2 vs seed N-1, etc.)
    Rounds 2+: Placeholder match slots with arbitrary seed pairs.
    For odd team counts, last seed gets bye in R1 and is excluded from pairings.
    """
    seeds = sorted(map(int, swiss_round.initial_seeding.keys()))
    n = len(seeds)
    num_matches_per_round = n // 2
    is_odd = n % 2 != 0

    for round_num in range(1, swiss_round.num_rounds + 1):
        if round_num == 1:
            if is_odd:
                # Exclude last seed (bye), pair remaining n-1 seeds
                active_seeds = seeds[:-1]
                active_n = len(active_seeds)
                pairs = [
                    (active_seeds[i], active_seeds[active_n - 1 - i]) for i in range(active_n // 2)
                ]
            else:
                pairs = [(seeds[i], seeds[n - 1 - i]) for i in range(num_matches_per_round)]
        else:
            # Placeholder slots using first n-1 seeds (even count) for odd, or all for even
            active_seeds = seeds[:-1] if is_odd else seeds
            pairs = [
                (active_seeds[i * 2], active_seeds[i * 2 + 1]) for i in range(num_matches_per_round)
            ]

        for match_num, (seed_1, seed_2) in enumerate(pairs, 1):
            Match(
                name=f"Swiss {swiss_round.name} R{round_num} M{match_num}",
                tournament=tournament,
                swiss_round=swiss_round,
                sequence_number=round_num,
                placeholder_seed_1=seed_1,
                placeholder_seed_2=seed_2,
            ).save()


def assign_swiss_round_teams(
    tournament: Tournament, swiss_round: SwissRound, round_number: int
) -> None:
    """Assign teams to Swiss round match slots.

    Round 1: Assigns based on initial seeding placeholder seeds.
    Rounds 2+: Runs pairing algorithm and assigns teams to pre-created slots.
    For odd team counts, applies bye before assigning matches.
    """
    teams_by_id = {team.id: team for team in tournament.teams.all()}
    is_odd = len(swiss_round.initial_seeding) % 2 != 0

    # Apply bye for odd team counts
    bye_team_id: int | None = None
    if is_odd and str(round_number) in swiss_round.byes:
        # The bye for this round is already counted.
        bye_team_id = int(swiss_round.byes[str(round_number)])
    elif is_odd:
        if round_number == 1:
            # Last seed gets bye in round 1
            last_seed = max(int(s) for s in swiss_round.initial_seeding)
            bye_team_id = int(swiss_round.initial_seeding[str(last_seed)])
        else:
            bye_team_id = select_bye_team(swiss_round)
        apply_bye(swiss_round, bye_team_id, round_number)

    round_matches = list(
        Match.objects.filter(swiss_round=swiss_round, sequence_number=round_number).order_by("id")
    )

    if round_number == 1:
        # Round 1 match slots already have correct placeholder seeds
        for match in round_matches:
            team_1_id = int(swiss_round.initial_seeding[str(match.placeholder_seed_1)])
            team_2_id = int(swiss_round.initial_seeding[str(match.placeholder_seed_2)])
            match.team_1 = teams_by_id[team_1_id]
            match.team_2 = teams_by_id[team_2_id]
            match.status = Match.Status.SCHEDULED
            match.save()
    else:
        # Generate pairings based on current standings, excluding bye team
        pairings = generate_swiss_pairings(swiss_round, exclude_team_id=bye_team_id)

        # Build team_id -> current rank map from results
        team_rank: dict[int, int] = swiss_team_rank_map(swiss_round.results)

        for i, (team_1_id, team_2_id) in enumerate(pairings):
            if i < len(round_matches):
                match = round_matches[i]
                match.team_1 = teams_by_id[team_1_id]
                match.team_2 = teams_by_id[team_2_id]
                match.placeholder_seed_1 = team_rank[team_1_id]
                match.placeholder_seed_2 = team_rank[team_2_id]
                match.status = Match.Status.SCHEDULED
                match.save()


def reorder_swiss_round_matches(swiss_round: SwissRound, round_number: int) -> None:
    """Reassign time/field slots within a Swiss round to avoid back-to-back matches.

    Teams that played most recently are scheduled in the latest available slots.
    Only operates within the current round; pairings are never changed.
    """
    round_matches = list(
        Match.objects.filter(swiss_round=swiss_round, sequence_number=round_number)
        .select_related("team_1", "team_2", "field")
        .order_by("id")
    )

    # Only proceed if there are scheduled matches with times
    scheduled_matches = [m for m in round_matches if m.time is not None]
    if len(scheduled_matches) <= 1:
        return

    unique_times = {m.time for m in scheduled_matches}
    if len(unique_times) <= 1:
        return

    # Gather all team IDs in this round
    team_ids_in_round: set[int] = set()
    for m in round_matches:
        if m.team_1_id:
            team_ids_in_round.add(m.team_1_id)
        if m.team_2_id:
            team_ids_in_round.add(m.team_2_id)

    if not team_ids_in_round:
        return

    # Find each team's most recent match time before this round
    team_last_played: dict[int, datetime.datetime] = {}
    for team_id in team_ids_in_round:
        last_match = (
            Match.objects.filter(
                Q(team_1_id=team_id) | Q(team_2_id=team_id),
                tournament=swiss_round.tournament,
            )
            .exclude(swiss_round=swiss_round, sequence_number=round_number)
            .filter(time__isnull=False)
            .order_by("-time")
            .first()
        )
        if last_match and last_match.time:
            team_last_played[team_id] = last_match.time

    min_dt = datetime.datetime.min.replace(tzinfo=datetime.UTC)

    def _last_played(team_id: int | None) -> datetime.datetime:
        if team_id is None:
            return min_dt
        return team_last_played.get(team_id, min_dt)

    # Compute sort key for each scheduled match: the latest last-played time of its two teams
    match_sort_key: list[tuple[datetime.datetime, Match]] = []
    for m in scheduled_matches:
        latest = max(_last_played(m.team_1_id), _last_played(m.team_2_id))
        match_sort_key.append((latest, m))

    # Sort by latest last-played descending (least rested first)
    match_sort_key.sort(key=lambda x: x[0], reverse=True)

    # Collect slots (time, field_id) from this round, sort by time descending (latest first).
    # `scheduled_matches` is pre-filtered to non-null times, so the cast is safe.
    slots: list[tuple[datetime.datetime, int | None]] = [
        (cast(datetime.datetime, m.time), m.field_id) for m in scheduled_matches
    ]
    slots.sort(key=lambda x: x[0], reverse=True)

    # Reassign: least-rested match gets the latest slot.
    # To avoid UNIQUE constraint violations when two matches swap time+field,
    # we first clear time/field for all matches that need updating, then set
    # the final values.
    matches_to_update: list[tuple[Match, datetime.datetime, int | None]] = []
    for (_, match), (new_time, new_field_id) in zip(match_sort_key, slots, strict=True):
        if match.time != new_time or match.field_id != new_field_id:
            matches_to_update.append((match, new_time, new_field_id))

    if not matches_to_update:
        return

    # Phase 1: clear time/field
    for match, _, _ in matches_to_update:
        match.time = None
        match.field = None
        match.save()

    # Phase 2: set final time/field
    for match, new_time, new_field_id in matches_to_update:
        match.time = new_time
        match.field_id = new_field_id
        match.save()


def generate_swiss_pairings(
    swiss_round: SwissRound, exclude_team_id: int | None = None
) -> list[tuple[int, int]]:
    results = {int(tid): stats for tid, stats in swiss_round.results.items()}
    order = [tid for tid in _rank_swiss_round(swiss_round, results) if tid != exclude_team_id]
    played = {frozenset((t1, t2)) for t1, t2, _, _ in swiss_games(swiss_round)}
    return pair_teams(order, played)


def sort_tied_teams(
    tied_teams: list[dict[str, int]],
    tournament_id: int,
    stage: Pool | PositionPool | None = None,
) -> list[dict[str, int]]:
    """Order teams tied on pool wins, following the WFDF tie-break procedure.

    Criteria, in order of precedence:
    1. Games won counting only games between tied teams
    2. Goal difference counting only games between tied teams
    3. Goal difference counting all pool games
    4. Goals scored counting only games between tied teams
    5. Goals scored counting all pool games

    Per WFDF, whenever a criterion separates the tied group into smaller
    groups, the procedure restarts at criterion 1 within each remaining
    tied sub-group (head-to-head stats are recomputed among only those
    teams). Only games from the same stage (this pool / position pool)
    count towards the head-to-head criteria.
    """
    if len(tied_teams) <= 1:
        return list(tied_teams)

    team_stats: dict[int, dict[str, int]] = {
        team["id"]: {"wins": 0, "gd": 0, "gf": 0} for team in tied_teams
    }

    # Get matches between tied teams, restricted to this stage's games
    team_ids = [team["id"] for team in tied_teams]
    matches = Match.objects.filter(
        tournament_id=tournament_id, status=Match.Status.COMPLETED
    ).filter(Q(team_1__id__in=team_ids, team_2__id__in=team_ids))
    if isinstance(stage, Pool):
        matches = matches.filter(pool=stage)
    elif isinstance(stage, PositionPool):
        matches = matches.filter(position_pool=stage)

    # Calculate head-to-head stats
    for match in matches:
        if match.team_1 is None or match.team_2 is None:
            continue

        # Update wins
        if match.score_team_1 > match.score_team_2:
            team_stats[match.team_1.id]["wins"] += 1
        elif match.score_team_2 > match.score_team_1:
            team_stats[match.team_2.id]["wins"] += 1

        # Update goal difference and goals for
        team_stats[match.team_1.id]["gd"] += match.score_team_1 - match.score_team_2
        team_stats[match.team_2.id]["gd"] += match.score_team_2 - match.score_team_1
        team_stats[match.team_1.id]["gf"] += match.score_team_1
        team_stats[match.team_2.id]["gf"] += match.score_team_2

    def criteria(team: dict[str, int]) -> tuple[int, int, int, int, int]:
        return (
            team_stats[team["id"]]["wins"],  # 1. Head-to-head wins
            team_stats[team["id"]]["gd"],  # 2. Head-to-head goal difference
            team["GF"] - team["GA"],  # 3. Overall goal difference
            team_stats[team["id"]]["gf"],  # 4. Head-to-head goals scored
            team["GF"],  # 5. Overall goals scored
        )

    return _rank_by_criteria_with_restart(
        tied_teams,
        criteria,
        lambda sub_group: sort_tied_teams(sub_group, tournament_id, stage),
    )


def _rank_by_criteria_with_restart(
    tied_teams: list[dict[str, int]],
    criteria: Callable[[dict[str, int]], tuple[int, ...]],
    restart: Callable[[list[dict[str, int]]], list[dict[str, int]]],
) -> list[dict[str, int]]:
    """Apply ordered tie-break criteria with the WFDF restart rule.

    Finds the first criterion that separates the group, orders sub-groups by
    that criterion, then restarts the full procedure within each sub-group
    that is still tied. Returns the teams unchanged when no criterion can
    separate them.
    """
    num_criteria = len(criteria(tied_teams[0]))
    for index in range(num_criteria):
        values = {criteria(team)[index] for team in tied_teams}
        if len(values) == 1:
            continue

        ordered: list[dict[str, int]] = []
        for value in sorted(values, reverse=True):
            sub_group = [team for team in tied_teams if criteria(team)[index] == value]
            if len(sub_group) > 1:
                # Strictly smaller than tied_teams (values has >1 entry),
                # so the restart always terminates.
                sub_group = restart(sub_group)
            ordered.extend(sub_group)
        return ordered

    return list(tied_teams)


def recompute_swiss_ranks(
    swiss_round: SwissRound,
    results: dict[int, dict[str, int]],
    pool_seeding_list: list[int],
    tournament_seeding: dict[int, int],
) -> tuple[dict[int, dict[str, int]], dict[int, int]]:
    """Assign ranks from the one Swiss order and make the group's seeds follow it."""
    for i, tid in enumerate(_rank_swiss_round(swiss_round, results)):
        results[tid]["id"] = tid
        results[tid]["rank"] = i + 1
        tournament_seeding[pool_seeding_list[i]] = tid

    return results, tournament_seeding


def swiss_team_rank_map(results: dict[Any, dict[str, int]]) -> dict[int, int]:
    """Team id -> current rank, preferring stored ranks over a raw points sort."""
    normalized = {int(tid): stats for tid, stats in results.items()}
    ranks = [stats.get("rank") for stats in normalized.values()]
    if all(isinstance(rank, int) for rank in ranks) and len(set(ranks)) == len(ranks):
        return {tid: stats["rank"] for tid, stats in normalized.items()}

    ranked = sorted(
        normalized.items(),
        key=lambda item: (
            item[1]["wins"] * 2 + item[1].get("draws", 0),
            item[1]["GF"] - item[1]["GA"],
            item[1]["GF"],
        ),
        reverse=True,
    )
    return {tid: i + 1 for i, (tid, _) in enumerate(ranked)}


def get_new_pool_results(
    old_results: dict[int, dict[str, int]],
    match: Match,
    pool_seeding_list: list[int],
    tournament_seeding: dict[int, int],
) -> tuple[dict[int, dict[str, int]], dict[int, int]]:
    if match.team_1 is None or match.team_2 is None:
        return old_results, tournament_seeding

    old_results[match.team_1.id]["GF"] += match.score_team_1
    old_results[match.team_1.id]["GA"] += match.score_team_2

    old_results[match.team_2.id]["GF"] += match.score_team_2
    old_results[match.team_2.id]["GA"] += match.score_team_1

    if match.score_team_1 > match.score_team_2:
        old_results[match.team_1.id]["wins"] += 1
        old_results[match.team_2.id]["losses"] += 1
    elif match.score_team_1 < match.score_team_2:
        old_results[match.team_2.id]["wins"] += 1
        old_results[match.team_1.id]["losses"] += 1
    else:
        old_results[match.team_1.id]["draws"] += 1
        old_results[match.team_2.id]["draws"] += 1

    # Create results list with team IDs
    results_list = []
    for team_id, result in old_results.items():
        result["id"] = team_id
        results_list.append(result)

    # Group teams by number of wins to identify ties
    wins_groups: dict[int, list[dict[str, int]]] = {}
    for result in results_list:
        wins = result["wins"]
        if wins not in wins_groups:
            wins_groups[wins] = []
        wins_groups[wins].append(result)

    # Sort each tied group separately
    ranked_results = []
    for wins in sorted(wins_groups.keys(), reverse=True):
        tied_teams = wins_groups[wins]
        if len(tied_teams) == 1:
            ranked_results.extend(tied_teams)
        else:
            # Sort tied teams using head-to-head criteria within this stage
            stage = match.pool or match.position_pool
            sorted_tied_teams = sort_tied_teams(tied_teams, match.tournament.id, stage)
            ranked_results.extend(sorted_tied_teams)

    new_results = {}
    for i, result in enumerate(ranked_results):
        new_results[result["id"]] = result
        new_results[result["id"]]["rank"] = i + 1
        tournament_seeding[pool_seeding_list[i]] = int(result["id"])

    return new_results, tournament_seeding


def get_new_swiss_results(
    old_results: dict[int, dict[str, int]],
    match: Match,
    pool_seeding_list: list[int],
    tournament_seeding: dict[int, int],
) -> tuple[dict[int, dict[str, int]], dict[int, int]]:
    """Update Swiss round results after a match.

    Uses points system (win=2, draw=1, loss=0) for primary ranking,
    then Swiss-specific tiebreakers for teams with equal points.
    """
    if match.team_1 is None or match.team_2 is None:
        return old_results, tournament_seeding

    old_results[match.team_1.id]["GF"] += match.score_team_1
    old_results[match.team_1.id]["GA"] += match.score_team_2

    old_results[match.team_2.id]["GF"] += match.score_team_2
    old_results[match.team_2.id]["GA"] += match.score_team_1

    if match.score_team_1 > match.score_team_2:
        old_results[match.team_1.id]["wins"] += 1
        old_results[match.team_2.id]["losses"] += 1
    elif match.score_team_1 < match.score_team_2:
        old_results[match.team_2.id]["wins"] += 1
        old_results[match.team_1.id]["losses"] += 1
    else:
        old_results[match.team_1.id]["draws"] += 1
        old_results[match.team_2.id]["draws"] += 1

    if match.swiss_round is None:
        raise ValueError("Swiss round must be set for Swiss ranking")
    results, tournament_seeding = recompute_swiss_ranks(
        match.swiss_round, old_results, pool_seeding_list, tournament_seeding
    )
    new_results = dict(sorted(results.items(), key=lambda item: item[1]["rank"]))
    _store_opp_strength(match.swiss_round, new_results)

    return new_results, tournament_seeding


def get_new_bracket_seeding(seeding: dict[int, int], match: Match) -> dict[int, int]:
    if match.team_1 is None or match.team_2 is None:
        return seeding
    if (
        match.placeholder_seed_2 > match.placeholder_seed_1
        and match.score_team_2 > match.score_team_1
    ):
        seeding[match.placeholder_seed_1] = match.team_2.id
        seeding[match.placeholder_seed_2] = match.team_1.id
    elif (
        match.placeholder_seed_1 > match.placeholder_seed_2
        and match.score_team_1 > match.score_team_2
    ):
        seeding[match.placeholder_seed_2] = match.team_1.id
        seeding[match.placeholder_seed_1] = match.team_2.id

    return seeding


@transaction.atomic
def update_match_score_and_results(match: Match, team_1_score: int, team_2_score: int) -> bool:
    """False, changing nothing, when the match was completed meanwhile."""
    match.tournament = Tournament.objects.select_for_update().get(pk=match.tournament_id)
    if Match.objects.filter(pk=match.pk, status=Match.Status.COMPLETED).exists():
        return False
    match.score_team_1 = team_1_score
    match.score_team_2 = team_2_score
    match.status = Match.Status.COMPLETED
    match.save(update_fields=["score_team_1", "score_team_2", "status"])

    if match.pool is not None:
        update_for_pool_or_position_pool(match, match.pool)

    elif match.cross_pool is not None:
        update_for_bracket_or_cross_pool(match, match.cross_pool)

    elif match.bracket is not None:
        update_for_bracket_or_cross_pool(match, match.bracket)

    elif match.position_pool is not None:
        update_for_pool_or_position_pool(match, match.position_pool)

    elif match.swiss_round is not None:
        update_for_swiss_round(match, match.swiss_round)

    return True


@transaction.atomic
def rerun_swiss_round(tournament: Tournament, swiss_round: SwissRound) -> None:
    """Re-rank teams with current tiebreaker logic and re-pair unplayed current round matches.

    Part A: Re-rank using existing W/L/D/GF/GA stats (stats unchanged, only rank order).
    Part B: Optionally re-evaluate bye for the current round (when safe) and
            re-pair SCHEDULED matches using backtracking pairing.
    """
    tournament = Tournament.objects.select_for_update().get(pk=tournament.pk)
    swiss_round = SwissRound.objects.select_for_update().get(pk=swiss_round.pk)

    def _recompute_ranks(
        results: dict[int, dict[str, int]],
        pool_seeding_list: list[int],
    ) -> tuple[dict[int, dict[str, int]], dict[int, int]]:
        """Apply Swiss tiebreakers to assign ranks and update tournament seeding."""
        tournament_seeding_local = {int(k): v for k, v in tournament.current_seeding.items()}
        return recompute_swiss_ranks(
            swiss_round, results, pool_seeding_list, tournament_seeding_local
        )

    results = {int(k): v for k, v in swiss_round.results.items()}
    pool_seeding_list = sorted(map(int, swiss_round.initial_seeding.keys()))
    current_round = swiss_round.current_round

    teams_by_id = {team.id: team for team in tournament.teams.all()}
    is_odd = len(swiss_round.initial_seeding) % 2 != 0

    # Determine whether it is safe to change the bye for the current round:
    # we only change it if no matches in the current round have been completed.
    current_round_matches = Match.objects.filter(
        swiss_round=swiss_round, sequence_number=current_round
    )
    has_completed_in_current_round = current_round_matches.filter(
        status=Match.Status.COMPLETED
    ).exists()

    byes: dict[str, int] = dict(swiss_round.byes or {})
    existing_bye_str = byes.get(str(current_round))
    existing_bye_id: int | None = int(existing_bye_str) if existing_bye_str is not None else None

    # If we have an odd-team Swiss and the current round has no completed matches,
    # undo this round's existing bye (if any) before re-ranking.
    if is_odd and not has_completed_in_current_round and existing_bye_id is not None:
        stats = results.get(existing_bye_id)
        if stats is not None:
            stats["draws"] = max(0, stats.get("draws", 0) - 1)
        byes.pop(str(current_round), None)
        existing_bye_id = None

    # Part A: Re-rank with current Swiss tiebreaker logic (using latest stats).
    results, tournament_seeding = _recompute_ranks(results, pool_seeding_list)

    # If this is an odd-team Swiss and no games are completed in the current round,
    # (re)select the bye team based on the latest rankings and re-apply the bye.
    if is_odd and not has_completed_in_current_round:
        # Persist intermediate results/byes so they reflect the latest stats
        # before we decide the new bye team.
        swiss_round.results = results
        swiss_round.byes = byes
        swiss_round.save(update_fields=["results", "byes"])

        # Recompute bye based on the latest Swiss standings.
        new_bye_team_id = select_bye_team(swiss_round)

        stats = results.get(new_bye_team_id)
        if stats is not None:
            stats["draws"] = stats.get("draws", 0) + 1
        else:
            results[new_bye_team_id] = {"wins": 0, "losses": 0, "draws": 1, "GF": 0, "GA": 0}

        byes[str(current_round)] = new_bye_team_id

        # Re-rank again now that the (possibly new) bye has been applied.
        results, tournament_seeding = _recompute_ranks(results, pool_seeding_list)
        bye_team_id_for_pairings: int | None = new_bye_team_id
    else:
        bye_team_id_for_pairings = existing_bye_id

    _store_opp_strength(swiss_round, results)

    swiss_round.results = results
    swiss_round.byes = byes
    swiss_round.save()
    tournament.current_seeding = tournament_seeding
    tournament.save()

    # Part B: Re-pair SCHEDULED matches in current round
    scheduled_matches = list(
        Match.objects.filter(
            swiss_round=swiss_round,
            sequence_number=current_round,
            status=Match.Status.SCHEDULED,
        ).order_by("id")
    )

    if not scheduled_matches:
        return

    pairings = generate_swiss_pairings(swiss_round, exclude_team_id=bye_team_id_for_pairings)

    # Build rank map from current results
    team_rank: dict[int, int] = swiss_team_rank_map(results)

    for i, (t1_id, t2_id) in enumerate(pairings):
        if i < len(scheduled_matches):
            match = scheduled_matches[i]
            match.team_1 = teams_by_id[t1_id]
            match.team_2 = teams_by_id[t2_id]
            match.placeholder_seed_1 = team_rank[t1_id]
            match.placeholder_seed_2 = team_rank[t2_id]
            match.save()

    if current_round > 1:
        reorder_swiss_round_matches(swiss_round, current_round)


@transaction.atomic
def populate_fixtures(tournament_id: int) -> None:
    tournament = Tournament.objects.select_for_update().get(id=tournament_id)
    pools = Pool.objects.filter(tournament=tournament_id)
    cross_pool = CrossPool.objects.filter(tournament=tournament_id)
    has_cross_pool = Match.objects.filter(
        tournament=tournament_id, cross_pool__isnull=False
    ).exists()
    brackets = Bracket.objects.filter(tournament=tournament_id)
    position_pools = PositionPool.objects.filter(tournament=tournament_id)
    teams_by_id = {team.id: team for team in tournament.teams.all()}

    # A deleted last game finishes a power pool without a score to rank it.
    for pool in pools.filter(ranking=Pool.Ranking.POWER):
        rank_power_pool(pool, tournament, only_unranked=True)

    is_all_pool_matches_complete = True

    # Handle Swiss round progression
    swiss_rounds = SwissRound.objects.filter(tournament=tournament_id)
    is_all_swiss_complete = True

    for swiss_round in swiss_rounds:
        if swiss_round.current_round == 0:
            is_all_swiss_complete = False
            continue

        current_round_matches = Match.objects.filter(
            swiss_round=swiss_round, sequence_number=swiss_round.current_round
        )
        is_current_round_complete = all(
            m.status == Match.Status.COMPLETED for m in current_round_matches
        )

        if is_current_round_complete:
            # Snapshot current round results
            round_results = dict(swiss_round.round_results or {})
            round_results[str(swiss_round.current_round)] = {
                k: dict(v) for k, v in swiss_round.results.items()
            }
            swiss_round.round_results = round_results

            if swiss_round.current_round < swiss_round.num_rounds:
                # Generate next round pairings
                next_round = swiss_round.current_round + 1
                assign_swiss_round_teams(tournament, swiss_round, next_round)
                if next_round > 1:
                    reorder_swiss_round_matches(swiss_round, next_round)
                swiss_round.current_round = next_round
                swiss_round.save()
                is_all_swiss_complete = False
            else:
                swiss_round.save()
        else:
            is_all_swiss_complete = False

    if not is_all_swiss_complete:
        is_all_pool_matches_complete = False

    # When Swiss is complete, assign teams to next stage matches (cross pool/bracket/position pool)
    if is_all_swiss_complete and swiss_rounds.exists():
        tournament.refresh_from_db()
        tournament_current_seeding = {int(k): v for k, v in tournament.current_seeding.items()}

        for swiss_round in swiss_rounds:
            swiss_seeding_list = list(map(int, swiss_round.initial_seeding.keys()))

            for seed in swiss_seeding_list:
                team_id = int(tournament_current_seeding[seed])

                next_matches = (
                    Match.objects.filter(cross_pool__isnull=False)
                    .filter(tournament=tournament_id, sequence_number=1)
                    .filter(Q(placeholder_seed_1=seed) | Q(placeholder_seed_2=seed))
                )

                if next_matches.count() == 0:
                    next_matches = (
                        Match.objects.filter(cross_pool__isnull=False)
                        .filter(tournament=tournament_id, sequence_number=2)
                        .filter(Q(placeholder_seed_1=seed) | Q(placeholder_seed_2=seed))
                    )

                if next_matches.count() == 0:
                    next_matches = (
                        Match.objects.filter(bracket__isnull=False)
                        .filter(tournament=tournament_id, sequence_number=1)
                        .filter(Q(placeholder_seed_1=seed) | Q(placeholder_seed_2=seed))
                    )

                for match in next_matches:
                    if match.placeholder_seed_1 == seed and match.team_1 is None:
                        match.team_1 = teams_by_id[team_id]
                    elif match.placeholder_seed_2 == seed and match.team_2 is None:
                        match.team_2 = teams_by_id[team_id]

                    if (
                        match.status == Match.Status.YET_TO_FIX
                        and match.team_1 is not None
                        and match.team_2 is not None
                    ):
                        match.status = Match.Status.SCHEDULED

                    match.save()

    # A pool's ranks are final only once all its games are: a team whose own games
    # are done can still move (in a power pool, any result moves every rating).
    unfinished_pool_seeds: set[int] = set()
    for pool in pools:
        is_current_pool_matches_completed = True

        matches = Match.objects.filter(pool=pool)
        for match in matches:
            if match.status != Match.Status.COMPLETED:
                is_current_pool_matches_completed = False
                is_all_pool_matches_complete = False
        if not is_current_pool_matches_completed:
            unfinished_pool_seeds.update(map(int, pool.initial_seeding))

        if is_current_pool_matches_completed:
            tournament_current_seeding = {int(k): v for k, v in tournament.current_seeding.items()}
            pool_initial_seeding_list = list(map(int, pool.initial_seeding.keys()))

            for seed in pool_initial_seeding_list:
                team_id = int(tournament_current_seeding[seed])

                next_matches = (
                    Match.objects.filter(cross_pool__isnull=False)
                    .filter(tournament=tournament_id, sequence_number=1)
                    .filter(Q(placeholder_seed_1=seed) | Q(placeholder_seed_2=seed))
                )

                if next_matches.count() == 0:
                    next_matches = (
                        Match.objects.filter(cross_pool__isnull=False)
                        .filter(tournament=tournament_id, sequence_number=2)
                        .filter(Q(placeholder_seed_1=seed) | Q(placeholder_seed_2=seed))
                    )

                if next_matches.count() == 0:
                    next_matches = (
                        Match.objects.filter(bracket__isnull=False)
                        .filter(tournament=tournament_id, sequence_number=1)
                        .filter(Q(placeholder_seed_1=seed) | Q(placeholder_seed_2=seed))
                    )

                for match in next_matches:
                    if match.placeholder_seed_1 == seed and match.team_1 is None:
                        match.team_1 = teams_by_id[team_id]
                    elif match.placeholder_seed_2 == seed and match.team_2 is None:
                        match.team_2 = teams_by_id[team_id]

                    if (
                        match.status == Match.Status.YET_TO_FIX
                        and match.team_1 is not None
                        and match.team_2 is not None
                    ):
                        match.status = Match.Status.SCHEDULED

                    match.save()

    if is_all_pool_matches_complete:
        if has_cross_pool:
            if not cross_pool[0].initial_seeding:
                cp = cross_pool[0]
                cp.initial_seeding = tournament.current_seeding
                cp.current_seeding = tournament.current_seeding
                cp.save()
        else:
            for bracket in brackets:
                if bracket.initial_seeding[next(iter(bracket.initial_seeding.keys()))] == 0:
                    for key in list(bracket.initial_seeding.keys()):
                        bracket.initial_seeding[int(key)] = tournament.current_seeding[key]
                        bracket.current_seeding[int(key)] = tournament.current_seeding[key]
                    bracket.save()

    if has_cross_pool:
        matches = Match.objects.filter(cross_pool=cross_pool[0])
        for match in matches:
            if match.status == Match.Status.COMPLETED:
                _next_cp_seed_1 = (
                    Match.objects.filter(cross_pool__isnull=False)
                    .filter(
                        tournament=tournament_id,
                        sequence_number__gt=match.sequence_number,
                    )
                    .filter(
                        Q(placeholder_seed_1=match.placeholder_seed_1)
                        | Q(placeholder_seed_2=match.placeholder_seed_1)
                    )
                    .order_by("sequence_number")
                )
                _first_cp_seed_1 = _next_cp_seed_1.first()
                if _first_cp_seed_1 is not None:
                    next_matches_seed_1 = _next_cp_seed_1.filter(
                        sequence_number=_first_cp_seed_1.sequence_number
                    )
                else:
                    next_matches_seed_1 = (
                        Match.objects.filter(bracket__isnull=False)
                        .filter(tournament=tournament_id, sequence_number=1)
                        .filter(
                            Q(placeholder_seed_1=match.placeholder_seed_1)
                            | Q(placeholder_seed_2=match.placeholder_seed_1)
                        )
                    )

                _next_cp_seed_2 = (
                    Match.objects.filter(cross_pool__isnull=False)
                    .filter(
                        tournament=tournament_id,
                        sequence_number__gt=match.sequence_number,
                    )
                    .filter(
                        Q(placeholder_seed_1=match.placeholder_seed_2)
                        | Q(placeholder_seed_2=match.placeholder_seed_2)
                    )
                    .order_by("sequence_number")
                )
                _first_cp_seed_2 = _next_cp_seed_2.first()
                if _first_cp_seed_2 is not None:
                    next_matches_seed_2 = _next_cp_seed_2.filter(
                        sequence_number=_first_cp_seed_2.sequence_number
                    )
                else:
                    next_matches_seed_2 = (
                        Match.objects.filter(bracket__isnull=False)
                        .filter(tournament=tournament_id, sequence_number=1)
                        .filter(
                            Q(placeholder_seed_1=match.placeholder_seed_2)
                            | Q(placeholder_seed_2=match.placeholder_seed_2)
                        )
                    )

                for next_match in next_matches_seed_1:
                    if (
                        next_match.placeholder_seed_1 == match.placeholder_seed_1
                        and next_match.team_1 is None
                    ):
                        next_match.team_1 = teams_by_id[
                            tournament.current_seeding[str(next_match.placeholder_seed_1)]
                        ]
                    elif (
                        next_match.placeholder_seed_2 == match.placeholder_seed_1
                        and next_match.team_2 is None
                    ):
                        next_match.team_2 = teams_by_id[
                            tournament.current_seeding[str(next_match.placeholder_seed_2)]
                        ]

                    if (
                        next_match.status == Match.Status.YET_TO_FIX
                        and next_match.team_1 is not None
                        and next_match.team_2 is not None
                    ):
                        next_match.status = Match.Status.SCHEDULED

                    next_match.save()

                for next_match in next_matches_seed_2:
                    if (
                        next_match.placeholder_seed_1 == match.placeholder_seed_2
                        and next_match.team_1 is None
                    ):
                        next_match.team_1 = teams_by_id[
                            tournament.current_seeding[str(next_match.placeholder_seed_1)]
                        ]
                    elif (
                        next_match.placeholder_seed_2 == match.placeholder_seed_2
                        and next_match.team_2 is None
                    ):
                        next_match.team_2 = teams_by_id[
                            tournament.current_seeding[str(next_match.placeholder_seed_2)]
                        ]

                    if (
                        next_match.status == Match.Status.YET_TO_FIX
                        and next_match.team_1 is not None
                        and next_match.team_2 is not None
                    ):
                        next_match.status = Match.Status.SCHEDULED

                    next_match.save()

        for bracket in brackets:
            is_this_bracket_seeds_pool_matches_complete = True
            is_this_bracket_seeds_cross_pool_matches_complete = True

            bracket_initial_seeding_list = list(map(int, bracket.initial_seeding.keys()))

            for seed in bracket_initial_seeding_list:
                pool_matches_not_completed = (
                    Match.objects.filter(swiss_round__isnull=False)
                    .filter(tournament=tournament_id)
                    .exclude(status=Match.Status.COMPLETED)
                    .filter(Q(placeholder_seed_1=seed) | Q(placeholder_seed_2=seed))
                )

                if seed in unfinished_pool_seeds or pool_matches_not_completed.count() > 0:
                    is_this_bracket_seeds_pool_matches_complete = False

                cross_pool_matches_not_completed = (
                    Match.objects.filter(cross_pool__isnull=False)
                    .filter(tournament=tournament_id)
                    .exclude(status=Match.Status.COMPLETED)
                    .filter(Q(placeholder_seed_1=seed) | Q(placeholder_seed_2=seed))
                )

                if cross_pool_matches_not_completed.count() > 0:
                    is_this_bracket_seeds_cross_pool_matches_complete = False

            if (
                is_all_swiss_complete
                and is_this_bracket_seeds_pool_matches_complete
                and is_this_bracket_seeds_cross_pool_matches_complete
            ):
                if bracket.initial_seeding[next(iter(bracket.initial_seeding.keys()))] == 0:
                    for key in list(bracket.initial_seeding.keys()):
                        bracket.initial_seeding[int(key)] = tournament.current_seeding[key]
                        bracket.current_seeding[int(key)] = tournament.current_seeding[key]
                    bracket.save()

                next_matches = Match.objects.filter(
                    bracket=bracket, status=Match.Status.YET_TO_FIX, sequence_number=1
                )
                for next_match in next_matches:
                    if next_match.team_1 is None:
                        next_match.team_1 = teams_by_id[
                            tournament.current_seeding[str(next_match.placeholder_seed_1)]
                        ]
                    if next_match.team_2 is None:
                        next_match.team_2 = teams_by_id[
                            tournament.current_seeding[str(next_match.placeholder_seed_2)]
                        ]
                    next_match.status = Match.Status.SCHEDULED
                    next_match.save()

    # A position pool opens whole, once every seed it takes is final: its
    # table ranks all its teams, so a game can't be scored before then.
    for position_pool in position_pools:
        is_this_position_pool_seeds_pool_matches_complete = True
        is_this_position_pool_seeds_cross_pool_matches_complete = True

        position_pool_initial_seeding_list = list(map(int, position_pool.initial_seeding.keys()))

        for seed in position_pool_initial_seeding_list:
            pool_matches_not_completed = (
                Match.objects.filter(swiss_round__isnull=False)
                .filter(tournament=tournament_id)
                .exclude(status=Match.Status.COMPLETED)
                .filter(Q(placeholder_seed_1=seed) | Q(placeholder_seed_2=seed))
            )

            if seed in unfinished_pool_seeds or pool_matches_not_completed.count() > 0:
                is_this_position_pool_seeds_pool_matches_complete = False

            cross_pool_matches_not_completed = (
                Match.objects.filter(cross_pool__isnull=False)
                .filter(tournament=tournament_id)
                .exclude(status=Match.Status.COMPLETED)
                .filter(Q(placeholder_seed_1=seed) | Q(placeholder_seed_2=seed))
            )

            if cross_pool_matches_not_completed.count() > 0:
                is_this_position_pool_seeds_cross_pool_matches_complete = False

        if (
            is_all_swiss_complete
            and is_this_position_pool_seeds_pool_matches_complete
            and is_this_position_pool_seeds_cross_pool_matches_complete
        ):
            if position_pool.initial_seeding[next(iter(position_pool.initial_seeding.keys()))] == 0:
                for i, key in enumerate(list(position_pool.initial_seeding.keys())):
                    position_pool.initial_seeding[int(key)] = tournament.current_seeding[key]
                    position_pool.results[tournament.current_seeding[key]] = {
                        "rank": i + 1,
                        "wins": 0,
                        "losses": 0,
                        "draws": 0,
                        "GF": 0,  # Goals For
                        "GA": 0,  # Goals Against
                    }
                position_pool.save()

            next_matches = Match.objects.filter(
                position_pool=position_pool, status=Match.Status.YET_TO_FIX
            )
            for next_match in next_matches:
                if next_match.team_1 is None:
                    next_match.team_1 = teams_by_id[
                        tournament.current_seeding[str(next_match.placeholder_seed_1)]
                    ]
                if next_match.team_2 is None:
                    next_match.team_2 = teams_by_id[
                        tournament.current_seeding[str(next_match.placeholder_seed_2)]
                    ]
                next_match.status = Match.Status.SCHEDULED
                next_match.save()

    for bracket in brackets:
        matches = Match.objects.filter(bracket=bracket)

        for match in matches:
            if match.status == Match.Status.COMPLETED:
                next_matches = Match.objects.filter(
                    sequence_number=match.sequence_number + 1, bracket=bracket
                ).filter(
                    Q(placeholder_seed_1=match.placeholder_seed_1)
                    | Q(placeholder_seed_2=match.placeholder_seed_1)
                    | Q(placeholder_seed_1=match.placeholder_seed_2)
                    | Q(placeholder_seed_2=match.placeholder_seed_2)
                )

                for next_match in next_matches:
                    if (
                        next_match.placeholder_seed_1 == match.placeholder_seed_1
                        and next_match.team_1 is None
                    ):
                        next_match.team_1 = teams_by_id[
                            tournament.current_seeding[str(next_match.placeholder_seed_1)]
                        ]
                    elif (
                        next_match.placeholder_seed_2 == match.placeholder_seed_1
                        and next_match.team_2 is None
                    ):
                        next_match.team_2 = teams_by_id[
                            tournament.current_seeding[str(next_match.placeholder_seed_2)]
                        ]
                    elif (
                        next_match.placeholder_seed_1 == match.placeholder_seed_2
                        and next_match.team_1 is None
                    ):
                        next_match.team_1 = teams_by_id[
                            tournament.current_seeding[str(next_match.placeholder_seed_1)]
                        ]
                    elif (
                        next_match.placeholder_seed_2 == match.placeholder_seed_2
                        and next_match.team_2 is None
                    ):
                        next_match.team_2 = teams_by_id[
                            tournament.current_seeding[str(next_match.placeholder_seed_2)]
                        ]

                    if (
                        next_match.status == Match.Status.YET_TO_FIX
                        and next_match.team_1 is not None
                        and next_match.team_2 is not None
                    ):
                        next_match.status = Match.Status.SCHEDULED

                    next_match.save()

    if (
        Match.objects.filter(tournament=tournament_id)
        .exclude(status=Match.Status.COMPLETED)
        .count()
        == 0
    ):
        tournament.status = Tournament.Status.COMPLETED
        tournament.save()


@transaction.atomic
def update_tournament_spirit_rankings(tournament: Tournament) -> None:
    tournament = Tournament.objects.select_for_update().get(pk=tournament.pk)
    spirit_ranking: list[dict[str, int | float]] = []
    for team in tournament.teams.all():
        team_matches = Match.objects.filter(tournament=tournament).filter(
            Q(team_1=team) | Q(team_2=team)
        )
        points = 0.0
        self_points = 0.0
        matches_count = 0

        for match in team_matches:
            if match.team_1 is None or match.team_2 is None:
                continue

            if (
                match.team_1.id == team.id
                and match.spirit_score_team_1
                and match.self_spirit_score_team_1
            ):
                points += float(match.spirit_score_team_1.total)
                self_points += float(match.self_spirit_score_team_1.total)

                matches_count += 1
            elif (
                match.team_2.id == team.id
                and match.spirit_score_team_2
                and match.self_spirit_score_team_2
            ):
                points += float(match.spirit_score_team_2.total)
                self_points += float(match.self_spirit_score_team_2.total)

                matches_count += 1

        # Rounded by rank_spirit_scores, after ranking.
        spirit_ranking.append(
            {
                "team_id": team.id,
                "points": points / matches_count if matches_count > 0 else points,
                "self_points": self_points / matches_count if matches_count > 0 else self_points,
            }
        )

    tournament.spirit_ranking = rank_spirit_scores(spirit_ranking, tournament.current_seeding)
    tournament.save(update_fields=["spirit_ranking"])


def can_manage_tournament(user: User, tournament: Tournament) -> bool:
    """Staff may manage any tournament; directors only the ones they are assigned to."""
    if not getattr(user, "is_authenticated", False):
        return False
    if user.is_staff:
        return True
    return tournament.directors.filter(pk=user.pk).exists()


def can_access_tournament_agent(user: User) -> bool:
    """Catalog and agent entry: staff, or anyone assigned as a director somewhere."""
    if not getattr(user, "is_authenticated", False):
        return False
    if user.is_staff:
        return True
    return Tournament.objects.filter(directors=user).exists()


def user_tournament_teams(tournament: Tournament, user: User) -> tuple[int | None, set[int]]:
    player_team_id = 0
    admin_team_ids: set[int] = set()

    try:
        player = user.player_profile
    except Player.DoesNotExist:
        return player_team_id, admin_team_ids

    if tournament.use_uc_registrations:
        if player.ultimate_central_id is None:
            return player_team_id, admin_team_ids

        registrations = UCRegistration.objects.filter(
            event=tournament.event, person_id=player.ultimate_central_id
        )

        for reg in registrations:
            is_player = PLAYER_ROLE in reg.roles
            is_admin = any(role in reg.roles for role in ROLES_ELIGIBLE_TO_SUBMIT_SCORES)

            if is_player:
                player_team_id = reg.team.id

            if is_admin:
                admin_team_ids.add(reg.team.id)

        return player_team_id, admin_team_ids

    else:
        registrations = Registration.objects.filter(event=tournament.event, player=player)

        for reg in registrations:
            if reg.is_playing:
                player_team_id = reg.team.id

            reg_role_name = Registration.Role._value2member_map_[reg.role].label.lower()  # type: ignore[attr-defined]
            is_admin = reg_role_name in ROLES_ELIGIBLE_TO_SUBMIT_SCORES
            if is_admin:
                admin_team_ids.add(reg.team.id)

        return player_team_id, admin_team_ids


def is_submitted_scores_equal(match: Match) -> bool:
    if match.suggested_score_team_1 is None or match.suggested_score_team_2 is None:
        return False

    return (
        match.suggested_score_team_1.score_team_1 == match.suggested_score_team_2.score_team_1
        and match.suggested_score_team_1.score_team_2 == match.suggested_score_team_2.score_team_2
    )


class SpiritScoreError(ValueError):
    pass


def _nominee_on_roster(
    tournament: Tournament, team_id: int, raw_id: str, label: str, saved_id: int | None
) -> int:
    try:
        nominee_id = int(raw_id)
    except ValueError:
        raise SpiritScoreError(f"{label}: {raw_id!r} is not a valid player id") from None

    if nominee_id == saved_id:
        return nominee_id

    if tournament.use_uc_registrations:
        on_roster = UCRegistration.objects.filter(
            event=tournament.event, team_id=team_id, person_id=nominee_id
        ).exists()
    else:
        on_roster = Registration.objects.filter(
            event=tournament.event, team_id=team_id, player_id=nominee_id
        ).exists()
    if not on_roster:
        raise SpiritScoreError(f"{label}: player {nominee_id} is not on the roster of the team")
    return nominee_id


def create_spirit_scores(
    spirit_score: SpiritScoreUpdateSchema,
    tournament: Tournament,
    team_id: int,
    replacing: SpiritScore | None = None,
) -> SpiritScore:
    """Save the spirit score about `team_id`.

    A new MVP or MSP must be on that team's roster; one `replacing` already
    holds is kept as is, since the roster may have changed since.
    """
    score = SpiritScore(
        rules=spirit_score.rules,
        fouls=spirit_score.fouls,
        fair=spirit_score.fair,
        positive=spirit_score.positive,
        communication=spirit_score.communication,
        total=(
            spirit_score.rules
            + spirit_score.fouls
            + spirit_score.fair
            + spirit_score.positive
            + spirit_score.communication
        ),
        comments=spirit_score.comments if spirit_score.comments else None,
    )

    def saved(field: str) -> int | None:
        if replacing is None:
            return None
        return getattr(
            replacing, f"{field}_id" if tournament.use_uc_registrations else f"{field}_v2_id"
        )

    nominees = {
        label: _nominee_on_roster(
            tournament, team_id, raw_id, label, saved(label.removesuffix("_id"))
        )
        for label, raw_id in (("mvp_id", spirit_score.mvp_id), ("msp_id", spirit_score.msp_id))
        if raw_id
    }

    for label, nominee_id in nominees.items():
        field = label.removesuffix("_id")
        if tournament.use_uc_registrations:
            setattr(score, field, UCPerson.objects.get(id=nominee_id))
            with contextlib.suppress(Player.DoesNotExist):
                setattr(score, f"{field}_v2", Player.objects.get(ultimate_central_id=nominee_id))
        else:
            setattr(score, f"{field}_v2", Player.objects.get(id=nominee_id))

    score.save()
    return score


def get_default_rules() -> str:
    module_dir = os.path.dirname(__file__)
    file_path = os.path.join(module_dir, os.pardir, "templates", "rules_default.md")

    with open(file_path) as data_file:
        data = data_file.read()

    return data


# Helper Functions #####################


def calculate_head_to_head_stats(
    result1: dict[str, int], result2: dict[str, int], tournament_id: int
) -> tuple[dict[int, int], dict[int, int], dict[int, int]]:
    matches = Match.objects.filter(
        Q(
            team_1=result1["id"],
            team_2=result2["id"],
            tournament=tournament_id,
            status=Match.Status.COMPLETED,
        )
        | Q(
            team_2=result1["id"],
            team_1=result2["id"],
            tournament=tournament_id,
            status=Match.Status.COMPLETED,
        )
    )

    wins = {result1["id"]: 0, result2["id"]: 0}
    goal_diff = {result1["id"]: 0, result2["id"]: 0}  # Goal Diff
    goal_for = {result1["id"]: 0, result2["id"]: 0}  # Goals For

    for match in matches:
        if match.team_1 is None or match.team_2 is None:
            continue

        if match.team_1.id == result1["id"]:
            if match.score_team_1 > match.score_team_2:
                wins[result1["id"]] += 1
            elif match.score_team_2 > match.score_team_1:
                wins[result2["id"]] += 1

            goal_diff[result1["id"]] += match.score_team_1 - match.score_team_2
            goal_diff[result2["id"]] += match.score_team_2 - match.score_team_1

            goal_for[result1["id"]] += match.score_team_1
            goal_for[result2["id"]] += match.score_team_2
        else:
            if match.score_team_2 > match.score_team_1:
                wins[result1["id"]] += 1
            elif match.score_team_1 > match.score_team_2:
                wins[result2["id"]] += 1

            goal_diff[result1["id"]] += match.score_team_2 - match.score_team_1
            goal_diff[result2["id"]] += match.score_team_1 - match.score_team_2

            goal_for[result1["id"]] += match.score_team_2
            goal_for[result2["id"]] += match.score_team_1

    return wins, goal_diff, goal_for


def create_bracket_sequence_matches(
    tournament: Tournament, bracket: Bracket, start: int, end: int, seq_num: int
) -> None:
    for i in range(((end - start) + 1) // 2):
        seed_1 = start + i
        seed_2 = end - i

        match = Match(
            name=get_bracket_match_name(start, end, seed_1, seed_2),
            tournament=tournament,
            bracket=bracket,
            sequence_number=seq_num,
            placeholder_seed_1=seed_1,
            placeholder_seed_2=seed_2,
        )

        match.save()

    if end - start > 1:
        create_bracket_sequence_matches(
            tournament, bracket, start, start + (((end - start) + 1) // 2) - 1, seq_num + 1
        )
        create_bracket_sequence_matches(
            tournament, bracket, start + (((end - start) + 1) // 2), end, seq_num + 1
        )


def rank_spirit_scores(
    scores: list[dict[str, int | float]],
    final_standings: dict[str, int] | None = None,
) -> list[dict[str, int | float]]:
    """Rank by average spirit score, ties broken by final placement.

    final_standings is current_seeding, {position: team_id}. Unplaced teams sort last.
    """
    placement: dict[int, int] = {
        int(team_id): int(position) for position, team_id in (final_standings or {}).items()
    }
    unplaced = len(placement) + 1

    def rank_key(score: dict[str, int | float]) -> tuple[float, int]:
        # Six decimals so float noise cannot pre-empt the placement tie-break.
        return (
            -round(float(score["points"]), 6),
            placement.get(int(score["team_id"]), unplaced),
        )

    ranked = sorted(scores, key=rank_key)
    for position, score in enumerate(ranked, start=1):
        score["rank"] = position
        score["points"] = round(float(score["points"]), 2)
        # Migration 0039 predates self_points.
        if "self_points" in score:
            score["self_points"] = round(float(score["self_points"]), 2)

    return ranked


def get_power_pool_results(
    pool: Pool, tournament_seeding: dict[Any, int]
) -> tuple[dict[int, dict[str, Any]], dict[Any, int]]:
    """Rank a power pool afresh from all its completed games.

    Every result can move every rating, so nothing is carried over from the last
    ranking. Exact ties on rating go through rank_by_power's steps, ending with the
    pool's lot; each row says which step put it above the team below, if any.
    """
    seed_team = sorted((int(seed), int(team)) for seed, team in pool.initial_seeding.items())
    teams = [team for _, team in seed_team]
    games = list(
        Match.objects.filter(
            pool=pool, status=Match.Status.COMPLETED, team_1__isnull=False, team_2__isnull=False
        ).values_list("team_1_id", "team_2_id", "score_team_1", "score_team_2")
    )
    ratings = power_ratings(games, teams)
    scheduled = _teams_with_games(pool)

    rows: dict[int, dict[str, Any]] = {
        team: {"wins": 0, "losses": 0, "draws": 0, "GF": 0, "GA": 0} for team in teams
    }
    for team_1, team_2, score_1, score_2 in games:
        for team, scored, conceded in ((team_1, score_1, score_2), (team_2, score_2, score_1)):
            row = rows[team]
            row["GF"] += scored
            row["GA"] += conceded
            row["wins" if scored > conceded else "losses" if scored < conceded else "draws"] += 1

    lots = {int(team): lot for team, lot in (pool.lots or {}).items()}
    ranked, reasons = rank_by_power(
        games, [team for team in teams if team in scheduled], ratings, lots
    )
    # No-shows (no games left) go last for that, not on a tie-break; by lot among themselves.
    absent = sorted(
        (team for team in teams if team not in scheduled),
        key=lambda team: (lots.get(team, len(teams) + 1), teams.index(team)),
    )

    results: dict[int, dict[str, Any]] = {}
    for rank, team in enumerate(ranked + absent, start=1):
        rating = round_half_up(ratings[team]["rating"])
        avg_diff = round_half_up(ratings[team]["avg_diff"])
        results[team] = {
            "rank": rank,
            **rows[team],
            "rating": rating,
            "avg_diff": avg_diff,
            # Shown as rating = opp_rating + avg_diff, so the rounded parts must add up.
            "opp_rating": round(rating - avg_diff, 2),
            # Shown where two ratings round the same, so the order is never a mystery.
            "rating_exact": round_half_up(ratings[team]["rating"], 6),
            "lot": lots.get(team),
            "tie_break": reasons.get(team),
        }
        tournament_seeding[str(seed_team[rank - 1][0])] = team
    return results, tournament_seeding


def _teams_with_games(pool: Pool) -> set[int]:
    pairs = Match.objects.filter(pool=pool, team_1__isnull=False, team_2__isnull=False)
    return {team for pair in pairs.values_list("team_1_id", "team_2_id") for team in pair}


def rank_power_pool(pool: Pool, tournament: Tournament, *, only_unranked: bool = False) -> None:
    """Rank a power pool from its completed games, once they link every team with games.

    Teams that haven't met, directly or through common opponents, can't be compared,
    so until then the pool keeps its starting rows. Once every game is in it is ranked
    regardless. With only_unranked, a pool that already has a ranking is left alone: by
    then the brackets may have moved the seeds it wrote.
    """
    matches = Match.objects.filter(pool=pool)
    if not matches.exists():
        return
    if only_unranked and all("rating" in row for row in pool.results.values()):
        return
    # A team with no games left (a no-show) has no one to be linked to.
    teams = sorted(_teams_with_games(pool))
    played = matches.filter(status=Match.Status.COMPLETED).values_list("team_1_id", "team_2_id")
    finished = not matches.exclude(status=Match.Status.COMPLETED).exists()
    if finished or len(connected_groups(teams, played)) == 1:
        pool.results, tournament.current_seeding = get_power_pool_results(
            pool, tournament.current_seeding
        )
    elif all("rating" in row for row in pool.results.values()):
        # A deleted game split the teams again: back to the starting rows.
        _, pool.results = _seeded_results(tournament, sorted(map(int, pool.initial_seeding)))
        tournament.current_seeding.update(pool.initial_seeding)
    else:
        return
    pool.save(update_fields=["results"])
    tournament.save(update_fields=["current_seeding"])


@transaction.atomic
def delete_match_keeping_ranking(match: Match, *, completed_too: bool) -> bool:
    """Delete `match`, keeping its power pool's ranking in step.

    False, deleting nothing, when it is completed and completed_too is off. Raises
    Match.DoesNotExist when it was deleted meanwhile.
    """
    # Lock as score entry does, tournament then pool, so a score saved meanwhile
    # is counted, not overwritten by a ranking made without it.
    tournament = Tournament.objects.select_for_update().get(pk=match.tournament_id)
    pool = match.pool_id and Pool.objects.select_for_update().get(pk=match.pool_id)
    match.refresh_from_db(fields=["status"])  # a score may have come in meanwhile
    if match.status == Match.Status.COMPLETED and not completed_too:
        return False
    finished = (
        pool and not Match.objects.filter(pool=pool).exclude(status=Match.Status.COMPLETED).exists()
    )
    match.delete()
    # Before the start there is nothing to rank or fill, and populate_fixtures would
    # mark a tournament with no games left as completed. Once every game is in it
    # already is, and a played game gone still moves the ratings.
    started = tournament.status in (Tournament.Status.LIVE, Tournament.Status.COMPLETED)
    if pool and pool.ranking == Pool.Ranking.POWER and started:
        # A played game gone moves every rating. Mid-phase that's a re-rank; once the
        # phase is over, only until a placement game starts, as a correction would.
        if match.status == Match.Status.COMPLETED and not finished:
            rank_power_pool(pool, tournament)
        elif match.status == Match.Status.COMPLETED and not _placement_started(tournament):
            _rerank_and_reseed(pool, tournament)
            return True
        # The last game of a power pool can go unplayed: rank the pool, fill brackets.
        populate_fixtures(tournament.id)
    return True


def _placement_matches(tournament: Tournament) -> QuerySet[Match]:
    return Match.objects.filter(tournament=tournament).filter(
        Q(bracket__isnull=False) | Q(cross_pool__isnull=False) | Q(position_pool__isnull=False)
    )


def score_correction_problem(match: Match) -> str | None:
    """Why `match`'s score can't be corrected now, or None if it can."""
    if match.pool is None or match.pool.ranking != Pool.Ranking.POWER:
        return "Only a Power Ranking Phase game's score can be corrected"
    if match.status != Match.Status.COMPLETED:
        return "This game has no final score yet, so enter its score as usual"
    if _placement_started(match.tournament):
        return "The Placement Bracket Phase has started, so Power Ranking scores can't be changed"
    return None


def _placement_started(tournament: Tournament) -> bool:
    return (
        _placement_matches(tournament)
        .filter(
            Q(status=Match.Status.COMPLETED)
            | Q(suggested_score_team_1__isnull=False)
            | Q(suggested_score_team_2__isnull=False)
            | Q(score_team_1__gt=0)
            | Q(score_team_2__gt=0)
            | Q(stats__isnull=False)
            # Spirit saved on a game ties it to its teams, as a score does.
            | Q(spirit_score_team_1__isnull=False)
            | Q(spirit_score_team_2__isnull=False)
            | Q(self_spirit_score_team_1__isnull=False)
            | Q(self_spirit_score_team_2__isnull=False)
        )
        .exists()
    )


@transaction.atomic
def correct_power_pool_score(match: Match, team_1_score: int, team_2_score: int) -> str | None:
    """Correct a finished Power Ranking game before the Placement Bracket Phase starts.

    Re-ranks the pool and re-seeds the first placement games. Returns why it can't, or
    None once done. Raises Match.DoesNotExist when the match was deleted meanwhile.
    """
    tournament = Tournament.objects.select_for_update().get(pk=match.tournament_id)
    pool = match.pool_id and Pool.objects.select_for_update().get(pk=match.pool_id)
    match.refresh_from_db()
    problem = score_correction_problem(match)
    if problem or not pool:
        return problem

    match.score_team_1, match.score_team_2 = team_1_score, team_2_score
    match.save(update_fields=["score_team_1", "score_team_2"])
    _rerank_and_reseed(pool, tournament)
    match.refresh_from_db()
    return None


def _rerank_and_reseed(pool: Pool, tournament: Tournament) -> None:
    """Rank a finished power pool again and refill the unstarted placement games."""
    rank_power_pool(pool, tournament)
    # populate_fixtures only fills empty places, so empty the ones the old ranking filled;
    # a game missing a team waits to be fixed again (none has started, see the caller).
    seeds = list(map(int, pool.initial_seeding))
    placement = _placement_matches(tournament)
    waiting = Match.Status.YET_TO_FIX
    placement.filter(placeholder_seed_1__in=seeds).update(team_1=None, status=waiting)
    placement.filter(placeholder_seed_2__in=seeds).update(team_2=None, status=waiting)
    for bracket in Bracket.objects.filter(tournament=tournament):
        bracket.initial_seeding = dict.fromkeys(bracket.initial_seeding, 0)
        bracket.current_seeding = dict.fromkeys(bracket.current_seeding, 0)
        bracket.save(update_fields=["initial_seeding", "current_seeding"])
    for position_pool in PositionPool.objects.filter(tournament=tournament):
        position_pool.initial_seeding = dict.fromkeys(position_pool.initial_seeding, 0)
        position_pool.results = {}
        position_pool.save(update_fields=["initial_seeding", "results"])
    CrossPool.objects.filter(tournament=tournament).update(initial_seeding={}, current_seeding={})
    populate_fixtures(tournament.id)


def update_for_pool_or_position_pool(match: Match, pool: Pool | PositionPool) -> None:
    pool = type(pool).objects.select_for_update().get(pk=pool.pk)
    if isinstance(pool, Pool) and pool.ranking == Pool.Ranking.POWER:
        rank_power_pool(pool, match.tournament)
        return

    results = pool.results
    results = {int(k): v for k, v in results.items()}

    pool_seeding_list = list(map(int, pool.initial_seeding.keys()))
    pool_seeding_list.sort()
    tournament_seeding = match.tournament.current_seeding

    new_results, new_tournament_seeding = get_new_pool_results(
        results, match, pool_seeding_list, tournament_seeding
    )

    pool.results = new_results
    pool.save(update_fields=["results"])

    match.tournament.current_seeding = new_tournament_seeding
    match.tournament.save()


def update_for_swiss_round(match: Match, swiss_round: SwissRound) -> None:
    swiss_round = SwissRound.objects.select_for_update().get(pk=swiss_round.pk)
    results = swiss_round.results
    results = {int(k): v for k, v in results.items()}

    pool_seeding_list = list(map(int, swiss_round.initial_seeding.keys()))
    pool_seeding_list.sort()
    tournament_seeding = match.tournament.current_seeding

    new_results, new_tournament_seeding = get_new_swiss_results(
        results, match, pool_seeding_list, tournament_seeding
    )

    swiss_round.results = new_results
    swiss_round.save(update_fields=["results"])

    match.tournament.current_seeding = new_tournament_seeding
    match.tournament.save()


def update_for_bracket_or_cross_pool(
    match: Match, bracket_or_cross_pool: Bracket | CrossPool
) -> None:
    bracket_or_cross_pool = (
        type(bracket_or_cross_pool).objects.select_for_update().get(pk=bracket_or_cross_pool.pk)
    )
    seeding = bracket_or_cross_pool.current_seeding
    bracket_or_cross_pool.current_seeding = get_new_bracket_seeding(seeding, match)
    bracket_or_cross_pool.save(update_fields=["current_seeding"])

    tournament_seeding = match.tournament.current_seeding
    match.tournament.current_seeding = get_new_bracket_seeding(tournament_seeding, match)
    match.tournament.save()


def validate_seeds_and_teams(
    tournament: Tournament, seeding: dict[int, int]
) -> tuple[bool, validation_error_dict]:
    incoming_seeds = seeding.keys()
    incoming_teams = seeding.values()

    tournament_team_ids = tournament.teams.all().values_list("id", flat=True)

    seeds = range(1, len(tournament_team_ids) + 1)

    valid_seeds_and_teams = True
    errors = {}

    # incoming seeding list should be equal to range(len(roster_size))
    missing_seeds = set(seeds) - set(incoming_seeds)
    if missing_seeds:
        valid_seeds_and_teams = False
        errors["missing_seeds"] = list(missing_seeds)

    # Seeds must be an integer between 1 and {roster_size}
    wrong_seeds = set(incoming_seeds) - set(seeds)
    if wrong_seeds:
        valid_seeds_and_teams = False
        errors["wrong_seeds"] = list(wrong_seeds)

    # incoming teams list should be same as rostered teams list
    missing_teams = set(tournament_team_ids) - set(incoming_teams)
    if missing_teams:
        errors["missing_teams"] = list(missing_teams)
        valid_seeds_and_teams = False

    # all teams in the update should belong to the roster
    wrong_teams = set(incoming_teams) - set(tournament_team_ids)
    if wrong_teams:
        valid_seeds_and_teams = False
        errors["wrong_teams"] = list(wrong_teams)

    # same team cannot be in 2 different seeds
    duplicate_teams: list[int] = [
        team for team, occurence in Counter(incoming_teams).items() if occurence > 1
    ]
    if duplicate_teams:
        valid_seeds_and_teams = False
        errors["duplicate_teams"] = duplicate_teams

    return valid_seeds_and_teams, errors


def validate_new_pool(
    tournament: Tournament, new_pool: set[int]
) -> tuple[bool, validation_error_dict]:
    # same seed shouldn't be added in multiple pools
    other_pools_in_tournament = Pool.objects.filter(tournament=tournament).values_list(
        "initial_seeding", flat=True
    )
    already_present_seeds: set[int] = set()
    for pool in other_pools_in_tournament:
        already_present_seeds.update(
            map(int, pool.keys())
        )  # Pool.initial_seeding : dict[seed(str), team_id(int)]. Convert seeds from str to ints

    # Also check seeds used in Swiss rounds
    swiss_rounds = SwissRound.objects.filter(tournament=tournament).values_list(
        "initial_seeding", flat=True
    )
    for swiss_seeding in swiss_rounds:
        already_present_seeds.update(map(int, swiss_seeding.keys()))

    repeated_seeds_in_new_pool = already_present_seeds.intersection(new_pool)
    # the seed shouldn't negative, 0 or more than roster size

    num_teams_in_tournament = tournament.teams.all().values_list("id", flat=True).count()

    invalid_seeds = list(filter(lambda seed: not 1 <= seed <= num_teams_in_tournament, new_pool))
    valid_pool = True
    errors = {}

    if repeated_seeds_in_new_pool:
        errors["repeated_seeds_in_new_pool"] = list(repeated_seeds_in_new_pool)
        valid_pool = False
    if invalid_seeds:
        errors["invalid_seeds"] = invalid_seeds
        valid_pool = False

    return valid_pool, errors


def as_match_time(value: datetime.datetime) -> datetime.datetime:
    """Put a match time into the one frame the whole product reads it in.

    Match times are wall-clock: the digits a staff member types are the digits
    everyone sees, wherever they are. That is why every screen formats them with
    `timeZone: "UTC"` — the zone is a container, not a conversion.

    So a naive value is labelled with the project's time zone and left otherwise
    alone, and an offset that would move the digits is refused rather than
    silently shifting the match. `<input type="datetime-local">` cannot express
    one, so accepting one from anywhere else would be the one way two writers
    could disagree about the same wall-clock time.
    """
    if timezone.is_naive(value):
        return timezone.make_aware(value)
    if value.utcoffset() != datetime.timedelta(0):
        raise ValueError(
            f"Match times are wall-clock and stored as UTC; {value.isoformat()} "
            "carries an offset that would shift it. Send the time without one."
        )
    return value


def parse_match_time(value: str) -> datetime.datetime:
    """`as_match_time` for the ISO strings the API and the agent exchange."""
    parsed = parse_datetime(value)
    if parsed is None:
        raise ValueError(f"Invalid datetime: {value}")
    return as_match_time(parsed)


def validate_bracket_name(
    tournament: Tournament, name: str
) -> tuple[bool, message_response | None]:
    """Bracket names must be seed ranges like '1-8' spanning an even seed count.

    Odd-sized ranges would silently create no matches (create_bracket_matches
    only handles even sizes), and non-numeric names crash seed parsing.
    """
    expected_parts = 2
    parts = name.split("-")
    if len(parts) != expected_parts or not all(part.isdigit() for part in parts):
        return False, {"message": "Bracket name must be a seed range like '1-8' or '9-16'"}

    start, end = int(parts[0]), int(parts[1])
    if start < 1 or end <= start:
        return False, {
            "message": f"Bracket name '{name}' is not a valid seed range: "
            "the first seed must be 1 or higher and lower than the last seed"
        }

    if ((end - start) + 1) % 2 != 0:
        return False, {
            "message": f"Bracket '{name}' spans an odd number of seeds "
            f"({(end - start) + 1}); brackets need an even seed count. "
            "Use a position pool for the leftover seeds instead."
        }

    # A bracket over seeds nobody holds produces matches that can never be
    # filled, the same way validate_new_pool refuses out-of-range pool seeds.
    num_teams = tournament.teams.all().count()
    if end > num_teams:
        return False, {
            "message": f"Bracket '{name}' reaches seed {end}, but only {num_teams} "
            f"{'team is' if num_teams == 1 else 'teams are'} registered for this "
            "tournament"
        }

    # Last, because it is the least informative of the four: the name has to fit
    # the column, and hitting the database to find that out is a 500.
    max_length = Bracket._meta.get_field("name").max_length
    if max_length is not None and len(name) > max_length:
        return False, {"message": f"Bracket name '{name}' is longer than {max_length} characters"}

    return True, None


def seed_keys(seeding: Any) -> list[int]:
    if not isinstance(seeding, dict):
        return []
    return [int(key) for key in seeding if str(key).isdigit()]


def seed_ceiling(tournament: Tournament, match: Match) -> int:
    """The highest seed `match`'s stage could hold."""
    ceiling = tournament.teams.count() or 0
    seeding = tournament.current_seeding or tournament.initial_seeding or {}
    keys = seed_keys(seeding)
    if keys:
        ceiling = max(ceiling, *keys)
    qs = Match.objects.filter(tournament=tournament)
    if match.bracket_id:
        qs = qs.filter(bracket_id=match.bracket_id)
        if match.bracket is not None:
            keys = seed_keys(match.bracket.initial_seeding)
            if keys:
                ceiling = max(ceiling, *keys)
    elif match.pool_id:
        qs = qs.filter(pool_id=match.pool_id)
    elif match.cross_pool_id:
        qs = qs.filter(cross_pool_id=match.cross_pool_id)
    elif match.position_pool_id:
        qs = qs.filter(position_pool_id=match.position_pool_id)
    elif match.swiss_round_id:
        qs = qs.filter(swiss_round_id=match.swiss_round_id)
    for row in qs.only("placeholder_seed_1", "placeholder_seed_2"):
        ceiling = max(ceiling, row.placeholder_seed_1, row.placeholder_seed_2)
    return max(ceiling, 1)


def round_matches(tournament: Tournament, match: Match) -> QuerySet[Match]:
    """The other matches in `match`'s stage and round."""
    qs = Match.objects.filter(tournament=tournament, sequence_number=match.sequence_number)
    if match.bracket_id:
        return qs.filter(bracket_id=match.bracket_id)
    if match.pool_id:
        return qs.filter(pool_id=match.pool_id)
    if match.cross_pool_id:
        return qs.filter(cross_pool_id=match.cross_pool_id)
    if match.position_pool_id:
        return qs.filter(position_pool_id=match.position_pool_id)
    if match.swiss_round_id:
        return qs.filter(swiss_round_id=match.swiss_round_id)
    return qs.none()


MATCH_STAGES: dict[str, tuple[Any, str]] = {
    "pool": (Pool, "pool"),
    "bracket": (Bracket, "bracket"),
    "cross_pool": (CrossPool, "cross pool"),
    "position_pool": (PositionPool, "position pool"),
    "swiss_round": (SwissRound, "Swiss group"),
}


def new_match(
    tournament: Tournament,
    *,
    stage: str,
    stage_id: int,
    sequence_number: int,
    seed_1: int,
    seed_2: int,
    time: datetime.datetime | None = None,
    field: TournamentField | None = None,
) -> Match:
    """One match for one of this tournament's stages, checked but not saved.

    Raises ValueError when the stage isn't this tournament's or a seed can't play in it.
    """
    if min(seed_1, seed_2, sequence_number) < 1:
        raise ValueError("Seeds and the round number start at 1.")
    model, label = MATCH_STAGES.get(stage, (None, ""))
    found = model.objects.filter(id=stage_id, tournament=tournament).first() if model else None
    if found is None:
        raise ValueError("Stage does not exist")
    live = tournament.status == Tournament.Status.LIVE
    games = Match.objects.filter(**{stage: found})
    # Live, only a later round's lost slot comes back: pairing fills it when that round starts.
    restoring_swiss = live and stage == "swiss_round"
    full = len(found.initial_seeding) // 2
    if restoring_swiss and sequence_number <= found.current_round:
        paired = f"Round {sequence_number} of Swiss group {found.name} is already paired"
        # Pairing and rerun_swiss_round only fill existing slots, so a deleted one stays gone.
        if games.filter(sequence_number=sequence_number).count() < full:
            raise ValueError(
                f"{paired}, and a game deleted from a paired round can't be added back, so "
                "the teams left without a game sit out this round."
            )
        raise ValueError(f"{paired}, so no game can be added to it.")
    if restoring_swiss and games.filter(sequence_number=sequence_number).count() >= full:
        raise ValueError(
            f"Round {sequence_number} of Swiss group {found.name} already has all its games."
        )
    if (
        live
        and stage in ("pool", "position_pool")
        and games.exists()
        and not games.exclude(status=Match.Status.COMPLETED).exists()
    ):
        raise ValueError(
            f"Every game in {label} {found.name} is finished, and later stages may already be "
            "filled from its ranking, so no game can be added to it."
        )
    if seed_1 == seed_2:
        raise ValueError("A match needs two different seeds.")
    match = Match(
        tournament=tournament,
        sequence_number=sequence_number,
        time=time,
        field=field,
        placeholder_seed_1=seed_1,
        placeholder_seed_2=seed_2,
    )
    setattr(match, stage, found)
    # A cross pool's seeding stays empty until the stages before it finish.
    held = seed_keys(found.initial_seeding) if stage != "cross_pool" else None
    ceiling = seed_ceiling(tournament, match) if held is None else 0
    for seed in (seed_1, seed_2):
        if held is not None and seed not in held:
            raise ValueError(f"Seed {seed} is not in {label} {found.name}")
        if held is None and seed > ceiling:
            raise ValueError(f"Seed {seed} is out of range (1-{ceiling})")
    # Swiss and brackets play each seed once a round; cross pools go unchecked, as in bulk.
    # A restored Swiss slot's seeds are placeholders that pairing overwrites.
    if stage == "bracket" or (stage == "swiss_round" and not restoring_swiss):
        taken = {
            seed
            for row in round_matches(tournament, match)
            for seed in (row.placeholder_seed_1, row.placeholder_seed_2)
        }
        # Going live gives an odd group's last seed the round 1 bye (assign_swiss_round_teams).
        bye = max(held) if stage == "swiss_round" and held and len(held) % 2 else None
        for seed in (seed_1, seed_2):
            if sequence_number == 1 and seed == bye:
                raise ValueError(
                    f"Seed {seed} has the round 1 bye in Swiss group {found.name}, "
                    "so it can't play in round 1."
                )
            if seed in taken:
                raise ValueError(
                    f"Seed {seed} already plays in round {sequence_number} of this stage."
                )
    # A round past the stage's last never fills, so the tournament could never finish.
    rounds = None
    if stage == "swiss_round":
        rounds = found.num_rounds
    elif stage == "bracket":
        # The bracket builder makes ceil(log2 n) rounds, even after games are deleted.
        last = Match.objects.filter(bracket=found).aggregate(last=Max("sequence_number"))["last"]
        rounds = max(last or 0, math.ceil(math.log2(len(found.initial_seeding))))
    if rounds is not None and sequence_number > rounds:
        raise ValueError(f"The round can be 1 to {rounds} in {label} {found.name}.")
    if live and not restoring_swiss:
        # Going live filled only the games that existed then.
        seeding = found.initial_seeding
        if stage in ("bracket", "cross_pool"):
            # Their seeding moves as games finish: it holds these seeds' teams once
            # every earlier round of the stage is played.
            earlier = Match.objects.filter(**{stage: found}, sequence_number__lt=sequence_number)
            done = not earlier.exclude(status=Match.Status.COMPLETED).exists()
            seeding = found.current_seeding if done else {}
        team_1, team_2 = (int(seeding.get(str(seed)) or 0) for seed in (seed_1, seed_2))
        if team_1 and team_2:
            match.team_1_id, match.team_2_id = team_1, team_2
            match.status = Match.Status.SCHEDULED
    low, high = sorted((seed_1, seed_2))
    if stage == "bracket":
        seeds = sorted(seed_keys(found.initial_seeding))
        match.name = get_bracket_match_name(start=seeds[0], end=seeds[-1], seed_1=low, seed_2=high)
    elif stage == "cross_pool":
        match.name = "Cross Pool"
    elif stage == "swiss_round":
        match.name = f"Swiss {found.name} R{sequence_number}"
    else:
        match.name = f"{found.name}{low} v {found.name}{high}"
    return match


def add_match(
    tournament: Tournament,
    *,
    stage: str,
    stage_id: int,
    sequence_number: int,
    seed_1: int,
    seed_2: int,
    time: datetime.datetime | None = None,
    field: TournamentField | None = None,
) -> Match:
    """One match added by hand to one of this tournament's stages.

    Raises ValueError as new_match does, or when the field already has a game at that time.
    """
    try:
        with transaction.atomic():
            # Two adds at once could both pass the round's checks, such as its game count.
            locked = Tournament.objects.select_for_update().get(pk=tournament.pk)
            match = new_match(
                locked,
                stage=stage,
                stage_id=stage_id,
                sequence_number=sequence_number,
                seed_1=seed_1,
                seed_2=seed_2,
                time=time,
                field=field,
            )
            match.save()
    except IntegrityError as exc:
        if time is not None and field is not None:
            raise ValueError("That field already has a game at that time.") from exc
        raise ValueError("The match could not be saved.") from exc
    return match


def get_bracket_match_name(start: int, end: int, seed_1: int, seed_2: int) -> str:
    """Get type of bracket match (Quarter Finals, Semi Finals, Finals, Position match)"""

    position_match_bracket_size = 2
    semifinal_bracket_size = 4
    quarterfinal_bracket_size = 8

    bracket_size = (end - start) + 1
    seed = min(seed_1, seed_2)

    if bracket_size == position_match_bracket_size:
        if seed == 1:
            return "Finals"
        return f"{seed}{ordinal_suffix(seed)} Place"

    if bracket_size == semifinal_bracket_size:
        if 1 <= seed <= bracket_size:
            return "Semi Finals"
        else:
            return f"{start}-{end} Bracket"

    if bracket_size == quarterfinal_bracket_size:
        if 1 <= seed <= bracket_size:
            return "Quarter Finals"
        else:
            return f"{start}-{end} Bracket"

    return ""


def series_role(event: Event, team: Team, player: Player) -> str | None:
    """The role this person holds on the series roster, if any."""
    if not event.series:
        return None
    registration = SeriesRegistration.objects.filter(
        series=event.series, team=team, player=player
    ).first()
    return registration.role if registration is not None else None


def can_register_player_to_series_event(
    event: Event,
    team: Team,
    player: Player,
    *,
    playing: bool = True,
    pending: Sequence[Player] = (),
) -> tuple[bool, message_response | None]:
    """Whether `player` may join `team`'s roster. Off a series the event's own
    limits apply, and only when `playing`; on one the series role decides.
    `pending` are the playing players of the same batch already accepted, who take spots too."""
    if event.series:
        role = series_role(event, team, player)
        if role is None:
            return False, {
                "message": "Player is not part of series roster",
                "description": "Players need to be added to the series roster first, to be added to the tournament roster.",
                "action_name": "Series roster",
                "action_href": f"/series/{event.series.slug}/team/{team.slug}",
            }
        # Staff take no player spot, so none of the three caps applies to them.
        playing = is_playing_role(role)
    if not playing:
        return True, None

    rostered = Registration.objects.filter(event=event, team=team, is_playing=True)
    limit = event.roster_limit()
    if limit is not None and rostered.count() + len(pending) + 1 > limit:
        return False, {"message": f"You can only roster {limit} total players"}

    mu = player.match_up
    cap = event.roster_limit(mu)
    same = sum(p.match_up == mu for p in pending)
    if cap is not None and rostered.filter(player__match_up=mu).count() + same + 1 > cap:
        label = "male" if mu == player.MatchupTypes.MALE else "female"
        return False, {"message": f"You can only roster {cap} {label} players"}

    return True, None


def playing_roster_error(event: Event, team: Team, playing: bool = True) -> message_response | None:
    # Rostering here would skip paying the place's fee.
    if event.roster_fee(playing):
        return {
            "message": "This tournament has a player fee — add players from the team's registration page."
        }

    if not rostering_open(event, team):
        return {"message": "Rostering has closed, you can't roster players now !"}

    return None


def change_role(
    registration: Registration, role: str | None, is_playing: bool | None
) -> message_response | None:
    """Give `registration` `role` and `is_playing`, unsaved, as its team's admins
    may; or why they may not. On a series event the series role decides `is_playing`."""
    event, team = registration.event, registration.team
    if role:
        registration.role = role

    was_playing = registration.is_playing
    if event.series:
        # Same rule as adding: the series role decides, not the caller.
        registration.is_playing = is_playing_role(
            series_role(event, team, registration.player) or Role.DEFAULT
        )
    elif is_playing is not None:
        registration.is_playing = is_playing

    # Taking a playing spot here has to pass the same caps as being added to
    # one; otherwise staff could be rostered onto a full event and promoted.
    if registration.is_playing and not was_playing:
        if closed := playing_roster_error(event, team):
            return closed
        can_register, error = can_register_player_to_series_event(
            event=event, team=team, player=registration.player
        )
        if not can_register and error:
            return error

    return eligibility.check(registration.player, event, is_playing=registration.is_playing)


def roster_player(
    event: Event,
    team: Team,
    player: Player,
    *,
    role: str | None = None,
    is_playing: bool | None = None,
    caps: bool = True,
) -> tuple[Registration | None, message_response | None]:
    """Put someone on a team's roster for an event, if they may be. A swap
    passes caps=False: preview_swap judged the caps, and a team over its
    limit must still be able to swap."""
    if caps:
        can_register, error = can_register_player_to_series_event(
            event=event, team=team, player=player, playing=is_playing is not False
        )
        if not can_register and error:
            return None, error
    if event.series:
        # On a series event the spot follows the person's series role: staff
        # are rostered non-playing and cannot be made playing here.
        playing = is_playing_role(series_role(event, team, player) or Role.DEFAULT)
    else:
        playing = is_playing is not False

    error = eligibility.check(player, event, is_playing=playing)
    if error is not None:
        return None, error

    registration = Registration(event=event, team=team, player=player, is_playing=playing)
    if role:
        registration.role = role
    try:
        registration.save()
    except IntegrityError:
        return None, {"message": "Player already added to another team for this event"}
    return registration, None
