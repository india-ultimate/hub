"""Which stages must finish before a stage may start.

Pools and Swiss rounds feed everything after them. A cross pool holds back only
the brackets and position pools that take one of its seeds, so a bracket the
play-in does not feed can run before it or beside it.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from server.tournament.models import Bracket, Match, PositionPool

StageKey = tuple[str, int | None]

FEEDERS = ("pool", "swiss_round")


def stage_key(match: Match) -> StageKey:
    if match.pool_id:
        return ("pool", match.pool_id)
    if match.swiss_round_id:
        return ("swiss_round", match.swiss_round_id)
    if match.cross_pool_id:
        return ("cross_pool", match.cross_pool_id)
    if match.position_pool_id:
        return ("position_pool", match.position_pool_id)
    return ("bracket", match.bracket_id)


def blocking_keys(matches: Iterable[Match]) -> dict[StageKey, set[StageKey]]:
    matches = list(matches)
    keys = {stage_key(m) for m in matches}
    feeders = {k for k in keys if k[0] in FEEDERS}
    play_ins = {k for k in keys if k[0] == "cross_pool"}
    play_in_seeds = {
        seed
        for m in matches
        if m.cross_pool_id
        for seed in (m.placeholder_seed_1, m.placeholder_seed_2)
        if seed
    }
    stage_seeds: dict[StageKey, set[int]] = {}
    for kind, model in (("bracket", Bracket), ("position_pool", PositionPool)):
        ids = [k[1] for k in keys if k[0] == kind and k[1] is not None]
        for pk, seeding in model.objects.filter(id__in=ids).values_list("id", "initial_seeding"):
            stage_seeds[(kind, pk)] = {int(seed) for seed in seeding or {}}

    blockers: dict[StageKey, set[StageKey]] = {}
    for key in keys:
        if key[0] in FEEDERS:
            blockers[key] = set()
        elif key[0] == "cross_pool":
            blockers[key] = set(feeders)
        elif key[1] is None or stage_seeds.get(key, set()) & play_in_seeds:
            # A match with no stage row is held back like the old rule did.
            blockers[key] = feeders | play_ins
        else:
            blockers[key] = set(feeders)
    return blockers


def stage_tiers(blockers: dict[StageKey, set[StageKey]]) -> dict[StageKey, int]:
    """0 for a stage nothing holds back, else one more than its latest blocker."""
    tiers: dict[StageKey, int] = {}

    def tier(key: StageKey) -> int:
        if key not in tiers:
            tiers[key] = 1 + max((tier(b) for b in blockers.get(key, ())), default=-1)
        return tiers[key]

    for key in blockers:
        tier(key)
    return tiers


def stage_order_expectation(matches: Iterable[Match]) -> dict[str, Any]:
    """Each match's stage and each stage's blockers, as JSON, for the eval scorer."""
    matches = list(matches)

    def name(key: StageKey) -> str:
        return f"{key[0]}:{key[1]}"

    return {
        "match_stages": {m.id: name(stage_key(m)) for m in matches},
        "stage_blockers": {
            name(key): sorted(name(b) for b in blocked)
            for key, blocked in blocking_keys(matches).items()
        },
    }
