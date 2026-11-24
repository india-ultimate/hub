import random
from typing import Any, cast

import requests
from django.core.cache import cache
from django.http import HttpRequest
from ninja import Router

from server.cache.store import get_or_set, safe
from server.core.models import Player, User
from server.schema import Response
from server.tournament.models import Event
from server.utils import today
from server.wrapped.stats import player_year_stats

from .cached import cached
from .champions import latest_champions
from .contributors import fetch_contributors
from .facts import community_tiles, fact_batch, first_hub_year, mcp_enabled, wrapped_year
from .leaders import build_leaders
from .schema import (
    ChampionSchema,
    ContributorSchema,
    LeadersSchema,
    SeasonSchema,
    StatsSchema,
)

router = Router()
FAILURE_RETRY_SECONDS = 60


def build_stats() -> dict[str, Any]:
    return {
        "first_year": first_hub_year(),
        "wrapped_year": wrapped_year(),
        "mcp_enabled": mcp_enabled(),
        "tiles": community_tiles(),
        "facts": fact_batch(random.Random()),  # noqa: S311
    }


@router.get("/stats", auth=None, response=StatsSchema)
def home_stats(request: HttpRequest) -> dict[str, Any]:
    return cached("home:stats", build_stats, 300)


@router.get("/champions", auth=None, response=list[ChampionSchema])
def home_champions(request: HttpRequest) -> list[dict[str, Any]]:
    return cached("home:champions", latest_champions, 300)


@router.get("/leaders", auth=None, response=LeadersSchema)
def home_leaders(request: HttpRequest) -> dict[str, Any]:
    return cached("home:leaders", build_leaders, 300)


@router.get("/contributors", auth=None, response=list[ContributorSchema])
def home_contributors(request: HttpRequest) -> list[dict[str, Any]]:
    fresh = safe(lambda: cache.get("home:contributors"), None)
    if fresh is not None:
        return cast("list[dict[str, Any]]", fresh)
    if not safe(lambda: cache.add("home:contributors:lock", 1, 60), True):
        return cast(
            "list[dict[str, Any]]", safe(lambda: cache.get("home:contributors:last"), None) or []
        )
    try:
        people, complete = fetch_contributors()
    except (requests.RequestException, KeyError, TypeError, ValueError):
        last = safe(lambda: cache.get("home:contributors:last"), None)
        if last is None:
            safe(lambda: cache.set("home:contributors", [], FAILURE_RETRY_SECONDS), None)
        return cast("list[dict[str, Any]]", last or [])
    safe(lambda: cache.set("home:contributors", people, 86400 if complete else 600), None)
    if complete or safe(lambda: cache.get("home:contributors:last"), None) is None:
        safe(lambda: cache.set("home:contributors:last", people, None), None)
    return people


class AuthenticatedHttpRequest(HttpRequest):
    user: User


@router.get("/season", response={200: SeasonSchema, 404: Response})
def home_season(
    request: AuthenticatedHttpRequest,
) -> tuple[int, dict[str, Any]] | tuple[int, dict[str, str]]:
    try:
        player = request.user.player_profile
    except Player.DoesNotExist:
        return 404, {"message": "Player profile not found"}

    year = today().year
    return 200, get_or_set(f"home:season:{player.id}:{year}", lambda: season_for(player, year), 300)


def season_for(player: Player, year: int) -> dict[str, Any]:
    stats = player_year_stats(player, year)
    target = None
    if stats["top_teammates_i_assisted"]:
        top = stats["top_teammates_i_assisted"][0]
        slug = Player.objects.filter(id=top["player_id"]).values_list("slug", flat=True).first()
        target = {"name": top["player_name"], "slug": slug, "assists": top["count"]}
    best = None
    if stats["most_scores_in_tournament"]:
        top = stats["most_scores_in_tournament"]
        slug = (
            Event.objects.filter(tournament__id=top["tournament_id"])
            .values_list("slug", flat=True)
            .first()
        )
        best = {"title": top["tournament_name"], "slug": slug, "goals": top["count"]}
    return {
        "year": year,
        "goals": stats["total_scores"],
        "assists": stats["total_assists"],
        "blocks": stats["total_blocks"],
        "mvp": stats["match_mvps"],
        "msp": stats["match_msps"],
        "favourite_target": target,
        "best_tournament": best,
        "streak": stats["continuous_streak_scored_or_assisted"],
    }
