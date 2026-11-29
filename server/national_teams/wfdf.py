import datetime
import html
import json
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import requests
from django.db import DataError, IntegrityError, transaction
from django.utils.text import slugify

from server.national_teams.matching import NameIndex, apply_match, normalise
from server.national_teams.models import InternationalEvent, Squad, SquadMember

HOST = "results.wfdf.sport"
HEADERS = {"User-Agent": "india-ultimate-hub"}
NO_INDIA = "No India team at this event"
TIMEOUT = 8
URL_MAX = 200
NAME_MAX = 150
NAME_EVENT_MAX = 100

AGES = "U17|U20|U24|Great Grand Master|Grand Master|Master"
DIVISIONS = "Mixed|Open|Women's|Womens"
INDIA_NAME = re.compile(rf"^India( ({AGES}|{DIVISIONS}))*$")
LABEL = re.compile(rf"^(?:India )?(?:({AGES}) )?({DIVISIONS})$")
AGE_BY_WORD = {
    "U17": Squad.Age.U17,
    "U20": Squad.Age.U20,
    "U24": Squad.Age.U24,
    "Master": Squad.Age.MASTERS,
    "Grand Master": Squad.Age.GRAND_MASTERS,
    "Great Grand Master": Squad.Age.GREAT_GRAND_MASTERS,
}
SURFACES = {
    "beach": InternationalEvent.Surface.BEACH,
    "outdoor": InternationalEvent.Surface.GRASS,
    "indoor": InternationalEvent.Surface.INDOOR,
}
PLACE_WORDS = {"gold": 1, "silver": 2, "bronze": 3}


class WfdfError(Exception):
    pass


@dataclass
class ImportReport:
    event: InternationalEvent | None = None
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass
class Team:
    team_id: int
    label: str
    placing: int | None


@dataclass
class Rostered:
    wfdf_player_id: int
    name: str
    games: int | None
    assists: int | None
    goals: int | None


@dataclass
class Event:
    name: str
    start: datetime.date
    end: datetime.date | None
    surface: str
    teams: list[Team]


def install_base(url: str) -> str | None:
    parts = urlparse(url.strip())
    segment = parts.path.strip("/").split("/")[0]
    if parts.scheme not in ("http", "https") or parts.hostname != HOST or not segment:
        return None
    base = f"https://{HOST}/{segment}/"
    return base if len(base) <= URL_MAX else None


def fetch(url: str) -> str:
    try:
        response = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        response.raise_for_status()
    except requests.RequestException as e:
        raise WfdfError(f"Could not read {url}: {e}") from e
    return response.text


def list_installs() -> list[str]:
    slugs = re.findall(r'href="([\w-]+)/"', fetch(f"https://{HOST}/"))
    return [f"https://{HOST}/{slug}/" for slug in dict.fromkeys(slugs)]


def classify(label: str) -> tuple[str, str] | None:
    found = LABEL.match(html.unescape(label).strip())
    if not found:
        return None
    return found.group(2).replace("Womens", "Women's"), AGE_BY_WORD.get(
        found.group(1), Squad.Age.OPEN
    )


def parse_json_event(data: dict[str, Any]) -> Event:
    season = data["season"]
    series = {s["series_id"]: s["name"] for s in data["series"]}
    india = {c["country_id"] for c in data["countries"] if c["abbreviation"] == "IND"}
    teams = []
    for t in data["teams"]:
        if t["country"] in india and INDIA_NAME.match(t["name"]):
            label = series[t["series"]] if t["name"] == "India" else t["name"]
            placing = t.get("final_standing") or t.get("final_standing_calculated") or None
            teams.append(Team(t["team_id"], label, placing))
    start = datetime.date.fromisoformat(season["starttime"][:10])
    end = season.get("endtime")
    return Event(
        season["name"],
        start,
        datetime.date.fromisoformat(end[:10]) if end else None,
        SURFACES.get(season.get("type"), InternationalEvent.Surface.GRASS),
        teams,
    )


def place_number(text: str) -> int | None:
    text = text.strip().lower()
    found = re.match(r"(\d+)(?:st|nd|rd|th)$", text)
    return PLACE_WORDS.get(text) or (int(found.group(1)) if found else None)


def parse_standings(page: str) -> dict[int, int]:
    placings: dict[int, int] = {}
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        first = re.match(r"\s*<td[^>]*>([^<]*)</td>", row)
        place = place_number(first.group(1)) if first else None
        if place:
            for team_id in re.findall(r"view=teamcard&amp;team=(\d+)", row):
                placings[int(team_id)] = place
    return placings


GAME_DAY = re.compile(r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) (\d{1,2})\.(\d{1,2})\.(\d{4})")


def game_dates(page: str) -> list[datetime.date]:
    days = []
    for day, month, year in GAME_DAY.findall(page):
        try:
            days.append(datetime.date(int(year), int(month), int(day)))
        except ValueError:
            continue
    return days


def parse_html_event(base: str) -> Event:
    seasons = fetch(f"{base}?view=seasonlist")
    found = re.search(r"season=([\w-]+)", seasons)
    if not found:
        raise WfdfError("No season found on this WFDF event")
    season_id = found.group(1)
    heading = re.search(r"<h3>([^<]+)</h3>", seasons)
    name = html.unescape(heading.group(1)).strip() if heading else season_id
    year = re.search(r"20\d\d", name) or re.search(r"20\d\d", season_id)
    short = re.search(r"(\d\d)$", season_id)
    if year:
        start_year = int(year.group())
    elif short:
        start_year = 2000 + int(short.group(1))
    else:
        raise WfdfError("Could not tell which year this WFDF event was in")
    page = fetch(f"{base}?view=teams&season={season_id}")
    placings = parse_standings(fetch(f"{base}?view=teams&season={season_id}&list=bystandings"))
    teams = {}
    for team_id, raw in re.findall(r"view=teamcard&amp;team=(\d+)'>([^<]+)</a>", page):
        label = html.unescape(raw).strip()
        if INDIA_NAME.match(label):
            teams[int(team_id)] = Team(int(team_id), label, placings.get(int(team_id)))
    surface = "Beach" if "BUC" in name or "Beach" in name else "Grass"
    try:
        days = game_dates(
            fetch(f"{base}?view=games&season={season_id}&filter=tournaments&group=all")
        )
    except WfdfError:
        days = []
    start, end = (min(days), max(days)) if days else (datetime.date(start_year, 1, 1), None)
    return Event(name, start, end, surface, list(teams.values()))


def fetch_event(base: str) -> Event:
    body = fetch(f"{base}index.php?view=live/api&entity=reference")
    try:
        data = json.loads(body)
    except ValueError:
        return parse_html_event(base)
    try:
        return parse_json_event(data)
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise WfdfError("Unexpected data from WFDF") from e


def number(cell: str) -> int | None:
    return int(cell) if cell.strip().isdecimal() else None


def parse_roster(page: str) -> list[Rostered]:
    if "<th>Name</th>" not in page:
        raise WfdfError("Unexpected roster page from WFDF")
    cell = r"<td[^>]*>([^<]*)</td>"
    rows = re.findall(rf"player=(\d+)'>([^<]*)</a></td>{cell}{cell}{cell}{cell}{cell}", page)
    if not rows and "player=" in page:
        raise WfdfError("Unexpected roster page from WFDF")
    return [
        Rostered(
            int(pid),
            " ".join(html.unescape(name).split())[:NAME_MAX],
            number(g),
            number(a),
            number(s),
        )
        for pid, name, _events, g, a, s, _total in rows
    ]


def parse_scores(page: str) -> dict[int, tuple[int | None, int | None, int | None]]:
    cell = r"<td[^>]*>([^<]*)</td>"
    rows = re.findall(rf"player=(\d+)'>[^<]*</a></td>{cell}{cell}{cell}{cell}{cell}", page)
    return {int(pid): (number(g), number(a), number(s)) for pid, _team, g, a, _avg, s in rows}


def with_scores(base: str, team_id: int, roster: list[Rostered]) -> list[Rostered]:
    try:
        scores = parse_scores(fetch(f"{base}?view=scorestatus&team={team_id}"))
    except WfdfError:
        return roster
    for r in roster:
        if r.wfdf_player_id in scores:
            r.games, r.assists, r.goals = scores[r.wfdf_player_id]
    return roster


def unique_slug(name: str) -> str:
    base = slugify(name) or "event"
    slug, n = base, 1
    while InternationalEvent.objects.filter(slug=slug).exists():
        slug, n = f"{base}-{n}", n + 1
    return slug


def save_squad(
    event: InternationalEvent, team: Team, pair: tuple[str, str], roster: list[Rostered]
) -> tuple[Squad, bool, list[SquadMember], list[str]]:
    squad = (
        Squad.objects.select_for_update().filter(event=event, wfdf_team_id=team.team_id).first()
        or Squad.objects.select_for_update()
        .filter(event=event, division=pair[0], age=pair[1], wfdf_team_id__isnull=True)
        .first()
    )
    is_new = squad is None
    if squad is None:
        squad = Squad(event=event, division=pair[0], age=pair[1])
    squad.wfdf_team_id = team.team_id
    if team.placing is not None:
        squad.placing = team.placing
    squad.save()
    members = []
    index = NameIndex()
    handmade = {
        normalise(m.name): m
        for m in squad.members.filter(wfdf_player_id__isnull=True).order_by("pk")
    }
    removed = set(squad.removed_wfdf_ids or [])
    for r in roster:
        if r.wfdf_player_id in removed:
            continue
        stats = {"games": r.games, "assists": r.assists, "goals": r.goals}
        adopted = handmade.pop(normalise(r.name), None)
        if adopted and not squad.members.filter(wfdf_player_id=r.wfdf_player_id).exists():
            for key, value in {"wfdf_player_id": r.wfdf_player_id, **stats}.items():
                setattr(adopted, key, value)
            adopted.save()
            member = adopted
        else:
            member, _ = SquadMember.objects.update_or_create(
                squad=squad,
                wfdf_player_id=r.wfdf_player_id,
                defaults={"name": r.name, **stats},
            )
        apply_match(member, index)
        members.append(member)
    gone = squad.members.filter(wfdf_player_id__isnull=False).exclude(
        wfdf_player_id__in=[r.wfdf_player_id for r in roster]
    )
    return squad, is_new, members, [m.name for m in gone]


def slot_taken(base: str, pair: tuple[str, str], team: Team) -> bool:
    return (
        Squad.objects.filter(event__wfdf_url=base, division=pair[0], age=pair[1])
        .filter(wfdf_team_id__isnull=False)
        .exclude(wfdf_team_id=team.team_id)
        .exists()
    )


def import_event(url: str) -> ImportReport:
    report = ImportReport()
    base = install_base(url)
    if base is None:
        report.error = "Not a results.wfdf.sport event link"
        return report
    try:
        parsed = fetch_event(base)
        if not parsed.teams:
            report.error = NO_INDIA
            return report
        planned: list[tuple[Team, tuple[str, str], list[Rostered]]] = []
        seen: set[tuple[str, str]] = set()
        for team in parsed.teams:
            pair = classify(team.label)
            if pair is None or pair in seen or slot_taken(base, pair, team):
                report.skipped.append(team.label)
                continue
            seen.add(pair)
            roster = parse_roster(fetch(f"{base}?view=playerlist&team={team.team_id}"))
            planned.append((team, pair, with_scores(base, team.team_id, roster)))
    except (WfdfError, ValueError, AttributeError) as e:
        report.error = str(e)
        return report
    if not planned:
        report.error = "No India squad could be placed"
        return report
    try:
        with transaction.atomic():
            save_event(base, parsed, planned, report)
    except (IntegrityError, DataError):
        report.event = None
        report.created, report.updated, report.counts, report.missing = [], [], {}, []
        report.error = "Could not save this import, please try again"
    return report


def save_event(
    base: str,
    parsed: Event,
    planned: list[tuple[Team, tuple[str, str], list[Rostered]]],
    report: ImportReport,
) -> None:
    event, created = InternationalEvent.objects.get_or_create(
        wfdf_url=base,
        defaults={
            "name": parsed.name[:NAME_EVENT_MAX],
            "slug": unique_slug(parsed.name[:NAME_EVENT_MAX]),
            "start_date": parsed.start,
            "end_date": parsed.end,
            "surface": parsed.surface,
        },
    )
    report.event = event
    placeholder = event.start_date == datetime.date(event.start_date.year, 1, 1)
    if not created and placeholder and event.end_date in (None, event.start_date):
        event.start_date, event.end_date = parsed.start, parsed.end
        event.save(update_fields=["start_date", "end_date"])
    for team, pair, roster in planned:
        squad, is_new, members, gone = save_squad(event, team, pair, roster)
        (report.created if is_new else report.updated).append(squad.name)
        report.missing += [f"{name} ({squad.name})" for name in gone]
        for m in members:
            report.counts[m.status] = report.counts.get(m.status, 0) + 1
