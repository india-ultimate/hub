"""The stage kinds a tournament is built from.

This is the one list in the package: the tool schemas advertise it, the reads
bucket matches by it, the snapshot tallies by it, and `services.proposals` applies
against it — so the kinds the model may name and the kinds that can be applied
cannot drift apart.

It lives in `domain` rather than beside the read tools because everything above
needs it and it depends on nothing but the tournament models. `tools.queries`
re-exports both names, so callers there are unaffected.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Any

from server.tournament.models import (
    Bracket,
    CrossPool,
    Pool,
    PositionPool,
    SwissRound,
)

# Stage kind -> the Match FK naming it.
STAGE_FIELDS = {
    "pool": "pool",
    "swiss": "swiss_round",
    "cross_pool": "cross_pool",
    "bracket": "bracket",
    "position_pool": "position_pool",
}

STAGE_MODELS: dict[str, Any] = {
    "pool": Pool,
    "swiss": SwissRound,
    "cross_pool": CrossPool,
    "bracket": Bracket,
    "position_pool": PositionPool,
}


def stage_label(stage: str, row: Any) -> str:
    """The stage as the standings page names it (stageLabel in groupVideos.mjs)."""
    if stage == "cross_pool":
        return "Cross Pool"
    if stage == "bracket":
        return "Bracket " + row.name.replace("-", "\u2013", 1)
    word = {"pool": "Pool", "position_pool": "Position Pool", "swiss": "Swiss"}[stage]
    return f"{word} {row.name}"


def emptied_stage(match: Any, deleting_ids: Collection[int]) -> tuple[str, str, int] | None:
    """(kind, label, id) of `match`'s stage if deleting `deleting_ids` empties it."""
    for stage, field in STAGE_FIELDS.items():
        row = getattr(match, field)
        if row is None:
            continue
        if type(match).objects.filter(**{field: row}).exclude(id__in=deleting_ids).exists():
            return None
        return stage, stage_label(stage, row), row.id
    return None


def emptied_stage_note(match: Any, deleting_ids: Collection[int]) -> str | None:
    """Tell the agent when deleting `deleting_ids` (still in the DB) empties a stage."""
    emptied = emptied_stage(match, deleting_ids)
    if emptied is None:
        return None
    stage, label, stage_id = emptied
    # An empty cross pool made populate_fixtures fill brackets mid-Swiss (#730).
    return (
        f"These deletes leave {label} with no matches. An empty stage can confuse "
        "fixture population. Tell staff, and offer to delete it with "
        f'propose_delete_stage(stage="{stage}", stage_id={stage_id}) (Hub\'s own '
        "agent has that tool if this client does not)."
    )
