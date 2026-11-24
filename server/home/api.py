import random
from typing import Any, cast

from django.core.cache import cache
from django.http import HttpRequest
from ninja import Router

from .champions import latest_champions
from server.cache.store import get_or_set
from .facts import community_tiles, fact_batch, first_hub_year, mcp_enabled, wrapped_year
from .leaders import build_leaders
from .schema import ChampionSchema, LeadersSchema, StatsSchema

router = Router()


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
