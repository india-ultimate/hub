"""Which public pages are cached, and which tournament or player each belongs to."""

import re
from urllib.parse import urlencode

from django.http import HttpRequest
from django.urls import ResolverMatch

from server.cache import store

# Every public GET here: none reads request.user, so every viewer gets the
# same body. Each route lists the query params its view reads; a request with
# any other, or a repeated one, is not cached.
_BY_QUERY = frozenset({"id", "slug"})
_NONE: frozenset[str] = frozenset()
_MAX_YEAR = 9999  # The cards view's limit on `year`.
_BOOLS = {
    **dict.fromkeys(("1", "on", "t", "true", "y", "yes"), True),
    **dict.fromkeys(("0", "off", "f", "false", "n", "no"), False),
}
ROUTES = {
    "api/tournaments": (store.ALL, _NONE),
    "api/tournaments/public": (store.ALL, frozenset({"year", "recent"})),
    "api/tournament": ("query", _BY_QUERY),
    "api/tournament/pools": ("query", _BY_QUERY),
    "api/tournament/cross-pool": ("query", _BY_QUERY),
    "api/tournament/brackets": ("query", _BY_QUERY),
    "api/tournament/position-pools": ("query", _BY_QUERY),
    "api/tournament/swiss-rounds": ("query", _BY_QUERY),
    "api/tournament/<tournament_id>/matches": ("path", _NONE),
    "api/tournament/<tournament_id>/fields": ("path", _NONE),
    "api/tournament/slug/<slug>/matches": ("path", _NONE),
    "api/tournament/slug/<slug>/fields": ("path", _NONE),
    "api/tournament/slug/<slug>/videos": ("path", _NONE),
    "api/tournament/<tournament_slug>/team/<team_slug>/matches": ("path", _NONE),
    "api/tournament/<tournament_slug>/leaderboard": ("path", _NONE),
    "api/v1/tournament/<tournament_slug>/team/<team_slug>/roster": ("path", _NONE),
    "api/v2/tournament/<tournament_slug>/team/<team_slug>/roster": ("path", _NONE),
    "api/v2/tournament/<tournament_slug>/team/<team_slug>/roster-points": ("path", _NONE),
    "api/match/<match_id>": ("path", _NONE),
    "api/match/<match_id>/stats": ("path", _NONE),
    "api/player-profile/<slug>": ("player", _NONE),
}


def page_path(match: ResolverMatch, request: HttpRequest) -> str | None:
    """The page's cache key path, built from what the view reads, or None if it isn't cacheable."""
    if match.route not in ROUTES:
        return None
    kind, allowed = ROUTES[match.route]
    given = request.GET
    if any(k not in allowed or len(given.getlist(k)) > 1 for k in given):
        return None
    if match.route == "api/tournaments/public":
        return _cards_path(request)
    if kind == "query":
        target = _query_target(match, request)
        return target and f"{request.path}?{urlencode([target])}"
    path = request.path
    if "match_id" in match.kwargs or "tournament_id" in match.kwargs:
        # Every spelling of the id the view reads shares one page.
        ids = {k: _id(v) for k, v in match.kwargs.items() if k in ("match_id", "tournament_id")}
        if None in ids.values():
            return None
        path = "/" + re.sub(r"<(\w+)>", lambda m: ids.get(m[1]) or match.kwargs[m[1]], match.route)
    query = urlencode(sorted(given.items()))
    return f"{path}?{query}" if query else path


def _cards_path(request: HttpRequest) -> str | None:
    """The cards' key path, from what the view makes of its params: no year when recent."""
    recent = as_bool(request.GET.get("recent", "false"))
    year = request.GET.get("year")
    found = None if year is None else _id(year)
    if recent is None or (year is not None and (found is None or int(found) > _MAX_YEAR)):
        return None
    params = [("recent", "1")] if recent else [("year", found)] if found else []
    return f"{request.path}?{urlencode(params)}" if params else request.path


def as_bool(text: str) -> bool | None:
    """What pydantic reads a bool param as, or None if it rejects it."""
    return _BOOLS.get(text.lower())


def _query_target(match: ResolverMatch, request: HttpRequest) -> tuple[str, str] | None:
    """The one param a by-query view reads, canonical: the id if given, else the slug."""
    given = request.GET.get("id")
    # The pools view treats id=0 as missing; the others take any id.
    if given is not None and not (match.route == "api/tournament/pools" and given == "0"):
        found = _id(given)
        return None if found is None else ("id", found)
    slug = request.GET.get("slug")
    return ("slug", slug) if slug else None


def _id(value: object) -> str | None:
    """A positive integer in its one canonical spelling, else None."""
    text = str(value)
    if not re.fullmatch("[0-9]+", text):
        return None
    return text.lstrip("0") or None


def scope(match: ResolverMatch, request: HttpRequest) -> str | None:
    """The tournament (or `p{id}` player) a public page belongs to, or ALL, or None if unknown or not cached.

    Reads the same input, in the same order, as the page's view. It can raise
    on a database or a malformed request, which the view will report itself.
    """
    if match.route not in ROUTES:
        return None
    from server.core.models import Player
    from server.tournament.models import Match, Tournament

    kind = ROUTES[match.route][0]
    if kind == store.ALL:
        return store.ALL
    if kind == "player":
        player_slug: str = match.kwargs["slug"]
        found = store.player_by_slug(
            player_slug,
            lambda: Player.objects.filter(slug=player_slug).values_list("id", flat=True).first(),
        )
        return None if found is None else f"p{found}"
    if "match_id" in match.kwargs:
        found_id = _id(match.kwargs["match_id"])
        if found_id is None:
            return None
        match_id: str = found_id
        return store.match_tournament(
            match_id,
            lambda: (
                Match.objects.filter(id=match_id).values_list("tournament_id", flat=True).first()
            ),
        )
    slug: str | None
    if kind == "query":
        target = _query_target(match, request)
        if target is None:
            return None
        if target[0] == "id":
            return target[1]
        slug = target[1]
    else:
        if "tournament_id" in match.kwargs:
            return _id(match.kwargs["tournament_id"])
        slug = match.kwargs.get("slug") or match.kwargs.get("tournament_slug")
    if not slug:
        return None
    name: str = slug
    return store.slug_tournament(
        name,
        lambda: Tournament.objects.filter(event__slug=name).values_list("id", flat=True).first(),
    )
