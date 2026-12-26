"""Who on each team has done everything needed to play at an event.

Built for the whole event at once, in the same number of queries however
many teams there are. The team pages, the directors' page and the reminders
all read it, so they never disagree.
"""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

from server.accreditation.models import Accreditation
from server.core.models import CollegeId, Player, Team
from server.registration.models import RosterEntry
from server.season.models import Season
from server.series.models import SeriesRegistration, is_playing_role
from server.subscription import eligibility
from server.subscription.models import Scope, Subscription
from server.tournament.models import Event, Registration, Tournament

LABELS = {
    "membership": "Membership",
    "waiver": "Waiver",
    "coc": "Code of conduct",
    "accreditation": "Accreditation",
    "college_id": "College ID",
}
ACTIONS = {
    "membership": ("Get membership", "subscription"),
    "waiver": ("Sign waiver", "waiver"),
    "coc": ("Agree to code of conduct", "code-of-conduct"),
    "accreditation": ("Add accreditation", "accreditation"),
    "college_id": ("Add college ID", "college-id"),
}


@dataclass(frozen=True)
class Item:
    key: str
    label: str
    state: str  # "missing" or "needs_membership"
    action: dict[str, str] | None


@dataclass
class PlayerCheck:
    player_id: int
    slug: str | None
    name: str
    role: str
    playing: bool
    paid: bool
    missing: list[Item]

    @property
    def ready(self) -> bool:
        return not self.missing


@dataclass
class TeamCheck:
    id: int
    slug: str
    name: str
    players: list[PlayerCheck] = field(default_factory=list)

    @property
    def ready(self) -> int:
        return sum(p.paid and p.ready for p in self.players)

    @property
    def total(self) -> int:
        return sum(p.paid for p in self.players)

    @property
    def unpaid(self) -> int:
        return sum(not p.paid for p in self.players)

    @property
    def missing_counts(self) -> dict[str, int]:
        return dict(
            Counter(
                i.key for p in self.players if p.paid for i in p.missing if i.state == "missing"
            )
        )


@dataclass
class EventCheck:
    event: Event
    requirements: list[str]
    teams: list[TeamCheck]


def _missing(key: str, player_id: int, label: str | None = None, action: str | None = None) -> Item:
    name, page = ACTIONS[key]
    return Item(
        key,
        label or LABELS[key],
        "missing",
        {"label": action or name, "href": f"/{page}/{player_id}"},
    )


def _membership(
    player_id: int, playing: bool, subscription: Subscription | None, has_season: bool
) -> list[Item]:
    if not has_season:
        return [Item("membership", "No season for this event", "missing", None)]
    if subscription is None or not subscription.is_active:
        return [
            _missing("membership", player_id),
            Item("waiver", LABELS["waiver"], "needs_membership", None),
            Item("coc", LABELS["coc"], "needs_membership", None),
        ]
    items = []
    scope = Scope.PLAY_CHAMPIONSHIPS if playing else Scope.STAFF_CHAMPIONSHIPS
    if not subscription.allows(scope):
        doing = "playing" if playing else "coaching or managing"
        items.append(
            _missing(
                "membership",
                player_id,
                f"Membership doesn't cover {doing}",
                "Upgrade membership",
            )
        )
    if not subscription.waiver_valid:
        items.append(_missing("waiver", player_id))
    if not subscription.coc_agreed:
        items.append(_missing("coc", player_id))
    return items


def _player_missing(
    event: Event,
    player_id: int,
    playing: bool,
    subscription: Subscription | None,
    season: Season | None,
    accredited: bool,
    carded: bool,
) -> list[Item]:
    """What one person lacks for the event: the rule check_event applies to every row."""
    missing = (
        _membership(player_id, playing, subscription, season is not None)
        if eligibility._needs_subscription(event)
        else []
    )
    if playing and not accredited:
        missing.append(_missing("accreditation", player_id))
    if playing and event.level == Event.Level.COLLEGE and not carded:
        missing.append(_missing("college_id", player_id))
    return missing


def missing_for(event: Event, player_id: int, playing: bool = True) -> list[Item]:
    """_player_missing for one person, whether or not they are on a team yet."""
    season = eligibility._season_of(event) if eligibility._needs_subscription(event) else None
    subscription = (
        Subscription.objects.filter(player_id=player_id).for_season(season).first()
        if season is not None
        else None
    )
    return _player_missing(
        event,
        player_id,
        playing,
        subscription,
        season,
        Accreditation.objects.filter(player_id=player_id, expiry_date__gte=event.end_date).exists(),
        CollegeId.objects.filter(
            player_id=player_id, expiry__gte=event.end_date, images_removed_at__isnull=True
        ).exists(),
    )


def check_event(event: Event, team_ids: Iterable[int] | None = None) -> EventCheck:
    wanted = None if team_ids is None else list(team_ids)
    paid = Registration.objects.filter(event=event).select_related("player__user")
    listed = RosterEntry.objects.filter(event=event).select_related("player__user")
    if wanted is not None:
        paid, listed = paid.filter(team_id__in=wanted), listed.filter(team_id__in=wanted)

    # (team_id, player_id) -> (player, role, playing or None, paid)
    rows: dict[tuple[int, int], tuple[Player, str, bool | None, bool]] = {}
    for r in paid:
        rows[(r.team_id, r.player_id)] = (r.player, r.role, r.is_playing, True)
    for e in listed:
        rows.setdefault((e.team_id, e.player_id), (e.player, e.role, None, False))
    ids = {pid for _, pid in rows}

    team_ids_all = {tid for tid, _ in rows}
    tournament = Tournament.objects.filter(event=event).first()
    if tournament is not None:
        teams_paid = tournament.teams.all()
        if wanted is not None:
            teams_paid = teams_paid.filter(id__in=wanted)
        team_ids_all |= set(teams_paid.values_list("id", flat=True))
    teams = {
        t.id: TeamCheck(t.id, t.slug or "", t.name)
        for t in Team.objects.filter(id__in=team_ids_all)
    }

    series_roles: dict[tuple[int, int], str] = {}
    if event.series_id is not None:
        series_roles = {
            (tid, pid): role
            for pid, tid, role in SeriesRegistration.objects.filter(
                series_id=event.series_id, player_id__in=ids
            ).values_list("player_id", "team_id", "role")
        }

    needs_subscription = eligibility._needs_subscription(event)
    college = event.level == Event.Level.COLLEGE
    requirements = (["membership", "waiver", "coc"] if needs_subscription else []) + (
        ["accreditation"] + (["college_id"] if college else [])
    )

    season = eligibility._season_of(event) if needs_subscription else None
    subscriptions: dict[int, Subscription] = {}
    if season is not None:
        subscriptions = {
            s.player_id: s
            for s in Subscription.objects.filter(player_id__in=ids)
            .for_season(season)
            .select_related("plan__type")
            .prefetch_related("plan__type__scopes")
        }
    accredited = set(
        Accreditation.objects.filter(
            player_id__in=ids, expiry_date__gte=event.end_date
        ).values_list("player_id", flat=True)
    )
    carded = (
        set(
            CollegeId.objects.filter(
                player_id__in=ids, expiry__gte=event.end_date, images_removed_at__isnull=True
            ).values_list("player_id", flat=True)
        )
        if college
        else set()
    )

    for (tid, pid), (player, role, paid_playing, is_paid) in rows.items():
        is_playing = (
            paid_playing
            if paid_playing is not None
            else is_playing_role(series_roles.get((tid, pid), role))
        )
        missing = _player_missing(
            event, pid, is_playing, subscriptions.get(pid), season, pid in accredited, pid in carded
        )
        teams[tid].players.append(
            PlayerCheck(
                pid, player.slug, player.user.get_full_name(), role, is_playing, is_paid, missing
            )
        )

    for team in teams.values():
        team.players.sort(key=lambda p: (not p.paid, p.name.lower()))
    return EventCheck(event, requirements, sorted(teams.values(), key=lambda t: t.name.lower()))
