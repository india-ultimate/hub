"""Teams rostering more playing players than their event allows."""

from urllib.parse import urlencode

from django.db.models import Count, Q, QuerySet

from server.core.models import Team
from server.tournament.models import Event, Registration

# What each limit counts: all playing players, or those of one matching
WHAT = {None: "player", "M": "male-matching player", "F": "female-matching player"}

# (matching or None for all, playing count, limit), for one limit a roster is past
Over = tuple[str | None, int, int]

_COUNTS = {
    "total": Count("id"),
    "male": Count("id", filter=Q(player__match_up="M")),
    "female": Count("id", filter=Q(player__match_up="F")),
}


def _counts(row: dict[str, int]) -> dict[str | None, int]:
    return {None: row["total"], "M": row["male"], "F": row["female"]}


def playing_counts(regs: QuerySet[Registration]) -> dict[str | None, int]:
    """Playing players in `regs`, in all and per matching."""
    return _counts(regs.filter(is_playing=True).aggregate(**_COUNTS))


def has_limit(event: Event) -> bool:
    return any(event.roster_limit(mu) is not None for mu in WHAT)


def over_limits(event: Event, counts: dict[str | None, int]) -> list[Over]:
    """Each of the event's limits that `counts` is past."""
    overs = []
    for mu in WHAT:
        limit = event.roster_limit(mu)
        if limit is not None and counts[mu] > limit:
            overs.append((mu, counts[mu], limit))
    return overs


def to_remove(overs: list[Over]) -> int:
    """The fewest players to remove to get under every limit: each one removed
    lowers the total and their own matching's count."""
    by = {mu: n - limit for mu, n, limit in overs}
    return max(by.get(None, 0), by.get("M", 0) + by.get("F", 0))


def plural(n: int, what: str) -> str:
    return f"{n} {what}{'' if n == 1 else 's'}"


def counted(mu: str | None, n: int) -> str:
    """'21 players', or of one matching '12 male-matching'"""
    return plural(n, WHAT[mu]) if mu is None else f"{n} {WHAT[mu].removesuffix(' player')}"


def describe(overs: list[Over]) -> str:
    """'5 players, the limit is 4; 3 female-matching players, the limit is 2'"""
    return "; ".join(f"{plural(n, WHAT[mu])}, the limit is {limit}" for mu, n, limit in overs)


def removal(overs: list[Over]) -> str:
    """Who must go: '1 female-matching player', or with the total too
    '6 players (at least 4 male-matching and 1 female-matching)'"""
    n = to_remove(overs)
    by = {mu: count - limit for mu, count, limit in overs if mu is not None}
    if sum(by.values()) == n:
        return " and ".join(plural(k, WHAT[mu]) for mu, k in by.items())
    least = " and ".join(counted(mu, k) for mu, k in by.items())
    return plural(n, WHAT[None]) + (f" (at least {least})" if by else "")


def teams_over_limit(event: Event) -> list[tuple[Team, list[Over]]]:
    """Each team past any of the event's limits, with those limits, most to remove first."""
    rows = (
        Registration.objects.filter(event=event, is_playing=True).values("team").annotate(**_COUNTS)
    )
    over = [(r["team"], o) for r in rows if (o := over_limits(event, _counts(r)))]
    teams = Team.objects.in_bulk([team for team, _ in over])
    out = [(teams[team], o) for team, o in over]
    return sorted(out, key=lambda t: (-to_remove(t[1]), t[0].name))


def removal_ticket_href(event: Event, team: Team, overs: list[Over]) -> str:
    """A new-ticket link asking to remove enough players, with blanks to fill."""
    n = to_remove(overs)
    who = "player" if n == 1 else "players"
    blanks = "\n".join(f"{i}. " for i in range(1, n + 1))
    return "/tickets/new?" + urlencode(
        {
            "category": "Tournament",
            "private": "1",  # it names players and asks for refunds
            "title": f"Remove {n} {who} from {team.name}'s roster for {event.title}",
            "description": (
                f"Our roster for {event.title} is over the limit: {describe(overs)}. "
                f"Please remove {removal(overs)} and refund them:\n{blanks}"
            ),
        }
    )
