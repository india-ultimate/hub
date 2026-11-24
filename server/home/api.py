import random
from typing import Any, cast

import requests
from django.core.cache import cache
from django.http import HttpRequest
from ninja import Router

from server.cache.store import get_or_set, safe
from .champions import latest_champions
from .contributors import fetch_contributors
from server.cache.store import get_or_set
from .facts import community_tiles, fact_batch, first_hub_year, mcp_enabled, wrapped_year
from .leaders import build_leaders
from .schema import ChampionSchema, ContributorSchema, LeadersSchema, StatsSchema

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
    return get_or_set("home:stats", build_stats, 300)


@router.get("/champions", auth=None, response=list[ChampionSchema])
def home_champions(request: HttpRequest) -> list[dict[str, Any]]:
    return get_or_set("home:champions", latest_champions, 300)


@router.get("/leaders", auth=None, response=LeadersSchema)
def home_leaders(request: HttpRequest) -> dict[str, Any]:
    return get_or_set("home:leaders", build_leaders, 300)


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
