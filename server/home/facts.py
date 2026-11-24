import datetime
import random
from collections import Counter, defaultdict
from collections.abc import Callable
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Count, F, Q, QuerySet, Sum
from django.db.models.functions import ExtractDay, ExtractMonth, ExtractYear, Greatest

from server.accreditation.models import Accreditation
from server.core.models import Player, Team
from server.election.models import Election, RankedVote
from server.home.cities import city_label, normalise_city
from server.tournament.models import Event, Match, Tournament
from server.utils import today
from server.wrapped.models import PlayerWrapped

JANUARY = 1
DECEMBER = 12

FamilyFn = Callable[[random.Random], list[dict[str, Any]]]
FAMILIES: list[FamilyFn] = []

SECOND_PLACE = 2
DASH = "\u2013"
KOLKATA = ZoneInfo("Asia/Kolkata")
UNIVERSE_WINNING_SCORE = 13
RIVALRY_POOL = 10
SPIRIT_MIN_GAMES = 10
CITY_MIN_TEAMS = 3
SPOTLIGHT_COUNT = 3
FINISHED_MIN_TEAMS = 4
TEAM_LINK = "/team/{}"
TOURNAMENT_LINK = "/tournament/{}"


def family(func: FamilyFn) -> FamilyFn:
    FAMILIES.append(func)
    return func


def fact(
    key: str, value: Any, label: str, detail: str = "", link: str | None = None
) -> dict[str, Any]:
    return {"family": key, "value": str(value), "label": label, "detail": detail, "link": link}


def completed_matches() -> QuerySet[Match]:
    return Match.objects.filter(status=Match.Status.COMPLETED).exclude(
        score_team_1=0, score_team_2=0
    )


def played_matches() -> QuerySet[Match]:
    return completed_matches().filter(team_1__isnull=False, team_2__isnull=False)


def in_kolkata(matches: QuerySet[Match]) -> Any:
    return matches.annotate(
        local_year=ExtractYear("time", tzinfo=KOLKATA),
        local_month=ExtractMonth("time", tzinfo=KOLKATA),
        local_day=ExtractDay("time", tzinfo=KOLKATA),
    )


def year_start(year: int) -> datetime.datetime:
    return datetime.datetime(year, 1, 1, tzinfo=KOLKATA)


def tournament_link(tournament: Tournament) -> str | None:
    slug = tournament.event.slug
    return TOURNAMENT_LINK.format(slug) if slug else None


def team_link(team: Team) -> str | None:
    return TEAM_LINK.format(team.slug) if team.slug else None


def team_name(team: Team) -> str:
    return team.name.strip()


def to_id(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def plural(n: int, one: str, many: str) -> str:
    return one if n == 1 else many


def ordinal(n: int) -> str:
    suffix = "th" if n % 100 in (11, 12, 13) else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def finished_tournaments() -> QuerySet[Tournament]:
    return (
        Tournament.objects.filter(status=Tournament.Status.COMPLETED)
        .annotate(size=Count("teams"))
        .filter(size__gte=FINISHED_MIN_TEAMS)
        .select_related("event")
    )


def final_between(tournament: Tournament, first_id: int, second_id: int) -> Match | None:
    return (
        completed_matches()
        .filter(tournament=tournament, name__icontains="final")
        .filter(
            Q(team_1_id=first_id, team_2_id=second_id) | Q(team_1_id=second_id, team_2_id=first_id)
        )
        .order_by("-time", "-id")
        .first()
    )


def winner_loser(match: Match) -> tuple[Team, Team, int, int]:
    assert match.team_1 and match.team_2  # noqa: S101
    if match.score_team_1 >= match.score_team_2:
        return match.team_1, match.team_2, match.score_team_1, match.score_team_2
    return match.team_2, match.team_1, match.score_team_2, match.score_team_1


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
    counts = [
        (Player.objects.count(), "player", "players"),
        (Team.objects.count(), "team", "teams"),
        (len(cities), "city", "cities"),
        (states, "state or UT", "states & UTs"),
        (Tournament.objects.count(), "tournament", "tournaments"),
        (points, "point played", "points played"),
    ]
    return [{"value": n, "label": plural(n, one, many)} for n, one, many in counts]


def first_hub_event() -> Event | None:
    return Event.objects.filter(tournament__match__isnull=False).order_by("start_date").first()


def first_hub_year() -> int | None:
    event = first_hub_event()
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


@family
def community(rng: random.Random) -> list[dict[str, Any]]:
    players = Player.objects.count()
    if not players:
        return []
    women = Player.objects.filter(gender=Player.GenderTypes.FEMALE).count()
    accredited = Accreditation.objects.filter(is_valid=True).values("player").distinct().count()
    women_share = (
        [
            fact(
                "community",
                f"{round(100 * women / players)}%",
                "of players are women",
                f"Of {players:,} {plural(players, 'player', 'players')} on Hub.",
            )
        ]
        if women
        else []
    )
    votes = RankedVote.objects.count()
    elections = Election.objects.count()
    return [
        fact("community", f"{players:,}", plural(players, "player on Hub", "players on Hub")),
        *women_share,
        fact(
            "community",
            f"{accredited:,}",
            plural(accredited, "accredited player", "accredited players"),
            "Players with a current WFDF accreditation.",
        ),
        fact(
            "community",
            f"{votes:,}",
            plural(votes, "vote cast", "votes cast"),
            f"Across {elections:,} India Ultimate "
            f"{plural(elections, 'election', 'elections')} run on Hub.",
        ),
    ]


@family
def first(rng: random.Random) -> list[dict[str, Any]]:
    event = first_hub_event()
    if not event:
        return []
    tournament = event.tournament
    games = Match.objects.filter(tournament=tournament).count()
    return [
        fact(
            "first",
            event.start_date.year,
            "first tournament run on Hub",
            f"{event.title}. "
            + (
                "Its only game was scheduled and scored here."
                if games == 1
                else f"All {games:,} games scheduled and scored here."
            ),
            tournament_link(tournament),
        )
    ]


@family
def universe(rng: random.Random) -> list[dict[str, Any]]:
    close = (
        played_matches()
        .annotate(top=Greatest("score_team_1", "score_team_2"))
        .filter(Q(score_team_1=F("score_team_2") + 1) | Q(score_team_2=F("score_team_1") + 1))
        .filter(top__gte=UNIVERSE_WINNING_SCORE)
    )
    count = close.count()
    if not count:
        return []
    latest = (
        close.exclude(time=None)
        .select_related("team_1", "team_2", "tournament__event")
        .order_by("-time", "-id")
        .first()
    )
    if not latest:
        return [
            fact(
                "universe",
                f"{count:,}",
                plural(count, "universe-point game", "universe-point games"),
                f"Won by a single point at {UNIVERSE_WINNING_SCORE}{DASH}{UNIVERSE_WINNING_SCORE - 1} or later.",
            )
        ]
    winner, loser, won, lost = winner_loser(latest)
    detail = (
        f"The latest: {team_name(winner)} {won}{DASH}{lost} {team_name(loser)}, "
        f"{latest.tournament.event.title}."
    )
    return [
        fact(
            "universe",
            f"{count:,}",
            plural(count, "universe-point game", "universe-point games"),
            detail,
            tournament_link(latest.tournament),
        )
    ]


@family
def rivalry(rng: random.Random) -> list[dict[str, Any]]:
    meetings = Counter(
        (min(one, two), max(one, two))
        for one, two in played_matches().values_list("team_1_id", "team_2_id")
    )
    ids = {team_id for pair in meetings for team_id in pair}
    names = {team.id: team_name(team) for team in Team.objects.filter(id__in=ids)}
    rows: list[tuple[int, str, str]] = []
    for (one, two), count in meetings.items():
        first_name, second_name = sorted((names[one], names[two]))
        rows.append((count, first_name, second_name))
    ranked = sorted(rows, key=lambda row: (-row[0], row[1], row[2]))[:RIVALRY_POOL]
    if not ranked:
        return []
    rank = rng.randrange(len(ranked))
    count, one_name, two_name = ranked[rank]
    detail = (
        f"{one_name} v {two_name}. No two teams have met more."
        if rank == 0
        else f"{one_name} v {two_name}, one of the most-played matchups."
    )
    return [fact("rivalry", f"{count:,}", plural(count, "meeting", "meetings"), detail)]


@family
def biggest(rng: random.Random) -> list[dict[str, Any]]:
    tournament = (
        Tournament.objects.annotate(size=Count("teams"))
        .select_related("event")
        .order_by("-size", "event__title")
        .first()
    )
    if not tournament or not tournament.size:
        return []
    return [
        fact(
            "biggest",
            f"{tournament.size:,}",
            plural(tournament.size, "team at one tournament", "teams at one tournament"),
            f"{tournament.event.title}, the biggest field yet.",
            tournament_link(tournament),
        )
    ]


@family
def busiest(rng: random.Random) -> list[dict[str, Any]]:
    days = Counter(
        time.astimezone(KOLKATA).date()
        for time in completed_matches().exclude(time=None).values_list("time", flat=True)
        if time
    )
    if not days:
        return []
    day, count = min(days.items(), key=lambda item: (-item[1], item[0]))
    return [
        fact(
            "busiest",
            f"{count:,}",
            plural(count, "game in one day", "games in one day"),
            f"{day.day} {day:%b %Y}, the busiest day yet.",
        )
    ]


@family
def regulars(rng: random.Random) -> list[dict[str, Any]]:
    team = Team.objects.annotate(n=Count("tournaments")).order_by("-n", "name").first()
    if not team or not team.n:
        return []
    return [
        fact(
            "regulars",
            f"{team.n:,}",
            plural(team.n, "tournament", "tournaments"),
            f"{team_name(team)}. More than any other team.",
            team_link(team),
        )
    ]


@family
def spotlight(rng: random.Random) -> list[dict[str, Any]]:
    finished = list(finished_tournaments().order_by("event__title", "id"))
    facts = []
    for tournament in rng.sample(finished, min(SPOTLIGHT_COUNT, len(finished))):
        seeding = tournament.current_seeding or {}
        champion_id, runner_up_id = to_id(seeding.get("1")), to_id(seeding.get("2"))
        champion = Team.objects.filter(id=champion_id).first() if champion_id else None
        if not champion:
            continue
        detail = f"{team_name(champion)} won."
        final = (
            final_between(tournament, champion_id, runner_up_id)
            if runner_up_id and champion_id
            else None
        )
        if final and final.team_1 and final.team_2:
            if final.team_1_id == champion_id:
                won, lost = final.score_team_1, final.score_team_2
                runner_up = final.team_2
            else:
                won, lost = final.score_team_2, final.score_team_1
                runner_up = final.team_1
            detail = f"{team_name(champion)} won, {won}{DASH}{lost} over {team_name(runner_up)}."
        facts.append(
            fact(
                "spotlight",
                f"{tournament.size:,}",
                f"{plural(tournament.size, 'team', 'teams')} at {tournament.event.title}",
                detail,
                tournament_link(tournament),
            )
        )
    return facts


@family
def city(rng: random.Random) -> list[dict[str, Any]]:
    counts = Counter(
        key
        for key in (normalise_city(raw) for raw in Team.objects.values_list("city", flat=True))
        if key
    )
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    eligible = [(rank, key, n) for rank, (key, n) in enumerate(ranked, 1) if n >= CITY_MIN_TEAMS]
    facts = []
    for rank, key, n in rng.sample(eligible, min(SPOTLIGHT_COUNT, len(eligible))):
        if rank == 1:
            detail = "The most of any city on Hub."
        elif rank == SECOND_PLACE:
            detail = f"Second only to {city_label(ranked[0][0])}."
        else:
            detail = f"{ordinal(rank)} most of any city on Hub."
        facts.append(
            fact("city", f"{n:,}", f"{plural(n, 'team', 'teams')} in {city_label(key)}", detail)
        )
    return facts


@family
def this_year(rng: random.Random) -> list[dict[str, Any]]:
    year = today().year
    pairs = list(
        played_matches()
        .filter(time__gte=year_start(year), time__lt=year_start(year + 1))
        .values_list("team_1_id", "team_2_id")
    )
    if not pairs:
        return []
    teams = {team_id for pair in pairs for team_id in pair}
    return [
        fact(
            "this_year",
            f"{len(pairs):,}",
            plural(len(pairs), f"game in {year}", f"games in {year}"),
            f"{len(teams):,} {plural(len(teams), 'team', 'teams')} so far, and counting.",
        )
    ]


def team_spirit_averages(year: int, min_games: int) -> list[tuple[Team, int, float]]:
    received: dict[int, list[int]] = defaultdict(list)
    played: Counter[int] = Counter()
    rows = (
        played_matches()
        .filter(time__gte=year_start(year), time__lt=year_start(year + 1))
        .values_list(
            "team_1_id", "team_2_id", "spirit_score_team_1__total", "spirit_score_team_2__total"
        )
    )
    for one, two, total_one, total_two in rows:
        played.update((one, two))
        if total_one:
            received[one].append(total_one)
        if total_two:
            received[two].append(total_two)
    teams = {team.id: team for team in Team.objects.filter(id__in=received)}
    scored = [
        (teams[team_id], played[team_id], sum(totals) / len(totals))
        for team_id, totals in received.items()
        if played[team_id] >= min_games
    ]
    return sorted(scored, key=lambda item: (-item[2], team_name(item[0])))


@family
def spirit(rng: random.Random) -> list[dict[str, Any]]:
    ranked = team_spirit_averages(today().year, SPIRIT_MIN_GAMES)
    if not ranked:
        return []
    team, _, average = ranked[0]
    return [
        fact(
            "spirit",
            f"{average:.1f}",
            "Spirit average",
            f"{team_name(team)}, the best this year.",
            team_link(team),
        )
    ]


@family
def on_this_day(rng: random.Random) -> list[dict[str, Any]]:
    now = today()
    final = (
        in_kolkata(played_matches())
        .filter(
            name__icontains="final",
            local_month=now.month,
            local_day=now.day,
            time__lt=year_start(now.year),
        )
        .exclude(Q(name__icontains="semi") | Q(name__icontains="quarter"))
        .exclude(score_team_1=F("score_team_2"))
        .select_related("team_1", "team_2", "tournament__event")
        .order_by("-time", "-id")
        .first()
    )
    if not final or not final.time:
        return []
    winner, loser, won, lost = winner_loser(final)
    return [
        fact(
            "on_this_day",
            f"{won}{DASH}{lost}",
            f"on this day in {final.local_year}",
            f"{team_name(winner)} beat {team_name(loser)} in the "
            f"{final.tournament.event.title} final.",
            tournament_link(final.tournament),
        )
    ]
