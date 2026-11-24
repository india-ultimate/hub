from typing import Any

from server.core.models import Team
from server.tournament.models import Tournament

from .facts import final_between, finished_tournaments, team_name, to_id, winner_loser

BATCH = 20


def team_ref(team: Team | None) -> dict[str, str | None] | None:
    return {"name": team_name(team), "slug": team.slug or None} if team else None


def seed_ids(tournament: Tournament) -> tuple[list[int | None], int | None]:
    seeding = tournament.current_seeding if isinstance(tournament.current_seeding, dict) else {}
    ranking = tournament.spirit_ranking if isinstance(tournament.spirit_ranking, list) else []
    top = ranking[0] if ranking and isinstance(ranking[0], dict) else {}
    return [to_id(seeding.get(k)) for k in "123"], to_id(top.get("team_id"))


def champion_row(
    tournament: Tournament, places: list[int | None], spirit_id: int | None, teams: dict[int, Team]
) -> dict[str, Any] | None:
    first, second, third = (teams.get(i) if i else None for i in places)
    if not first:
        return None
    final = None
    match = final_between(tournament, first.id, second.id) if second else None
    if match:
        _, _, won, lost = winner_loser(match)
        final = [won, lost]
    event = tournament.event
    return {
        "title": event.title,
        "slug": event.slug or None,
        "city": event.location.split(",")[0].strip(),
        "end_date": event.end_date,
        "team_count": tournament.size,
        "first": team_ref(first),
        "second": team_ref(second),
        "third": team_ref(third),
        "spirit": team_ref(teams.get(spirit_id) if spirit_id else None),
        "final": final,
    }


def latest_champions(limit: int = 3) -> list[dict[str, Any]]:
    ordered = finished_tournaments().order_by("-event__end_date", "-id")
    rows: list[dict[str, Any]] = []
    offset = 0
    while len(rows) < limit:
        batch = list(ordered[offset : offset + BATCH])
        if not batch:
            break
        offset += BATCH
        ids = [seed_ids(t) for t in batch]
        wanted = {i for places, spirit in ids for i in (*places, spirit) if i}
        teams = Team.objects.in_bulk(wanted)
        for tournament, (places, spirit_id) in zip(batch, ids, strict=True):
            row = champion_row(tournament, places, spirit_id, teams)
            if row:
                rows.append(row)
                if len(rows) == limit:
                    break
    return rows
