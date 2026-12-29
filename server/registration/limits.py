"""Teams rostering more playing players than their event allows."""

from urllib.parse import urlencode

from django.db.models import Count

from server.core.models import Team
from server.tournament.models import Event, Registration


def playing_count(event: Event, team: Team) -> int:
    return Registration.objects.filter(event=event, team=team, is_playing=True).count()


def over_limit(event: Event, team: Team) -> int:
    """How many players above the limit; 0 when within it or there is none."""
    limit = event.roster_limit()
    return 0 if limit is None else max(0, playing_count(event, team) - limit)


def teams_over_limit(event: Event) -> list[tuple[Team, int, int]]:
    """(team, playing count, how many over), most over first."""
    limit = event.roster_limit()
    if limit is None:
        return []
    rows = (
        Registration.objects.filter(event=event, is_playing=True)
        .values("team")
        .annotate(n=Count("id"))
        .filter(n__gt=limit)
        .order_by("-n", "team__name")
    )
    teams = Team.objects.in_bulk([r["team"] for r in rows])
    return [(teams[r["team"]], r["n"], r["n"] - limit) for r in rows]


def removal_ticket_href(event: Event, team: Team, over: int) -> str:
    """A new-ticket link asking to remove `over` players, with blanks to fill."""
    limit = event.roster_limit() or 0
    count = limit + over
    who = "player" if over == 1 else "players"
    blanks = "\n".join(f"{i}. " for i in range(1, over + 1))
    return "/tickets/new?" + urlencode(
        {
            "category": "Tournament",
            "title": f"Remove {over} {who} from {team.name}'s roster for {event.title}",
            "description": (
                f"Our roster for {event.title} has {count} players, over the limit "
                f"of {limit}. Please remove these players and refund them:\n{blanks}"
            ),
        }
    )
