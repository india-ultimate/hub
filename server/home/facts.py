import random
from collections.abc import Callable
from typing import Any

from django.conf import settings
from django.db.models import F, Sum

from server.core.models import Player, Team
from server.home.cities import normalise_city
from server.tournament.models import Event, Match, Tournament
from server.utils import today
from server.wrapped.models import PlayerWrapped

JANUARY = 1
DECEMBER = 12

FAMILIES: list[Callable[[random.Random], list[dict[str, Any]]]] = []


def community_tiles() -> list[dict[str, Any]]:
    cities = {normalise_city(city) for city in Team.objects.values_list("city", flat=True)}
    cities.discard(None)
    states = (
        Player.objects.exclude(state_ut__isnull=True)
        .exclude(state_ut="")
        .values("state_ut")
        .distinct()
        .count()
    )
    points = (
        Match.objects.filter(status=Match.Status.COMPLETED)
        .exclude(score_team_1=0, score_team_2=0)
        .aggregate(total=Sum(F("score_team_1") + F("score_team_2")))["total"]
        or 0
    )
    return [
        {"value": Player.objects.count(), "label": "players"},
        {"value": Team.objects.count(), "label": "teams"},
        {"value": len(cities), "label": "cities"},
        {"value": states, "label": "states & UTs"},
        {"value": Tournament.objects.count(), "label": "tournaments"},
        {"value": points, "label": "points played"},
    ]


def first_hub_year() -> int | None:
    event = Event.objects.filter(tournament__match__isnull=False).order_by("start_date").first()
    return event.start_date.year if event else None


def wrapped_year() -> int | None:
    now = today()
    if now.month == DECEMBER:
        year = now.year
    elif now.month == JANUARY:
        year = now.year - 1
    else:
        return None
    return year if PlayerWrapped.objects.filter(year=year).exists() else None


def fact_batch(rng: random.Random, size: int = 20) -> list[dict[str, Any]]:
    facts = [fact for family in FAMILIES for fact in family(rng) if fact["value"] not in ("0", "")]
    rng.shuffle(facts)
    return facts[:size]


def mcp_enabled() -> bool:
    return bool(settings.MCP_ENABLED)
