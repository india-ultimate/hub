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


def emptied_stage_note(match: Any, *, deleting: bool) -> str | None:
    """Say so when `match` is the last one in its stage (`deleting`: it still exists)."""
    for stage, field in STAGE_FIELDS.items():
        stage_id = getattr(match, f"{field}_id")
        if stage_id:
            left = type(match).objects.filter(**{f"{field}_id": stage_id}).count()
            if left - (1 if deleting else 0) == 0:
                return (
                    f"That leaves {stage} #{stage_id} with no matches. An empty stage can "
                    f"confuse fixture population; suggest deleting it (propose_delete_stage"
                    f'(stage="{stage}", stage_id={stage_id}) in Hub\'s own agent, or ask staff).'
                )
    return None
