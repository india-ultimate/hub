"""Proposal tools: everything the agent can ask staff to approve.

Nothing here writes to the tournament. Each returns a pending `AgentProposal`;
`services.proposals` is what applies one once staff hit Confirm. Validation that
can be done at propose time belongs here, so staff are never shown a plan that
will only fail on Confirm.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from typing import Any

from django.utils import timezone

from server.core.models import Team
from server.tournament.models import Match, Pool, SwissRound, Tournament, TournamentField
from server.tournament.utils import (
    a_to_z,
    check_fixtures,
    new_match,
    parse_match_time,
    score_correction_problem,
)
from server.tournament_agent.domain.format import (
    bracket_match_plan,
    bracket_proposal_summary,
    canonical_stage_name,
    labeled_pool_defs,
    labeled_snake_pools,
    rewrite_sequential_pool_defs,
    sequential_pool_seed_error,
)
from server.tournament_agent.domain.stages import emptied_stage, emptied_stage_note
from server.tournament_agent.domain.validate import DEFAULT_MATCH_MINS
from server.tournament_agent.models import AgentProposal, ProposalStatus
from server.tournament_agent.tools.context import ToolContext, _safe
from server.tournament_agent.tools.queries import STAGE_FIELDS, STAGE_MODELS, match_queryset

MIN_POOLS = 2
MIN_TEAMS_PER_POOL = 2


def _ranking_and_fixtures(
    seeding: list[int], ranking: str, fixtures: list[list[int]] | None
) -> tuple[dict[str, Any], str, str] | str:
    """The payload's ranking and fixtures, the pool kind and a games note, or why not."""
    if ranking not in Pool.Ranking.values:
        return "ranking must be WIN (by wins) or PWR (Power Ranking)"
    try:
        pairs = [(int(a), int(b)) for a, b in fixtures or []]
        if fixtures:
            check_fixtures(seeding, pairs, ranking)
    except (TypeError, ValueError) as exc:
        return f"Those fixtures can't be used: {exc}"
    kind = "Power Ranking pool" if ranking == Pool.Ranking.POWER else "pool"
    teams = len(seeding)
    games = (
        f" ({len(pairs)} games)"
        if pairs
        else f" ({teams * (teams - 1) // 2} games, full round robin)"
    )
    return {"ranking": ranking, "fixtures": [list(pair) for pair in pairs]}, kind, games


def propose_pool_stage(
    ctx: ToolContext,
    pool_count: int,
    ranking: str = Pool.Ranking.WINS,
    fixtures: list[list[int]] | None = None,
    name: str | None = None,
) -> dict[str, Any]:
    """Propose the whole pool stage. Seeds are derived here, never by the model.

    `propose_create_pool` still exists for adding one pool to an event that already
    has some, but the setup path does not offer it: a seed list the model wrote is a
    seed list that can be wrong, and the snake for N teams in M pools is arithmetic.
    """
    team_count = len(ctx.tournament.initial_seeding or {}) or ctx.tournament.teams.count()
    try:
        count = int(pool_count)
    except (TypeError, ValueError):
        count = 0
    # A Power Ranking pool links every team through its fixtures, so one pool of the
    # whole field works; fixtures name seeds, so they only fit a single pool.
    if count == 1 and (ranking == Pool.Ranking.POWER or fixtures):
        if team_count < MIN_TEAMS_PER_POOL:
            message = f"{team_count} teams is too few for a pool."
            return {"error": message, "message": message}
    elif fixtures:
        message = "fixtures need pool_count 1: they name seeds across the whole field."
        return {"error": message, "message": message}
    elif team_count < MIN_POOLS * MIN_TEAMS_PER_POOL:
        message = f"{team_count} teams is too few to split into pools."
        return {"error": message, "message": message}
    else:
        max_pools = team_count // MIN_TEAMS_PER_POOL
        if not MIN_POOLS <= count <= max_pools:
            message = (
                f"pool_count must be between {MIN_POOLS} and {max_pools} for "
                f"{team_count} teams. Ask staff which they want."
            )
            return {"error": message, "message": message}

    try:
        whole_field = {canonical_stage_name(name or "A", "A"): list(range(1, team_count + 1))}
    except ValueError as exc:
        return {"error": str(exc), "message": str(exc)}
    snake = whole_field if count == 1 else labeled_snake_pools(team_count, count)
    checked = _ranking_and_fixtures(next(iter(snake.values())), ranking, fixtures)
    if isinstance(checked, str):
        return {"error": checked, "message": checked}
    extra, kind, games = checked
    pools = [
        {"name": label, "sequence_number": i, "seeding": seeds, **extra}
        for i, (label, seeds) in enumerate(snake.items(), start=1)
    ]
    rendered = ", ".join(f"{row['name']}={row['seeding']}" for row in pools)
    if count == 1:
        summary = f"Create {kind} {rendered}{games}"
    else:
        kinds = " (Power Ranking)" if ranking == Pool.Ranking.POWER else ""
        summary = f"Create {count} pools{kinds} by snake draft: {rendered}"
    return ctx.create_proposal("propose_pool_stage", summary, {"pools": pools})


def propose_create_pool(
    ctx: ToolContext,
    name: str,
    sequence_number: int,
    seeding: list[int],
    ranking: str = Pool.Ranking.WINS,
    fixtures: list[list[int]] | None = None,
) -> dict[str, Any]:
    team_count = len(ctx.tournament.initial_seeding or {}) or ctx.tournament.teams.count()
    blocked = sequential_pool_seed_error(team_count, list(seeding))
    if blocked:
        return blocked
    try:
        label = canonical_stage_name(name, "A")
    except ValueError as exc:
        return {"error": str(exc), "message": str(exc)}
    checked = _ranking_and_fixtures(list(seeding), ranking, fixtures)
    if isinstance(checked, str):
        return {"error": checked, "message": checked}
    extra, kind, games = checked
    return ctx.create_proposal(
        "propose_create_pool",
        f"Create {kind} {label} with seeds {seeding}{games}",
        {"name": label, "sequence_number": sequence_number, "seeding": seeding, **extra},
    )


def propose_create_swiss_round(
    ctx: ToolContext, name: str, seeding: list[int], num_rounds: int, sequence_number: int = 1
) -> dict[str, Any]:
    try:
        label = canonical_stage_name(name, "A")
    except ValueError as exc:
        return {"error": str(exc), "message": str(exc)}
    return ctx.create_proposal(
        "propose_create_swiss_round",
        f"Create Swiss group {label} ({num_rounds} rounds) with seeds {seeding}",
        {
            "name": label,
            "seeding": seeding,
            "num_rounds": num_rounds,
            "sequence_number": sequence_number,
        },
    )


def propose_create_cross_pool(ctx: ToolContext) -> dict[str, Any]:
    return ctx.create_proposal("propose_create_cross_pool", "Create cross pool stage", {})


def propose_create_bracket(ctx: ToolContext, name: str, sequence_number: int) -> dict[str, Any]:
    try:
        matches = bracket_match_plan(ctx.tournament, name)
    except ValueError as exc:
        return {"error": str(exc), "message": str(exc)}
    return ctx.create_proposal(
        "propose_create_bracket",
        bracket_proposal_summary(name, matches),
        {"name": name, "sequence_number": sequence_number, "matches": matches},
    )


def propose_create_position_pool(
    ctx: ToolContext, name: str, sequence_number: int, seeding: list[int]
) -> dict[str, Any]:
    try:
        label = canonical_stage_name(name, "E")
    except ValueError as exc:
        return {"error": str(exc), "message": str(exc)}
    return ctx.create_proposal(
        "propose_create_position_pool",
        f"Create position pool {label} with seeds {seeding}",
        {"name": label, "sequence_number": sequence_number, "seeding": seeding},
    )


def propose_create_field(
    ctx: ToolContext,
    name: str,
    address: str | None = None,
    is_broadcasted: bool = False,
) -> dict[str, Any]:
    return ctx.create_proposal(
        "propose_create_field",
        f"Create field '{name.strip()}'",
        {"name": name.strip(), "address": address, "is_broadcasted": is_broadcasted},
    )


def _tournament_field(ctx: ToolContext, field_id: int) -> TournamentField | None:
    return TournamentField.objects.filter(id=field_id, tournament=ctx.tournament).first()


def propose_update_field(
    ctx: ToolContext,
    field_id: int,
    name: str | None = None,
    address: str | None = None,
    is_broadcasted: bool | None = None,
) -> dict[str, Any]:
    field = _tournament_field(ctx, field_id)
    if field is None:
        return {"error": f"No field #{field_id} on this tournament."}
    if name is None and address is None and is_broadcasted is None:
        return {"error": "Provide at least one of name, address, or is_broadcasted."}

    new_name = name.strip() if name is not None else None
    if name is not None and not new_name:
        return {"error": "Field name cannot be empty."}
    if new_name and (
        TournamentField.objects.filter(tournament=ctx.tournament, name__iexact=new_name)
        .exclude(id=field.id)
        .exists()
    ):
        return {"error": f"A field named '{new_name}' already exists in this tournament"}

    bits: list[str] = []
    payload: dict[str, Any] = {"field_id": field.id, "current_name": field.name}
    if new_name is not None:
        payload["name"] = new_name
        if new_name != field.name:
            bits.append(f"rename '{field.name}' to '{new_name}'")
    if address is not None:
        payload["address"] = address.strip() or None
        bits.append(
            f"set address to '{payload['address']}'" if payload["address"] else "clear address"
        )
    if is_broadcasted is not None:
        payload["is_broadcasted"] = is_broadcasted
        bits.append("mark as broadcast" if is_broadcasted else "unmark broadcast")
    if not bits:
        return {"error": "No changes from the current field."}

    return ctx.create_proposal("propose_update_field", "Update field: " + "; ".join(bits), payload)


def propose_delete_field(ctx: ToolContext, field_id: int) -> dict[str, Any]:
    field = _tournament_field(ctx, field_id)
    if field is None:
        return {"error": f"No field #{field_id} on this tournament."}
    match_count = Match.objects.filter(field=field).count()
    if match_count:
        return {
            "error": (
                f"Field '{field.name}' still has {match_count} match(es) assigned. "
                "Move those matches to another field first, then delete."
            )
        }
    return ctx.create_proposal(
        "propose_delete_field",
        f"Delete field '{field.name}'",
        {"field_id": field.id, "name": field.name},
    )


def propose_create_cross_pool_matches(
    ctx: ToolContext, seed_pairs: list[list[int]], sequence_number: int = 1
) -> dict[str, Any]:
    pairs = [[int(pair[0]), int(pair[1])] for pair in seed_pairs]
    summary_pairs = ", ".join(f"{a} v {b}" for a, b in pairs)
    return ctx.create_proposal(
        "propose_create_cross_pool_matches",
        f"Create {len(pairs)} cross pool matches (round {sequence_number}): {summary_pairs}",
        {"seed_pairs": pairs, "sequence_number": sequence_number},
    )


def propose_update_seeding(
    ctx: ToolContext,
    seeding: dict[str, int] | None = None,
    team_names: object = None,
) -> dict[str, Any]:
    # Re-seeding rewrites every pool and Swiss snapshot, which is only meaningful
    # while matches still hold placeholder seeds. The apply path refuses after
    # that, so refuse here too rather than leaving staff a Confirm that cannot work.
    if ctx.tournament.status in (Tournament.Status.LIVE, Tournament.Status.COMPLETED):
        message = (
            "Seeding cannot be changed once the tournament has started. "
            "Fix an individual match with propose_update_match instead."
        )
        return {"error": message, "message": message}
    seeding = seeding or None  # models often send an empty default beside the real value
    team_names = team_names if team_names != [] else None
    if seeding is not None and team_names is not None:
        return _refused("Give either seeding (seed -> team_id) or team_names, not both.")
    if seeding is None and team_names is None:
        return _refused("Give team_names (in order from seed 1) or seeding (seed -> team_id).")
    if team_names is not None:
        if not isinstance(team_names, list) or not all(isinstance(n, str) for n in team_names):
            return _refused('team_names must be a list of team names, like ["Storm", "Riptide"].')
        names: list[str] = team_names
        count = ctx.tournament.teams.count()
        if len(names) > count:
            return _refused(f"That is {len(names)} names but the tournament has {count} teams.")
        teams, problem = _teams_by_name(ctx.tournament, names)
        if problem:
            return _refused(problem)
        seeding = {str(seed): team.id for seed, team in enumerate(teams, start=1)}
        order = ", ".join(f"{seed} {team.name.strip()}" for seed, team in enumerate(teams, 1))
        what = "Update tournament seeding" if ctx.tournament.seeded else "Set the draw order"
        return ctx.create_proposal(
            "propose_update_seeding", f"{what}: {order}", {"seeding": seeding}
        )
    return ctx.create_proposal(
        "propose_update_seeding",
        "Update tournament seeding",
        {"seeding": seeding},
    )


# Emoji style selectors and the keycap mark: sheets and chat apps add or drop them.
EMOJI_MARKS = {chr(c) for c in range(0xFE00, 0xFE10)} | {"\u20e3"}


def _raw_key(name: str) -> str:
    return "".join(c for c in name.strip().casefold() if c not in EMOJI_MARKS)


def _name_key(name: str) -> str:
    """Letters, digits and marks only, any script, with case and Latin accents folded."""
    key = []
    for ch in unicodedata.normalize("NFC", name.casefold()):
        bare = "".join(c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c))
        # Only a Latin letter sheds its accent: other scripts' marks change the word.
        for c in bare if bare and bare.isascii() else ch:
            if c in EMOJI_MARKS:
                continue
            if c.isalnum() or unicodedata.category(c).startswith("M"):
                key.append(c)
    return "".join(key)


def _unbracketed(name: str) -> str:
    # NFKC, so fullwidth brackets count too.
    return re.sub(r"\([^)]*\)\s*$", "", unicodedata.normalize("NFKC", name))


def _teams_by_name(tournament: Tournament, names: list[str]) -> tuple[list[Team], str]:
    """Each name's team: the same name as written, else ignoring case, spaces,
    punctuation and accents, else with a trailing "(...)" dropped on one side."""
    teams = list(tournament.teams.order_by("name"))
    raw: dict[str, list[Team]] = defaultdict(list)
    exact: dict[str, list[Team]] = defaultdict(list)
    loose: dict[str, list[Team]] = defaultdict(list)
    for team in teams:
        raw[_raw_key(team.name)].append(team)
        if key := _name_key(team.name):
            exact[key].append(team)
        if key := _name_key(_unbracketed(team.name)):
            loose[key].append(team)

    def lookup(name: str) -> list[Team]:
        if hits := raw.get(_raw_key(name)):
            return hits
        full, short = _name_key(name), _name_key(_unbracketed(name))
        # Never both sides short: "Storm (Pune)" is not "Storm (Delhi)".
        for key, table in ((full, exact), (full, loose), (short, exact)):
            if key and (hits := table.get(key)):
                return hits
        return []

    found: list[Team] = []
    problems: list[str] = []
    for name in names:
        hits = lookup(name)
        if len(hits) == 1:
            found.append(hits[0])
        elif hits:
            which = " or ".join(f"{t.name.strip()} (id {t.id})" for t in hits)
            problems.append(f"{name!r} could be {which}: pass seeding with ids instead")
        else:
            problems.append(f"no team is called {name!r}")
    twice = sorted(t.name.strip() for t, n in Counter(found).items() if n > 1)
    if twice:
        problems.append(f"named more than once: {', '.join(twice)}")
    named = set(found)
    left = [t.name.strip() for t in teams if t not in named]
    if problems or left:
        message = "; ".join(problems)
        if left:
            message += ("; " if message else "") + f"teams not named yet: {', '.join(left)}"
        return [], f"Cannot seed from these names: {message}."
    return found, ""


def _refused(message: str) -> dict[str, Any]:
    return {"error": message, "message": message}


def _started(tournament: Tournament) -> bool:
    return tournament.status in (Tournament.Status.LIVE, Tournament.Status.COMPLETED)


def propose_set_seeded(ctx: ToolContext, seeded: object) -> dict[str, Any]:
    t = ctx.tournament
    if not isinstance(seeded, bool):
        return _refused("seeded must be true or false.")
    if _started(t):
        return _refused("Seeded or unseeded cannot be changed once the tournament has started.")
    if t.seeded == seeded:
        return _refused(f"The tournament is already {'seeded' if seeded else 'unseeded'}.")
    summary = (
        "Make the tournament seeded (the current order becomes the seeding)"
        if seeded
        else "Make the tournament unseeded, keeping the current order (any team not in it is drawn in)"
    )
    return ctx.create_proposal("propose_set_seeded", summary, {"seeded": seeded})


def propose_create_match(
    ctx: ToolContext,
    stage: str,
    stage_id: int,
    seed_1: int,
    seed_2: int,
    sequence_number: int | None = None,
    time: str | None = None,
    field_id: int | None = None,
) -> dict[str, Any]:
    t = ctx.tournament
    if t.status == Tournament.Status.COMPLETED:
        return _refused("The tournament is over, so no match can be added.")
    if stage not in STAGE_MODELS:
        return _refused(f"stage must be one of {', '.join(STAGE_MODELS)}.")
    found = STAGE_MODELS[stage].objects.filter(id=stage_id, tournament=t).first()
    if found is None:
        label = stage.replace("_", " ")
        return _refused(f"No {label} with id {stage_id} in this tournament. Check list_stages.")
    if sequence_number is None and stage in ("bracket", "swiss"):
        kind = "bracket" if stage == "bracket" else "Swiss"
        return _refused(f"Give sequence_number: the {kind} round the game is in.")
    if sequence_number is None:
        sequence_number = 1
    if (
        field_id is not None
        and not TournamentField.objects.filter(id=field_id, tournament=t).exists()
    ):
        return _refused(f"No field with id {field_id} in this tournament. Check list_fields.")
    try:
        parse_match_time(time) if time else None
        match = new_match(
            t,
            stage=STAGE_FIELDS[stage],
            stage_id=stage_id,
            sequence_number=sequence_number,
            seed_1=seed_1,
            seed_2=seed_2,
        )
    except ValueError as exc:
        return _refused(str(exc))
    where = f" at {time}" if time else ", not scheduled yet"
    if t.status == Tournament.Status.LIVE and match.status != Match.Status.SCHEDULED:
        where += ". It gets its teams when the earlier games finish"
    return ctx.create_proposal(
        "propose_create_match",
        f"Add a match to {found.name}: seed {seed_1} v seed {seed_2}{where}",
        {
            "stage": stage,
            "stage_id": stage_id,
            "seed_1": seed_1,
            "seed_2": seed_2,
            "sequence_number": sequence_number,
            "time": time,
            "field_id": field_id,
        },
    )


def propose_rerun_swiss_round(ctx: ToolContext, swiss_round_id: int) -> dict[str, Any]:
    t = ctx.tournament
    if t.status != Tournament.Status.LIVE:
        return _refused(
            "A Swiss round can be rerun only once the tournament has started, and before it ends."
        )
    swiss = SwissRound.objects.filter(tournament=t, id=swiss_round_id).first()
    if swiss is None:
        return _refused("No Swiss group with that id in this tournament. Check list_swiss_rounds.")
    if swiss.current_round <= 0:
        return _refused(f"Swiss group {swiss.name} has not started a round yet.")
    if not Match.objects.filter(swiss_round=swiss).exclude(status=Match.Status.COMPLETED).exists():
        return _refused(
            f"Nothing to rerun: every round of Swiss group {swiss.name} is finished, and "
            "later stages may already be filled from its ranking."
        )
    return ctx.create_proposal(
        "propose_rerun_swiss_round",
        f"Rerun round {swiss.current_round} of Swiss group {swiss.name}: rank teams again"
        " and re-pair the games not played yet",
        {"swiss_round_id": swiss.id},
    )


DRAW_METHODS = {"random": "a random draw", "alphabetical": "team names A-Z"}


def propose_draw_order(ctx: ToolContext, method: str) -> dict[str, Any]:
    t = ctx.tournament
    if method not in DRAW_METHODS:
        return _refused("method must be random or alphabetical.")
    if _started(t):
        return _refused("The draw order cannot be changed once the tournament has started.")
    if t.seeded:
        return _refused(
            "This tournament is seeded. Switch it with propose_set_seeded(seeded=false) "
            "first, or set the seeding with propose_update_seeding."
        )
    current = [int(t.initial_seeding[k]) for k in sorted(t.initial_seeding or {}, key=int)]
    if method == "alphabetical" and current == a_to_z(t.teams.all()):
        return _refused("The draw order is already A-Z by team name.")
    return ctx.create_proposal(
        "propose_draw_order", f"Set the draw order by {DRAW_METHODS[method]}", {"method": method}
    )


def propose_update_match(
    ctx: ToolContext,
    match_id: int,
    time: str | None = None,
    field_id: int | None = None,
    duration_mins: int | None = None,
    seed_1: int | None = None,
    seed_2: int | None = None,
) -> dict[str, Any]:
    if seed_1 is None and seed_2 is None:
        summary = f"Update match {match_id}"
    elif seed_1 is None or seed_2 is None:
        return {"error": "Pass both seed_1 and seed_2 to change a pairing"}
    elif seed_1 == seed_2:
        return {"error": f"A team cannot play itself (seed {seed_1})"}
    else:
        summary = f"Update match {match_id} to {seed_1}v{seed_2}"
    return ctx.create_proposal(
        "propose_update_match",
        summary,
        {
            "match_id": match_id,
            "time": time,
            "field_id": field_id,
            "duration_mins": duration_mins,
            "seed_1": seed_1,
            "seed_2": seed_2,
        },
    )


def propose_update_match_seeds(ctx: ToolContext, updates: list[dict[str, Any]]) -> dict[str, Any]:
    """Rewrite placeholder seeds on existing matches (one Confirm for the set)."""
    if not updates:
        return {"error": "No seed updates given"}
    rows: list[dict[str, int]] = []
    labels: list[str] = []
    seen_ids: set[int] = set()
    for raw in updates:
        try:
            match_id = int(raw["match_id"])
            seed_1 = int(raw["seed_1"])
            seed_2 = int(raw["seed_2"])
        except (KeyError, TypeError, ValueError):
            return {"error": "Each update needs match_id, seed_1 and seed_2"}
        if seed_1 == seed_2:
            return {"error": f"A team cannot play itself (seed {seed_1})"}
        if match_id in seen_ids:
            return {"error": f"Match {match_id} is listed twice"}
        seen_ids.add(match_id)
        rows.append({"match_id": match_id, "seed_1": seed_1, "seed_2": seed_2})
        labels.append(f"{seed_1}v{seed_2}")
    return ctx.create_proposal(
        "propose_update_match_seeds",
        f"Update match seeds: {', '.join(labels)}",
        {"updates": rows},
    )


def propose_delete_match(ctx: ToolContext, match_id: int) -> dict[str, Any]:
    match = Match.objects.filter(id=match_id, tournament=ctx.tournament).first()
    # Only what this card alone does: staff may confirm or reject each card.
    alone = emptied_stage(match, {match.id}) if match else None
    result = ctx.create_proposal(
        "propose_delete_match",
        f"Delete match {match_id}" + (f" (leaves {alone[1]} with no matches)" if alone else ""),
        {"match_id": match_id},
    )
    if match is None or "proposal_id" not in result:
        return result
    # One card per match, so emptying a stage takes several cards in one turn.
    # Earlier turns' cards were just expired, so pending ones are this turn's.
    deleting = {
        int(p.payload["match_id"])
        for p in AgentProposal.objects.filter(
            session=ctx.session, tool_name="propose_delete_match", status=ProposalStatus.PENDING
        )
    }
    note = emptied_stage_note(match, deleting)
    return {**result, "note": note} if note else result


def propose_bulk_schedule(ctx: ToolContext, assignments: list[dict[str, Any]]) -> dict[str, Any]:
    return ctx.create_proposal(
        "propose_bulk_schedule",
        f"Schedule {len(assignments)} matches",
        {"assignments": assignments},
    )


MAX_PROBLEMS = 50


def propose_schedule_from_sheet(
    ctx: ToolContext, text: str | None = None, url: str | None = None
) -> dict[str, Any]:
    from server.tournament.schedule_import import read_schedule
    from server.tournament_agent import sheets

    if url:
        try:
            text = sheets.fetch_csv(url)
        except sheets.SheetError as error:
            return {"error": str(error)}
    if not text:
        return {"error": "Pass the pasted schedule as text, or the Google Sheets link as url."}
    updates, problems = read_schedule(ctx.tournament, text)
    if problems:
        message = f"The sheet has {len(problems)} problem(s); nothing was proposed."
        # Cell text from the sheet: masked before it is cut, then kept within the read cap
        masked = _safe(problems[:MAX_PROBLEMS])
        shown = [p[: sheets.MAX_CHARS // MAX_PROBLEMS] for p in masked]
        if len(problems) > MAX_PROBLEMS:
            shown.append(f"...and {len(problems) - MAX_PROBLEMS} more.")
        return {"error": message, "message": message, "problems": shown}
    return ctx.create_proposal(
        "propose_bulk_schedule",
        f"Schedule {len(updates)} matches from the sheet",
        {
            "assignments": [
                {
                    "match_id": u["match"].id,
                    "time": u["time"].isoformat(),
                    "field_id": u["field"].id,
                    "duration_mins": u["duration_mins"],
                }
                for u in updates
            ]
        },
    )


def propose_match_score(
    ctx: ToolContext,
    match_id: int,
    score_team_1: int,
    score_team_2: int,
    forfeit: bool = False,
) -> dict[str, Any]:
    if forfeit and 0 not in (score_team_1, score_team_2):
        message = (
            "A forfeit flag needs one side at 0. For a forfeit score the organisers set "
            "that isn't a shutout, propose it with forfeit=false."
        )
        return {"error": message, "message": message}
    note = " (forfeit)" if forfeit else ""
    return ctx.create_proposal(
        "propose_match_score",
        f"Record match {match_id}: {score_team_1}-{score_team_2}{note}",
        {
            "match_id": match_id,
            "score_team_1": score_team_1,
            "score_team_2": score_team_2,
            "forfeit": bool(forfeit),
        },
    )


def propose_correct_match_score(
    ctx: ToolContext, match_id: int, score_team_1: int, score_team_2: int
) -> dict[str, Any]:
    match = Match.objects.filter(id=match_id, tournament=ctx.tournament).first()
    if match is None:
        message = f"Match {match_id} does not exist in this tournament."
        return {"error": message, "message": message}
    negative = min(score_team_1, score_team_2) < 0
    problem = "Scores can't be negative" if negative else score_correction_problem(match)
    if problem:
        return {"error": problem, "message": problem}
    return ctx.create_proposal(
        "propose_correct_match_score",
        f"Correct {match.name or f'match {match_id}'} from "
        f"{match.score_team_1}-{match.score_team_2} to {score_team_1}-{score_team_2} "
        "and re-rank the Power Ranking",
        {"match_id": match_id, "score_team_1": score_team_1, "score_team_2": score_team_2},
    )


def propose_shift_schedule(
    ctx: ToolContext,
    shift_mins: int,
    from_time: str | None = None,
    day: str | None = None,
    field_id: int | None = None,
    match_ids: list[int] | None = None,
) -> dict[str, Any]:
    """Move a set of not-yet-played matches by a fixed number of minutes."""
    from datetime import timedelta

    from django.utils.dateparse import parse_datetime

    scope = match_queryset(ctx.tournament).filter(time__isnull=False)
    if match_ids:
        scope = scope.filter(id__in=match_ids)
    if day:
        scope = scope.filter(time__date=day)
    if field_id:
        scope = scope.filter(field_id=field_id)
    if from_time:
        cutoff = parse_datetime(from_time)
        if cutoff is None:
            return {"error": f"Invalid from_time: {from_time}"}
        if timezone.is_naive(cutoff):
            cutoff = timezone.make_aware(cutoff)
        scope = scope.filter(time__gte=cutoff)

    matches = list(scope.exclude(status=Match.Status.COMPLETED).order_by("time", "id"))
    if not matches:
        return {"error": "No movable matches matched that scope (completed matches are excluded)"}

    delta = timedelta(minutes=shift_mins)
    moving = {m.id for m in matches}
    # Anything staying put still owns its slot, so a shift must not collide with it.
    # Slots are windows, not instants: landing part-way inside a match that is not
    # moving double-books the field just as surely as landing exactly on it.
    fixed_windows = [
        (m.field_id, m.time, m.time + timedelta(minutes=m.duration_mins or DEFAULT_MATCH_MINS))
        for m in match_queryset(ctx.tournament).filter(time__isnull=False, field__isnull=False)
        if m.id not in moving
    ]
    assignments = []
    for m in matches:
        new_time = m.time + delta
        new_end = new_time + timedelta(minutes=m.duration_mins or DEFAULT_MATCH_MINS)
        # A uniform shift keeps the moving matches the same distance apart, so only
        # the ones staying put can be collided with.
        if any(
            field == m.field_id and new_time < end and start < new_end
            for field, start, end in fixed_windows
        ):
            return {
                "error": f"Shifting by {shift_mins} min would put {m.name or m.id} on top of "
                "another match already in that slot — pick a different shift or scope"
            }
        assignments.append({"match_id": m.id, "time": new_time.isoformat(), "field_id": m.field_id})

    # Scoped to the same filters as the shift itself: a single-field shift must not
    # report the completed matches sitting on every other field.
    skipped = scope.filter(status=Match.Status.COMPLETED).count()
    return ctx.create_proposal(
        "propose_shift_schedule",
        f"Shift {len(assignments)} matches by {shift_mins} min"
        + (f" ({skipped} completed matches left alone)" if skipped else ""),
        {
            "assignments": assignments,
            "meta": {"shift_mins": shift_mins, "skipped_completed": skipped},
        },
    )


def propose_delete_stage(ctx: ToolContext, stage: str, stage_id: int) -> dict[str, Any]:
    if stage not in STAGE_FIELDS:
        # Falling back to a default field would count some other stage's matches and
        # offer staff a "and its 0 matches" summary to confirm, only for the applier
        # to reject the kind afterwards. "swiss_round" is the Match FK, not a kind.
        return {
            "error": f"Unknown stage kind: {stage}. Use one of {', '.join(sorted(STAGE_FIELDS))}."
        }
    row = STAGE_MODELS[stage].objects.filter(id=stage_id, tournament=ctx.tournament).first()
    if row is None:
        return {"error": f"No {stage} #{stage_id} on this tournament."}
    match_count = Match.objects.filter(
        tournament=ctx.tournament, **{STAGE_FIELDS[stage]: stage_id}
    ).count()
    name = getattr(row, "name", None) or ("Cross Pool" if stage == "cross_pool" else None)
    label = f"{stage} {name}" if name else f"{stage} #{stage_id}"
    return ctx.create_proposal(
        "propose_delete_stage",
        f"Delete {label} and its {match_count} matches",
        {"stage": stage, "stage_id": stage_id, "name": name},
    )


def propose_start_tournament(ctx: ToolContext) -> dict[str, Any]:
    return ctx.create_proposal(
        "propose_start_tournament", "Start tournament (assign pool/Swiss teams)", {}
    )


def propose_generate_fixtures(ctx: ToolContext) -> dict[str, Any]:
    return ctx.create_proposal(
        "propose_generate_fixtures",
        "Populate fixtures / advance bracket stages",
        {},
    )


def propose_full_setup(
    ctx: ToolContext,
    format: str,
    pool_defs: list[dict[str, Any]] | None = None,
    swiss_defs: list[dict[str, Any]] | None = None,
    bracket_names: list[str] | None = None,
) -> dict[str, Any]:
    team_count = len(ctx.tournament.initial_seeding or {}) or ctx.tournament.teams.count()
    try:
        pools = list(pool_defs or [])
        # Fixtures name seeds, so a snake redraw would point them at other teams.
        if not any(row.get("fixtures") for row in pools):
            pools = rewrite_sequential_pool_defs(pools, team_count)
        pools = labeled_pool_defs(pools)
        swiss = labeled_pool_defs(list(swiss_defs or []))
    except ValueError as exc:
        return {"error": str(exc), "message": str(exc)}
    for row in pools:
        checked = _ranking_and_fixtures(
            [int(s) for s in row.get("seeding") or []],
            row.get("ranking") or Pool.Ranking.WINS,
            row.get("fixtures"),
        )
        if isinstance(checked, str):
            return {"error": checked, "message": checked}
    return ctx.create_proposal(
        "propose_full_setup",
        f"Full setup using format={format}",
        {
            "format": format,
            "pool_defs": pools,
            "swiss_defs": swiss,
            "bracket_names": bracket_names or [],
        },
    )


def propose_recommended_schedule(
    ctx: ToolContext,
    start_date: str,
    end_date: str | None = None,
    duration_mins: int = 75,
    slot_buffer_mins: int = 15,
    min_rest_mins: int = 60,
    day_start_hour: int = 7,
    day_end_hour: int = 18,
    lunch_start_hour: int | None = 13,
    lunch_end_hour: int | None = 14,
    field_ids: list[int] | None = None,
) -> dict[str, Any]:
    from server.tournament_agent.domain.scheduler import recommend_schedule

    result = recommend_schedule(
        tournament=ctx.tournament,
        start_date=start_date,
        end_date=end_date,
        duration_mins=duration_mins,
        slot_buffer_mins=slot_buffer_mins,
        min_rest_mins=min_rest_mins,
        day_start_hour=day_start_hour,
        day_end_hour=day_end_hour,
        lunch_start_hour=lunch_start_hour,
        lunch_end_hour=lunch_end_hour,
        field_ids=field_ids,
    )
    assignments = result["assignments"]
    unplaced = int((result.get("meta") or {}).get("unplaced") or 0)
    if not assignments:
        return {
            "error": result.get("notes") or "Could not place any matches",
            "message": (
                "No proposal created. Add fields first, or relax duration / day "
                "window, or build an exact grid with propose_bulk_schedule."
            ),
        }
    if unplaced:
        return {
            "error": result.get("notes") or f"{unplaced} matches could not be placed",
            "placed": len(assignments),
            "unplaced": unplaced,
            "message": (
                "No proposal created — a partial grid is not confirmable. Relax "
                "constraints, add a field, or use propose_bulk_schedule."
            ),
        }
    return ctx.create_proposal(
        "propose_recommended_schedule",
        f"Recommended schedule for {len(assignments)} matches ({result.get('notes', '')})",
        {"assignments": assignments, "meta": result.get("meta", {})},
    )
