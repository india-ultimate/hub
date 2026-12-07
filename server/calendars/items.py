import datetime
from dataclasses import dataclass, field, replace
from functools import reduce
from operator import or_
from typing import Any

from django.db.models import Exists, OuterRef, Q, QuerySet

from server.accreditation.models import Accreditation
from server.announcements.key_dates import stored_rows
from server.announcements.models import Announcement
from server.core.models import CollegeId, Player, Team, User
from server.election.models import Election
from server.forms.models import Form
from server.season.models import Season
from server.series.models import Series, SeriesRosterInvitation
from server.subscription.models import Subscription
from server.tournament.models import EventRosterInvitation, Match, Registration, Tournament
from server.utils import KOLKATA


@dataclass(frozen=True)
class Item:
    uid: str
    kind: str
    title: str
    start: datetime.date | datetime.datetime
    end: datetime.date | datetime.datetime | None
    wall_clock: bool
    link: str
    mine: bool = False
    location: str = ""
    description: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


ONE_DAY = datetime.timedelta(days=1)

REGISTRATION_KINDS = [
    ("team_reg_opens", "Team registration opens", "team_registration_start_date"),
    ("team_reg_closes", "Team registration closes", "team_registration_end_date"),
    ("team_partial_deadline", "Partial-roster deadline", "team_partial_registration_end_date"),
    ("team_late_ends", "Late team entry ends", "team_late_penalty_end_date"),
    ("player_reg_opens", "Player registration opens", "player_registration_start_date"),
    ("player_reg_closes", "Player registration closes", "player_registration_end_date"),
    ("player_late_ends", "Late player entry ends", "player_late_penalty_end_date"),
]


def _in(prefix: str, start: datetime.date, end: datetime.date) -> Q:
    return Q(**{f"{prefix}__range": (start, end)})


def _overlaps(first: str, last: str, start: datetime.date, end: datetime.date) -> Q:
    return Q(**{f"{first}__lte": end, f"{last}__gte": start})


def _logo(file: Any, url: str | None = "") -> str:
    return str(file.url) if file else url or ""


def _tournament_extra(tournament: Tournament) -> dict[str, Any]:
    event = tournament.event
    return {
        "slug": event.slug,
        "title": event.title,
        "type": event.type,
        "logo": _logo(tournament.logo_light),
    }


def _team(team: Team) -> dict[str, Any]:
    return {
        "id": team.pk,
        "name": team.name,
        "slug": team.slug,
        "logo": _logo(team.image, team.image_url),
    }


def _published() -> QuerySet[Tournament]:
    return Tournament.objects.exclude(status=Tournament.Status.DRAFT).select_related("event")


def _public_tournament_items(
    tournaments: QuerySet[Tournament], start: datetime.date, end: datetime.date
) -> list[Item]:
    items = []
    for tournament in tournaments:
        event = tournament.event
        extra = {"tournament": _tournament_extra(tournament)}
        if event.start_date <= end and event.end_date >= start:
            items.append(
                Item(
                    f"tournament-{event.pk}",
                    "tournament",
                    event.title,
                    event.start_date,
                    event.end_date,
                    False,
                    f"/tournament/{event.slug}",
                    location=event.location,
                    extra=extra,
                )
            )
        for kind, title, attr in REGISTRATION_KINDS:
            day = getattr(event, attr)
            if day is not None and start <= day <= end:
                items.append(
                    Item(
                        f"{kind}-{event.pk}",
                        kind,
                        title,
                        day,
                        day,
                        False,
                        f"/tournament/{event.slug}/register/",
                        location=event.location,
                        description=event.title,
                        extra=extra,
                    )
                )
    return items


def _match_items(
    matches: QuerySet[Match],
    *,
    mine: bool,
    wards: dict[tuple[int, int], str] | None = None,
    my_teams: tuple[set[tuple[int, int]], set[int]] | None = None,
) -> list[Item]:
    items = []
    matches = matches.filter(
        time__isnull=False, team_1__isnull=False, team_2__isnull=False
    ).select_related("tournament__event", "team_1", "team_2", "field", "stats")
    for match in matches:
        assert match.time and match.team_1 and match.team_2  # noqa: S101
        tournament = match.tournament
        event = tournament.event
        field = match.field
        detail: dict[str, Any] = {
            "id": match.pk,
            "status": match.status,
            "team_1": _team(match.team_1),
            "team_2": _team(match.team_2),
            "field": {"name": field.name, "location_url": field.location_url} if field else None,
        }
        if match.status == Match.Status.COMPLETED:
            detail["score"] = [match.score_team_1, match.score_team_2]
        stats = getattr(match, "stats", None)
        if stats:
            detail["stats"] = {
                "status": stats.status,
                "score_team_1": stats.score_team_1,
                "score_team_2": stats.score_team_2,
            }
        extra: dict[str, Any] = {"tournament": _tournament_extra(tournament), "match": detail}
        ward = next(
            (
                wards[key]
                for team in (match.team_1, match.team_2)
                if wards and (key := (event.pk, team.pk)) in wards
            ),
            None,
        )
        if ward:
            extra["ward"] = ward
        if my_teams:
            registered, admined = my_teams
            mine_id = next(
                (
                    team.pk
                    for team in (match.team_1, match.team_2)
                    if (event.pk, team.pk) in registered or team.pk in admined
                ),
                None,
            )
            if mine_id:
                detail["my_team"] = mine_id
        items.append(
            Item(
                f"match-{match.pk}",
                "match",
                f"{match.team_1.name} vs {match.team_2.name}",
                match.time,
                match.time + datetime.timedelta(minutes=match.duration_mins),
                True,
                f"/tournament/{event.slug}/schedule?match={match.pk}",
                mine,
                " · ".join(filter(None, [field.name if field else "", event.location])),
                event.title,
                extra,
            )
        )
    return items


def _matches_in(start: datetime.date, end: datetime.date) -> QuerySet[Match]:
    return Match.objects.exclude(tournament__status=Tournament.Status.DRAFT).filter(
        time__date__range=(start, end)
    )


def tournament_dates(start: datetime.date, end: datetime.date) -> list[Item]:
    deadlines = (_in(f"event__{attr}", start, end) for _, _, attr in REGISTRATION_KINDS)
    return _public_tournament_items(
        _published().filter(
            _overlaps("event__start_date", "event__end_date", start, end) | reduce(or_, deadlines)
        ),
        start,
        end,
    )


def public_items(start: datetime.date, end: datetime.date) -> list[Item]:
    items = tournament_dates(start, end)
    for series in Series.objects.filter(
        _overlaps("start_date", "end_date", start, end)
        | _overlaps(
            "player_transfer_window_start_date", "player_transfer_window_end_date", start, end
        )
    ):
        link = f"/series/{series.slug}"
        if series.start_date <= end and series.end_date >= start:
            items.append(
                Item(
                    f"series-{series.pk}",
                    "series",
                    series.name,
                    series.start_date,
                    series.end_date,
                    False,
                    link,
                )
            )
        opens = series.player_transfer_window_start_date
        closes = series.player_transfer_window_end_date
        if opens and closes and opens <= end and closes >= start:
            items.append(
                Item(
                    f"series_transfer-{series.pk}",
                    "series_transfer",
                    "Transfer window",
                    opens,
                    closes,
                    False,
                    link,
                    description=series.name,
                )
            )
    first = datetime.datetime.combine(start, datetime.time.min, KOLKATA)
    after = datetime.datetime.combine(end + ONE_DAY, datetime.time.min, KOLKATA)
    for election in Election.objects.filter(
        is_active=True, start_date__lt=after, end_date__gte=first
    ):
        items.append(
            Item(
                f"election-{election.pk}",
                "election",
                election.title,
                election.start_date,
                election.end_date,
                False,
                f"/election/{election.pk}",
            )
        )
    for season in Season.objects.filter(
        _in("start_date", start, end) | _in("end_date", start, end)
    ):
        for kind, verb, day in (
            ("season_starts", "starts", season.start_date),
            ("season_ends", "ends", season.end_date),
        ):
            if start <= day <= end:
                items.append(
                    Item(
                        f"{kind}-{season.pk}",
                        kind,
                        f"{season.name} {verb}",
                        day,
                        day,
                        False,
                        "/dashboard",
                    )
                )
    closing = Form.objects.filter(is_active=True, closes_at__gte=first, closes_at__lt=after)
    for form in closing.only("id", "slug", "title", "closes_at"):
        if form.closes_at is None:
            continue
        items.append(
            Item(
                f"form_closes-{form.pk}",
                "form_closes",
                form.title,
                form.closes_at,
                form.closes_at,
                False,
                f"/forms/{form.slug}",
                description="Form closes",
                extra={"form": {"id": form.pk, "slug": form.slug}},
            )
        )
    return [*items, *_date_items(start, end, members_only=False)]


def members_items(start: datetime.date, end: datetime.date) -> list[Item]:
    return _date_items(start, end, members_only=True)


def _date_items(start: datetime.date, end: datetime.date, *, members_only: bool) -> list[Item]:
    items = []
    posts = (
        Announcement.objects.filter(is_published=True, is_members_only=members_only)
        .exclude(key_dates=[])
        .only("id", "slug", "title", "key_dates")
    )
    for post in posts:
        seen: dict[datetime.date, int] = {}
        for row in stored_rows(post):
            day = datetime.date.fromisoformat(row["date"])
            n = seen[day] = seen.get(day, -1) + 1
            if start <= day <= end:
                items.append(
                    Item(
                        f"announcement_date-{post.pk}-{day:%Y%m%d}-{n}",
                        "announcement_date",
                        row["label"],
                        day,
                        day,
                        False,
                        f"/announcement/{post.slug}",
                        description=post.title,
                    )
                )
    return items


def followed_matches(team_ids: list[int], start: datetime.date, end: datetime.date) -> list[Item]:
    matches = _matches_in(start, end).filter(Q(team_1__in=team_ids) | Q(team_2__in=team_ids))
    return _match_items(matches, mine=False)


def _managed_items(user: User, start: datetime.date, end: datetime.date) -> list[Item]:
    directed = Exists(
        Tournament.directors.through.objects.filter(tournament=OuterRef("pk"), user=user)
    )
    managed = (
        _published()
        .filter(Q(directors=user) | Q(volunteers=user))
        .filter(_overlaps("event__start_date", "event__end_date", start, end))
        .annotate(is_director=directed)
        .distinct()
    )
    return [
        Item(
            f"tournament-{t.event.pk}",
            "tournament",
            t.event.title,
            t.event.start_date,
            t.event.end_date,
            False,
            f"/tournament/{t.event.slug}",
            True,
            t.event.location,
            extra={
                "tournament": _tournament_extra(t),
                "role": "director" if t.is_director else "volunteer",
            },
        )
        for t in managed
    ]


def _team_items(
    user: User,
    registrations: list[Registration],
    admin_teams: QuerySet[Team, Any],
    start: datetime.date,
    end: datetime.date,
) -> list[Item]:
    """Tournaments the user's team, or a ward's team, is playing in."""
    own = {r.event_id for r in registrations if r.player.user_id == user.pk}
    own |= set(Registration.objects.filter(team__in=admin_teams).values_list("event_id", flat=True))
    wards = {r.event_id: r.player.user.first_name for r in registrations if r.event_id not in own}
    tournaments = _published().filter(
        _overlaps("event__start_date", "event__end_date", start, end),
        event__in=[*own, *wards],
    )
    items = []
    for t in tournaments:
        extra: dict[str, Any] = {"tournament": _tournament_extra(t), "reason": "team"}
        if t.event_id not in own:
            extra["ward"] = wards[t.event_id]
        items.append(
            Item(
                f"tournament-{t.event.pk}",
                "tournament",
                t.event.title,
                t.event.start_date,
                t.event.end_date,
                False,
                f"/tournament/{t.event.slug}",
                True,
                t.event.location,
                extra=extra,
            )
        )
    return items


def _own(player: Player, user: User, extra: dict[str, Any]) -> bool:
    """Whether an item is the user's own; a ward's gets the ward's name."""
    if player.user_id == user.pk:
        return True
    extra["ward"] = player.user.first_name
    return False


def _owned_title(player: Player, user: User, extra: dict[str, Any], thing: str) -> str:
    return f"Your {thing}" if _own(player, user, extra) else f"{extra['ward']}'s {thing}"


def _for_ward(extra: dict[str, Any], title: str) -> str:
    if "ward" not in extra:
        return title
    first = title.split(maxsplit=1)[0]
    lead = first if first.isupper() else first.lower()
    return f"{extra['ward']}'s {lead}{title[len(first) :]}"


def _player_items(
    user: User, players: list[Player], start: datetime.date, end: datetime.date
) -> list[Item]:
    items = []
    dated: list[tuple[str, Any, str, str, str]] = [
        (
            "membership_ends",
            Subscription.objects.current().filter(player__in=players, end_date__range=(start, end)),
            "end_date",
            "membership ends",
            "subscription",
        ),
        (
            "accreditation_expires",
            Accreditation.objects.filter(
                player__in=players, is_valid=True, expiry_date__range=(start, end)
            ),
            "expiry_date",
            "accreditation expires",
            "accreditation",
        ),
        (
            "college_id_expires",
            CollegeId.objects.filter(
                player__in=players, images_removed_at__isnull=True, expiry__range=(start, end)
            ),
            "expiry",
            "college ID expires",
            "college-id",
        ),
    ]
    for kind, rows, attr, thing, route in dated:
        for row in rows.select_related("player__user"):
            extra: dict[str, Any] = {}
            title = _owned_title(row.player, user, extra, thing)
            day = getattr(row, attr)
            items.append(
                Item(
                    f"{kind}-{row.pk}",
                    kind,
                    title,
                    day,
                    day,
                    False,
                    f"/{route}/{row.player_id}",
                    True,
                    extra=extra,
                )
            )
    event_invites = EventRosterInvitation.objects.filter(
        to_player__in=players,
        status=EventRosterInvitation.Status.PENDING,
        expires_on__range=(start, end),
        event__tournament__isnull=False,
    ).exclude(event__tournament__status=Tournament.Status.DRAFT)
    for invite in event_invites.select_related("team", "to_player__user", "event__tournament"):
        extra = {"tournament": _tournament_extra(invite.event.tournament)}
        _own(invite.to_player, user, extra)
        items.append(
            Item(
                f"invite_expires-{invite.pk}",
                "invite_expires",
                _for_ward(extra, f"Invitation to {invite.team.name} expires"),
                invite.expires_on,
                invite.expires_on,
                False,
                f"/tournament/{invite.event.slug}",
                True,
                description=invite.event.title,
                extra=extra,
            )
        )
    series_invites = SeriesRosterInvitation.objects.filter(
        Q(expires_on__range=(start, end)) | Q(rsvp_date__range=(start, end)),
        to_player__in=players,
        status=SeriesRosterInvitation.Status.PENDING,
    )
    for invite in series_invites.select_related("team", "series", "to_player__user"):
        extra = {}
        _own(invite.to_player, user, extra)
        link = f"/series/{invite.series.slug}"
        for kind, title, day in (
            (
                "series_invite_expires",
                f"Invitation to {invite.team.name} expires",
                invite.expires_on,
            ),
            ("series_rsvp", f"RSVP due for {invite.team.name}", invite.rsvp_date),
        ):
            if day is not None and start <= day <= end:
                items.append(
                    Item(
                        f"{kind}-{invite.pk}",
                        kind,
                        _for_ward(extra, title),
                        day,
                        day,
                        False,
                        link,
                        True,
                        description=invite.series.name,
                        extra=dict(extra),
                    )
                )
    return items


def personal_items(user: User, start: datetime.date, end: datetime.date) -> list[Item]:
    players = list(
        Player.objects.filter(Q(user=user) | Q(guardianship__user=user))
        .select_related("user")
        .distinct()
    )
    admin_teams = Team.objects.filter(admins=user).values("pk")
    rostered = Registration.objects.filter(
        player__in=players, event=OuterRef("tournament__event")
    ).filter(Q(team=OuterRef("team_1")) | Q(team=OuterRef("team_2")))
    matches = _matches_in(start, end).filter(
        Exists(rostered) | Q(team_1__in=admin_teams) | Q(team_2__in=admin_teams)
    )
    registrations = list(
        Registration.objects.filter(player__in=players).select_related("player__user")
    )
    own = {(r.event_id, r.team_id) for r in registrations if r.player.user_id == user.pk}
    admin_ids = {t["pk"] for t in admin_teams}
    wards = {
        key: r.player.user.first_name
        for r in registrations
        if (key := (r.event_id, r.team_id)) not in own and r.team_id not in admin_ids
    }
    return [
        *_match_items(
            matches,
            mine=True,
            wards=wards,
            my_teams=({(r.event_id, r.team_id) for r in registrations}, admin_ids),
        ),
        *_managed_items(user, start, end),
        *_team_items(user, registrations, admin_teams, start, end),
        *_player_items(user, players, start, end),
    ]


CARRIED = ("role", "reason", "ward")


def _combine(first: Item, second: Item) -> Item:
    if first.mine and second.mine:
        carried = {k: v for k, v in second.extra.items() if k in CARRIED}
        return replace(first, extra={**first.extra, **carried})
    if first.mine == second.mine:
        return first
    mine, other = (first, second) if first.mine else (second, first)
    carried = {k: v for k, v in mine.extra.items() if k in CARRIED}
    if mine.kind != "tournament" or not carried:
        return mine
    return replace(other, mine=True, extra={**other.extra, **carried})


def _when(item: Item) -> datetime.datetime:
    if isinstance(item.start, datetime.datetime):
        return item.start
    return datetime.datetime.combine(item.start, datetime.time.min, datetime.UTC)


def merge(*lists: list[Item]) -> list[Item]:
    """One item per uid, in time order: a personal item wins over a public one."""
    seen: dict[str, Item] = {}
    for item in (i for items in lists for i in items):
        seen[item.uid] = _combine(seen[item.uid], item) if item.uid in seen else item
    return sorted(seen.values(), key=lambda i: (_when(i), i.uid))


def tournament_items(slug: str) -> list[Item] | None:
    """A published tournament's own dates and every scheduled match, or None."""
    tournaments = _published().filter(event__slug=slug)
    if not tournaments:
        return None
    matches = Match.objects.filter(tournament__in=tournaments)
    return merge(
        _public_tournament_items(tournaments, datetime.date.min, datetime.date.max),
        _match_items(matches, mine=False),
    )
