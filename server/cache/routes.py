"""Which public pages are cached, and which tournament each belongs to."""

from urllib.parse import urlencode

from django.http import HttpRequest
from django.urls import ResolverMatch

from server.cache import store

# Every public GET here: none reads request.user, so every viewer gets the
# same body. Each route lists the query params its view reads; a request with
# any other, or a repeated one, is not cached.
_BY_QUERY = frozenset({"id", "slug"})
_NONE: frozenset[str] = frozenset()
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
    """The page's cache key path, its allowed params sorted, or None if it isn't cacheable."""
    if match.route not in ROUTES:
        return None
    allowed = ROUTES[match.route][1]
    given = request.GET
    if any(k not in allowed or len(given.getlist(k)) > 1 for k in given):
        return None
    query = urlencode(sorted(given.items()))
    return f"{request.path}?{query}" if query else request.path


def _id(value: object) -> str | None:
    """A positive integer in its one canonical spelling, else None."""
    try:
        number = int(str(value))
    except ValueError:
        return None
    return str(number) if number > 0 else None


def scope(match: ResolverMatch, request: HttpRequest) -> str | None:
    """The tournament a public page belongs to, or ALL, or None if unknown or not cached.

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
    if kind == "query":
        given = request.GET.get("id")
        # The pools view treats id=0 as missing; the others take any id.
        if given is not None and not (match.route == "api/tournament/pools" and given == "0"):
            return _id(given)
        slug = request.GET.get("slug")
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
