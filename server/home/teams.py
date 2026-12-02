import datetime
from collections import Counter
from typing import Any

from django.db.models import Count, Exists, F, OuterRef, Q, QuerySet, Subquery

from server.cache.store import get_or_set
from server.core.cities import city_label, normalise_city, state_code_for
from server.core.models import Player, StatesUTs, Team
from server.home.facts import completed_matches, team_name
from server.tournament.models import Tournament
from server.utils import today, year_start

ACTIVE_DAYS = 365


def _team_ids_by_city() -> dict[str, list[int]]:
    # ponytail: python-side city match, move to a stored normalised column when the city picker lands
    by_city: dict[str, list[int]] = {}
    for pk, city in Team.objects.values_list("id", "city"):
        if key := normalise_city(city):
            by_city.setdefault(key, []).append(pk)
    return by_city


def _team_ids_in_city(key: str) -> list[int]:
    return get_or_set("teams:ids_by_city", _team_ids_by_city, 300).get(key, [])


def _played(team_ref: Any) -> QuerySet[Tournament]:
    return Tournament.objects.filter(teams=team_ref)


def base_teams(text: str = "", city: str = "", active: bool = False) -> QuerySet[Team]:
    teams = Team.objects.all()
    text = text.strip()
    if text:
        match = Q(name__icontains=text)
        if key := normalise_city(text):
            match |= Q(id__in=_team_ids_in_city(key))
        if code := state_code_for(text):
            match |= Q(state_ut=code)
        teams = teams.filter(match)
    if city.strip():
        key = normalise_city(city)
        teams = teams.filter(id__in=_team_ids_in_city(key)) if key else teams.none()
    if active:
        cutoff = today() - datetime.timedelta(days=ACTIVE_DAYS)
        teams = teams.filter(Exists(_played(OuterRef("pk")).filter(event__end_date__gte=cutoff)))
    return teams


def search(
    text: str = "", city: str = "", team_type: str = "", active: bool = False
) -> QuerySet[Team]:
    teams = base_teams(text, city, active)
    if team_type:
        teams = teams.filter(category=team_type)
    teams = teams.annotate(
        last_played=Subquery(
            _played(OuterRef("pk")).order_by("-event__end_date").values("event__end_date")[:1]
        )
    ).prefetch_related("admins")
    if text.strip() or city or team_type or active:
        return teams.order_by(F("last_played").desc(nulls_last=True), "name")
    return teams.order_by("name")


def state_for_city(key: str) -> str | None:
    return get_or_set("teams:states_by_city", _states_by_city, 3600).get(key)


def _states_by_city() -> dict[str, str]:
    counts: dict[str, Counter[str]] = {}
    players = Player.objects.exclude(state_ut__isnull=True).exclude(state_ut="")
    for city, state in players.values_list("city", "state_ut"):
        if state and (key := normalise_city(city)):
            counts.setdefault(key, Counter())[state] += 1
    return {
        key: min(states, key=lambda code: (-states[code], code)) for key, states in counts.items()
    }


def year_games(year: int) -> Counter[int]:
    games: Counter[int] = Counter()
    pairs = completed_matches().filter(time__gte=year_start(year), time__lt=year_start(year + 1))
    for one, two in pairs.values_list("team_1_id", "team_2_id"):
        games.update(pk for pk in (one, two) if pk)
    return games


def overview() -> dict[str, Any]:
    city_counts = Counter(
        key for (raw,) in Team.objects.values_list("city") if (key := normalise_city(raw))
    )
    top = sorted(city_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:6]

    year = today().year
    games = year_games(year)
    if not games:
        year -= 1
        games = year_games(year)
    by_id = {t.id: t for t in Team.objects.filter(id__in=games)}
    busiest = sorted(by_id.values(), key=lambda t: (-games[t.id], team_name(t)))[:3]
    return {
        "year": year,
        "cities": [{"key": k, "label": city_label(k), "count": n} for k, n in top],
        "most_games": [
            {"name": team_name(t), "slug": t.slug or None, "city": t.city, "games": games[t.id]}
            for t in busiest
        ],
    }


def facets(text: str = "", city: str = "", active: bool = False) -> dict[str, Any]:
    teams = base_teams(text, city, active)
    total = teams.count()
    by_type = dict(teams.values_list("category").annotate(n=Count("id")))
    types = {t: by_type[t] for t in Team.CategoryTypes.values if by_type.get(t)}

    fallback = None
    searched = normalise_city(city) if city else normalise_city(text)
    if total == 0 and searched and (code := state_for_city(searched)):
        fallback = {
            "code": code,
            "label": str(StatesUTs(code).label),
            "count": Team.objects.filter(state_ut=code).count(),
        }

    return {
        **get_or_set("teams:facets:overview", overview, 300),
        "total": total,
        "types": types,
        "fallback": fallback,
    }
