from collections import Counter
from typing import Any

from django.db.models import QuerySet

from server.core.models import Player, Team
from server.tournament.models import MatchEvent
from server.utils import today, year_start

from .facts import completed_matches, team_name, team_spirit_averages

TOP = 5
SPIRIT_LEADER_MIN_GAMES = 25


def year_events(year: int, event_type: str) -> QuerySet[MatchEvent]:
    matches = completed_matches().filter(time__gte=year_start(year), time__lt=year_start(year + 1))
    return MatchEvent.objects.filter(stats__match__in=matches, type=event_type)


def top_players(events: QuerySet[MatchEvent], field: str) -> list[dict[str, Any]]:
    rows = (
        events.filter(**{f"{field}__isnull": False})
        .order_by("stats__match__time", "id")
        .values_list(field, "team_id")
    )
    counts: Counter[int] = Counter()
    latest_team: dict[int, int] = {}
    for player_id, team_id in rows:
        counts[player_id] += 1
        latest_team[player_id] = team_id
    players = {p.id: p for p in Player.objects.filter(id__in=counts).select_related("user")}
    ranked = sorted(counts, key=lambda pid: (-counts[pid], players[pid].user.get_full_name()))
    teams = {t.id: t for t in Team.objects.filter(id__in=set(latest_team.values()))}
    out = []
    for pid in ranked[:TOP]:
        team = teams[latest_team[pid]]
        out.append(
            {
                "name": players[pid].user.get_full_name(),
                "slug": players[pid].slug,
                "team_name": team_name(team),
                "team_slug": team.slug or None,
                "value": counts[pid],
            }
        )
    return out


def year_leaders(year: int) -> dict[str, list[dict[str, Any]]]:
    score, block = MatchEvent.EventType.SCORE, MatchEvent.EventType.BLOCK
    spirit = [
        {
            "name": team_name(team),
            "slug": team.slug or None,
            "games": games,
            "value": round(average, 2),
        }
        for team, games, average in team_spirit_averages(year, SPIRIT_LEADER_MIN_GAMES)
    ][:TOP]
    return {
        "goals": top_players(year_events(year, score), "scored_by"),
        "assists": top_players(year_events(year, score), "assisted_by"),
        "blocks": top_players(year_events(year, block), "block_by"),
        "spirit": spirit,
    }


def build_leaders() -> dict[str, Any]:
    year = today().year
    lists = year_leaders(year)
    years = dict.fromkeys(lists, year)
    if not all(lists.values()):
        previous = year_leaders(year - 1)
        for tab, rows in lists.items():
            if not rows:
                lists[tab], years[tab] = previous[tab], year - 1
    return {"year": max(years.values()), "years": years, **lists}
