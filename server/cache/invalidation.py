"""Refresh the cached pages a changed row shows on.

A hook finds the tournament and player scopes a write reaches and bumps them
after commit; where none can be named, it bumps the global epoch. Slug
lookups that name a row that changed or went are dropped as well.
"""

import logging
from collections.abc import Callable, Iterable
from itertools import chain
from typing import Any

from django.db.models import Model, Q
from django.db.models.signals import (
    m2m_changed,
    post_delete,
    post_init,
    post_save,
    pre_delete,
    pre_save,
)

from server.cache import net, store

log = logging.getLogger("server.cache")

# Each hooked model: how to find the tournaments a row of it shows on.
_FINDERS: dict[type[Model], Callable[[Any], Any]] = {}
# Shown on the tournament lists too.
_LISTED: set[type[Model]] = set()
# A finder returns this when a row can show on any page: no tournament to name.
EVERYTHING = object()
# Models whose saves bump only when a displayed field changed: a login writes
# last_login to a row that shows on dozens of pages.
_FILTERED: set[type[Model]] = set()
# Fields a save can change without any page showing it.
_IGNORED: dict[type[Model], set[str]] = {}
_SPIRIT_SLOTS = (
    "spirit_score_team_1",
    "spirit_score_team_2",
    "self_spirit_score_team_1",
    "self_spirit_score_team_2",
)
_OLD = "_cache_old_row"
_OLD_EVENT = "_cache_old_event"
_OLD_TOURNAMENT = "_cache_old_tournament"
# Models whose full save never reads the old row: only a partial one compares.
_PARTIAL_ONLY: set[type[Model]] = set()


def watched_models() -> frozenset[type[Model]]:
    return frozenset(_FINDERS)


def _shown(model: type[Model]) -> list[Any]:
    ignored = _IGNORED.get(model, set())
    return [f for f in model._meta.concrete_fields if f.name not in ignored]


def _remember_old_row(sender: type[Model], instance: Any, raw: bool = False, **kwargs: Any) -> None:
    """Read what the row held before this save, for `_unchanged`."""
    instance.__dict__.pop(_OLD, None)
    if raw or instance.pk is None or instance._state.adding or not store.configured():
        return
    if sender in _PARTIAL_ONLY and kwargs.get("update_fields") is None:
        return
    try:
        fields = _saved(sender, kwargs.get("update_fields"))
        if kwargs.get("update_fields") and not fields:
            return  # Nothing shown is written, so there is nothing to compare.
        old = sender._base_manager.filter(pk=instance.pk).values(*[f.attname for f in fields])
        setattr(instance, _OLD, old.first())
    except Exception:  # No old row means the save counts as a change.
        log.warning("Couldn't read %r before its save", instance, exc_info=True)


def _saved(model: type[Model], update_fields: Iterable[str] | None) -> list[Any]:
    shown = _shown(model)
    if update_fields is None:
        return shown
    return [f for f in shown if f.name in update_fields or f.attname in update_fields]


def _unchanged(sender: type[Model], instance: Any, created: bool, update_fields: Any) -> bool:
    """A save that wrote nothing any page shows."""
    if created:
        return False
    old = instance.__dict__.get(_OLD)
    fields = _saved(sender, update_fields)
    if update_fields is not None and not fields:
        return True  # Nothing shown is written.
    if old is None:
        return False
    return all(getattr(instance, f.attname) == old[f.attname] for f in fields)


def _on_write(sender: type[Model], instance: Any, raw: bool = False, **kwargs: Any) -> None:
    if raw or not store.configured():
        return
    try:
        if (
            sender in _FILTERED
            and "created" in kwargs
            and kwargs.get("update_fields") is not None  # A full save may overwrite a racer.
            and _unchanged(sender, instance, kwargs["created"], kwargs.get("update_fields"))
        ):
            return
        found = _FINDERS[sender](instance)
        if found is EVERYTHING:
            store.bump_epoch(sender._meta.db_table)
            return
        for tid in set(found):
            store.bump(str(tid))
        if sender in _LISTED:
            store.bump(store.ALL)
    except Exception:  # A save must never fail for the cache.
        log.warning("Couldn't refresh the public pages for %r", instance, exc_info=True)
        _stale(sender)


def _stale(model: type[Model]) -> None:
    """Without a precise answer, every cached page is stale."""
    try:
        store.bump_epoch(model._meta.db_table)
    except Exception:
        log.warning("Couldn't make the public pages stale", exc_info=True)


def _forget_slug(key_of: Callable[[str], str], *slugs: object) -> None:
    for slug in slugs:
        if slug:
            store.forget_lookup(key_of(str(slug)))


def _forget_player_slug(sender: Any, instance: Any, **kwargs: Any) -> None:
    """Before a Player's save: its old slug no longer names it.

    Runs after `_remember_old_row`, whose read already holds the old slug.
    """
    if not kwargs.get("raw"):
        _forget_slug(store.player_slug_key, (instance.__dict__.get(_OLD) or {}).get("slug"))


def _remember_old_tournament(sender: Any, instance: Any, raw: bool = False, **kwargs: Any) -> None:
    """Before a save of a row of a tournament: a move to another tournament changes two."""
    instance.__dict__.pop(_OLD_TOURNAMENT, None)
    fields = kwargs.get("update_fields")
    if (
        raw
        or instance.pk is None
        or instance._state.adding
        or not store.configured()
        or (fields is not None and not {"tournament", "tournament_id"} & set(fields))
    ):
        return
    try:
        old = sender._base_manager.filter(pk=instance.pk).values_list("tournament_id", flat=True)
        instance.__dict__[_OLD_TOURNAMENT] = old.first()
    except Exception:  # Without the old tournament, nothing is left but to refresh everything.
        log.warning("Couldn't read %r before its save", instance, exc_info=True)
        _stale(sender)


def _forget_match_lookup(sender: Any, instance: Any, **kwargs: Any) -> None:
    """After `_remember_old_tournament`: a moved match no longer belongs to its old tournament."""
    old = instance.__dict__.get(_OLD_TOURNAMENT)
    if old is not None and old != instance.tournament_id:
        store.forget_lookup(store.match_key(str(instance.pk)))


def _stale_for_team_slug(sender: Any, instance: Any, **kwargs: Any) -> None:
    """Before a Team's save: a team page for a tournament it has no link to is found by slug alone."""
    fields = kwargs.get("update_fields")
    if kwargs.get("raw") or not store.configured() or (fields is not None and "slug" not in fields):
        return
    try:
        if instance.pk is None or instance._state.adding:
            # A new team taking a merged team's slug: its pages showed the kept team.
            stale = bool(instance.slug) and (
                sender._base_manager.filter(slug_redirects__slug=instance.slug).exists()
            )
        else:
            old = sender._base_manager.filter(pk=instance.pk).values_list("slug", flat=True)
            stale = old.first() != instance.slug
        if stale:
            store.bump_epoch(sender._meta.db_table)
    except Exception:
        log.warning("Couldn't read %r before its save", instance, exc_info=True)
        _stale(sender)


def _forget_deleted_player_slug(sender: Any, instance: Any, **kwargs: Any) -> None:
    _forget_slug(store.player_slug_key, instance.slug)


def _forget_old_event_slug(sender: Any, instance: Any, **kwargs: Any) -> None:
    """Before an Event's save: its old slug no longer names its tournament.

    Runs after `_remember_old_row`, whose read already holds the old slug.
    """
    if not kwargs.get("raw"):
        _forget_slug(store.tournament_slug_key, (instance.__dict__.get(_OLD) or {}).get("slug"))


def _forget_deleted_event_slug(sender: Any, instance: Any, **kwargs: Any) -> None:
    """Before an Event's delete: its slug no longer names a tournament."""
    if not store.configured():
        return
    try:
        old = sender._base_manager.filter(pk=instance.pk).values_list("slug", flat=True).first()
        _forget_slug(store.tournament_slug_key, old)
    except Exception:  # Without the old slug, only the lookup's hour is left.
        log.warning("Couldn't read %r before its delete", instance, exc_info=True)


def _forget_tournament_slug(sender: Any, instance: Any, **kwargs: Any) -> None:
    """Before a Tournament's delete: its event's slug lookup names a dead id."""
    from server.tournament.models import Event

    if not store.configured():
        return
    try:
        slug = Event._base_manager.filter(pk=instance.event_id).values_list("slug", flat=True)
        _forget_slug(store.tournament_slug_key, slug.first())
    except Exception:
        log.warning("Couldn't read the event of %r before its delete", instance, exc_info=True)


def _on_teams_changed(
    sender: Any, instance: Any, action: str, pk_set: set[int] | None, **kwargs: Any
) -> None:
    """Tournament.teams or partial_teams, changed from either side."""
    if (
        action not in ("post_add", "post_remove", "pre_clear", "post_clear")
        or not store.configured()
    ):
        return
    from server.tournament.models import Tournament

    try:
        tids: Iterable[object]
        if isinstance(instance, Tournament):
            tids = [] if action == "pre_clear" else [instance.pk]
        elif action == "pre_clear":  # A team's own list: by post_clear it's gone.
            tids = sender.objects.filter(team_id=instance.pk).values_list(
                "tournament_id", flat=True
            )
        else:
            tids = pk_set or ()
        for tid in tids:
            store.bump(str(tid))
        store.bump(store.ALL)  # The lists carry each tournament's team ids.
    except Exception:
        log.warning("Couldn't refresh the public pages for %r", instance, exc_info=True)
        _stale(sender)


def scopes(rows: Any, field: str = "id") -> Any:
    """One leg of a finder: each value of the field once, in a query of its own."""
    return rows.order_by().values_list(field, flat=True).distinct()


def _covering(hook: Callable[..., None], model: type[Model]) -> Callable[..., None]:
    def receiver(sender: type[Model], **kwargs: Any) -> None:
        hook(model)

    return receiver


def _on_players_changed(
    sender: Any, instance: Any, action: str, pk_set: set[int] | None, **kwargs: Any
) -> None:
    """MatchEvent.players, changed from either side."""
    if (
        action not in ("post_add", "post_remove", "pre_clear", "post_clear")
        or not store.configured()
    ):
        return
    from server.tournament.models import MatchEvent

    try:
        events = MatchEvent.objects.none()
        if isinstance(instance, MatchEvent):
            if action != "pre_clear":
                events = MatchEvent.objects.filter(pk=instance.pk)
        elif action == "pre_clear":  # A player's own list: by post_clear it's gone.
            events = MatchEvent.objects.filter(players=instance.pk)
        elif action != "post_clear":
            events = MatchEvent.objects.filter(pk__in=pk_set or ())
        for tid in events.values_list("stats__tournament_id", flat=True).distinct():
            store.bump(str(tid))
    except Exception:
        log.warning("Couldn't refresh the public pages for %r", instance, exc_info=True)
        _stale(sender)


def _remember_event(sender: Any, instance: Any, **kwargs: Any) -> None:
    """Note a tournament's event as loaded, to see a later change without a query."""
    instance.__dict__[_OLD_EVENT] = instance.__dict__.get("event_id")


def _on_event_link(sender: Any, instance: Any, **kwargs: Any) -> None:
    """A tournament that appears, goes or moves changes its event's players' profiles.

    A profile lists only events that have a tournament, and it's cached under
    the tournaments it saw, so one that wasn't there can't have a version to catch.
    """
    from server.tournament.models import Event, Registration

    if kwargs.get("raw") or not store.configured():
        return
    deleted = "created" not in kwargs
    old = instance.__dict__.get(_OLD_EVENT)
    if not (deleted or kwargs["created"] or old != instance.event_id):
        return
    instance.__dict__[_OLD_EVENT] = instance.event_id
    try:
        events = {instance.event_id, old} - {None}
        if not (deleted or kwargs["created"]):
            # A delete's own hook drops its event's lookup; a move changes two.
            slugs = Event._base_manager.filter(pk__in=events).values_list("slug", flat=True)
            _forget_slug(store.tournament_slug_key, *slugs)
        for pid in set(
            Registration.objects.filter(event_id__in=events).values_list("player_id", flat=True)
        ):
            store.bump(f"p{pid}")
    except Exception:
        log.warning("Couldn't refresh the profiles of %r", instance, exc_info=True)
        _stale(sender)


def connect() -> None:
    """Hook every write that changes a public tournament page."""
    from server.core.models import CommentaryInfo, Player, Team, UCPerson, User
    from server.duplicates.teams.models import TeamSlugRedirect
    from server.national_teams.models import InternationalEvent, Squad, SquadMember
    from server.partners.models import Partner, TournamentPartner
    from server.payment_account.models import PaymentAccount
    from server.season.models import Season
    from server.series.models import Series
    from server.tournament.models import (
        Bracket,
        CrossPool,
        Event,
        Match,
        MatchEvent,
        MatchScore,
        MatchStats,
        Pool,
        PositionPool,
        Registration,
        SpiritScore,
        SwissRound,
        Tournament,
        TournamentField,
        UCRegistration,
    )
    from server.videos.models import Video, VideoLink

    def person_scopes(player: Player) -> Iterable[object]:
        """Every page a player shows on: their own, their rosters, their matches."""
        yield f"p{player.pk}"
        # The v1 roster shows a player's gender, found through their Ultimate Central id.
        old = player.__dict__.get(_OLD) or {}
        for central_id in {player.ultimate_central_id, old.get("ultimate_central_id")} - {None}:
            yield from scopes(
                Tournament.objects.filter(event__ucregistration__person_id=central_id)
            )
        yield from of_named(
            ids(SpiritScore.objects.filter(Q(mvp_v2=player) | Q(msp_v2=player))),
            ids(MatchScore.objects.filter(entered_by=player)),
        )
        yield from scopes(Tournament.objects.filter(event__registration__player=player))
        through = MatchEvent.players.through
        yield from scopes(through.objects.filter(player=player), "matchevent__stats__tournament_id")
        for field in ("scored_by", "assisted_by", "block_by", "drop_by", "throwaway_by"):
            yield from scopes(MatchEvent.objects.filter(**{field: player}), "stats__tournament_id")

    def ids(rows: Any) -> list[object]:
        return list(scopes(rows))

    def of_named(spirit_ids: list[object], score_ids: Iterable[object] = ()) -> Iterable[object]:
        """Matches that show a spirit or suggested score someone else's change reaches.

        The ids come first so each match column is tested alone, by its index.
        """
        named = Q()
        for slot in _SPIRIT_SLOTS:
            named |= Q(**{f"{slot}__in": spirit_ids})
        for slot in ("suggested_score_team_1", "suggested_score_team_2"):
            named |= Q(**{f"{slot}__in": score_ids})
        return scopes(Match.objects.filter(named), "tournament_id")

    def of_user(user: User) -> Iterable[object]:
        return chain.from_iterable(person_scopes(p) for p in Player.objects.filter(user_id=user.pk))

    def of_commentary(info: CommentaryInfo) -> Iterable[object]:
        return chain.from_iterable(
            person_scopes(p) for p in Player.objects.filter(pk=info.player_id)
        )

    def of_uc_person(person: UCPerson) -> Iterable[object]:
        yield from of_named(ids(SpiritScore.objects.filter(Q(mvp=person) | Q(msp=person))))
        yield from scopes(Tournament.objects.filter(event__ucregistration__person=person))

    def of_event(event: Event) -> Iterable[object]:
        yield from scopes(Tournament.objects.filter(event_id=event.pk))
        old = event.__dict__.get(_OLD)
        # A save of some fields reads only those from before it.
        dates = ("start_date", "end_date")
        if old is None or any(getattr(event, k) != old[k] for k in dates if k in old):
            # Roster points average the players' earlier events, which the dates pick.
            yield from scopes(
                Tournament.objects.filter(
                    event__registration__player__registration__event_id=event.pk
                )
            )

    def by_registration(row: Any) -> Iterable[object]:
        old = row.__dict__.get(_OLD) or {}
        events = {row.event_id, old.get("event_id")} - {None}
        yield from scopes(Tournament.objects.filter(event_id__in=events))
        for pid in {row.player_id, old.get("player_id")} - {None}:
            yield f"p{pid}"
        if row.points is not None or old.get("points") is not None:
            # Roster points average a player's points from earlier events.
            ends = Event._base_manager.filter(pk__in=events).values_list("end_date", flat=True)
            first = min(ends, default=None)
            if first is not None:
                yield from scopes(
                    Tournament.objects.filter(
                        event__registration__player_id=row.player_id,
                        event__start_date__gt=first,
                    )
                )

    def of_team(team: Team) -> Iterable[object]:
        """One small query per way a team shows, so no join multiplies another's rows."""
        possessing = Q(initial_possession=team) | Q(current_possession=team)
        return {
            *scopes(Tournament.objects.filter(teams=team)),
            *scopes(Tournament.objects.filter(partial_teams=team)),
            *scopes(Tournament.objects.filter(event__registration__team=team)),
            *scopes(Tournament.objects.filter(event__ucregistration__team=team)),
            *scopes(Match.objects.filter(Q(team_1=team) | Q(team_2=team)), "tournament_id"),
            *scopes(MatchStats.objects.filter(possessing), "tournament_id"),
            *scopes(MatchEvent.objects.filter(team=team), "stats__tournament_id"),
        }

    def of_squad_members(members: Any) -> Iterable[object]:
        for pid in members.exclude(player=None).values_list("player_id", flat=True).distinct():
            yield f"p{pid}"

    def of_member(member: SquadMember) -> Iterable[object]:
        old = member.__dict__.get(_OLD) or {}
        for pid in {member.player_id, old.get("player_id")} - {None}:
            yield f"p{pid}"

    def own(row: Any) -> list[object]:
        return [row.tournament_id, *({row.__dict__.get(_OLD_TOURNAMENT)} - {None})]

    def by_event(row: Any) -> Iterable[object]:
        old = row.__dict__.get(_OLD) or {}
        events = {row.event_id, old.get("event_id")} - {None}
        return scopes(Tournament.objects.filter(event_id__in=events))

    def of_match_event(event: MatchEvent) -> Iterable[object]:
        """A cascade removes many events of one stats row, which it asks about once."""
        stats = store.transaction_memo().setdefault("stats", {})
        if event.stats_id not in stats:
            stats[event.stats_id] = list(
                scopes(MatchStats.objects.filter(id=event.stats_id), "tournament_id")
            )
        return stats[event.stats_id]

    def matches(*fields: str) -> Callable[[Any], Iterable[object]]:
        def find(row: Any) -> Iterable[object]:
            q = Q()
            for field in fields:
                q |= Q(**{field: row})
            return scopes(Match.objects.filter(q), "tournament_id")

        return find

    def of_video(video: Video) -> Iterable[object]:
        yield from own(video)
        yield from scopes(VideoLink.objects.filter(video_id=video.pk), "match__tournament_id")

    own_models = (Pool, CrossPool, Bracket, PositionPool, SwissRound, TournamentField, MatchStats)
    _FINDERS.update(
        {
            Tournament: lambda t: [t.pk],
            Event: of_event,
            Series: lambda s: scopes(Tournament.objects.filter(event__series_id=s.pk)),
            **dict.fromkeys((Match, *own_models), own),
            MatchEvent: of_match_event,
            MatchScore: matches("suggested_score_team_1", "suggested_score_team_2"),
            SpiritScore: matches(
                "spirit_score_team_1",
                "spirit_score_team_2",
                "self_spirit_score_team_1",
                "self_spirit_score_team_2",
            ),
            Registration: by_registration,
            UCRegistration: by_event,
            Team: of_team,
            PaymentAccount: lambda a: scopes(
                Tournament.objects.filter(event__payment_account_id=a.pk)
            ),
            TournamentPartner: lambda p: [p.tournament_id],
            Partner: lambda p: scopes(
                TournamentPartner.objects.filter(partner_id=p.pk), "tournament_id"
            ),
            Player: person_scopes,
            User: of_user,
            CommentaryInfo: of_commentary,
            UCPerson: of_uc_person,
            SquadMember: of_member,
            Squad: lambda s: of_squad_members(SquadMember.objects.filter(squad=s)),
            InternationalEvent: lambda e: of_squad_members(
                SquadMember.objects.filter(squad__event=e)
            ),
            Video: of_video,
            VideoLink: lambda link: scopes(Match.objects.filter(pk=link.match_id), "tournament_id"),
            # Which season is current picks each profile's season team.
            Season: lambda _: EVERYTHING,
            # A merged team's old slug: its pages, of any tournament, are found by it alone.
            TeamSlugRedirect: lambda _: EVERYTHING,
        }
    )
    people = (Player, User, CommentaryInfo, UCPerson)
    squads = (InternationalEvent, Squad, SquadMember)
    _FILTERED.update(people)
    _PARTIAL_ONLY.update((User, CommentaryInfo, UCPerson))
    _IGNORED[User] = {"last_login"}
    _FILTERED.add(Partner)
    _IGNORED[Partner] = {"share_token"}
    _LISTED.update((Tournament, Event, Series, PaymentAccount))
    # The net's post receivers are connected ahead of the hooks', so a hook that
    # raises usually leaves no cover open; the request or task boundary clears any
    # that a receiver connected earlier leaves.
    # A delete's own hook bumps every page the cascade's writes could change, so
    # the rows the collector rewrites or removes without a signal are covered too.
    cascades: dict[type[Model], list[type[Model]]] = {
        TournamentField: [Match],  # Matches on the field lose it.
        MatchEvent: [MatchEvent.players.through],  # Matches and tournaments cascade through it.
        # Videos of the tournament lose it.
        Tournament: [Tournament.teams.through, Tournament.partial_teams.through, Video],
        # Videos tagged with them lose the tag, which no cached page shows.
        Event: [Video],
        Squad: [Video],
    }
    for model in _FINDERS:
        uid = f"cache_net:{model._meta.label}"
        post_save.connect(net.on_post, sender=model, dispatch_uid=uid)
        post_delete.connect(net.on_post, sender=model, dispatch_uid=uid)
    for model, also in cascades.items():
        for other in also:
            post_delete.connect(
                _covering(net.on_post, other),
                sender=model,
                weak=False,
                dispatch_uid=f"cache_net:{model._meta.label}:{other._meta.label}:on_post",
            )
    for model in _FINDERS:
        # The uids keep the old module's name, so they stay what they were.
        uid = f"public_cache:{model._meta.label}"
        post_save.connect(_on_write, sender=model, dispatch_uid=uid)
        if model in (*people, SquadMember, Registration, UCRegistration, Event):
            pre_save.connect(_remember_old_row, sender=model, dispatch_uid=uid)
        if model in people or model in squads:
            # By post_delete the cascade has taken the registrations, match events
            # and squad members that name the person, so the pages they show on
            # can no longer be found.
            pre_delete.connect(_on_write, sender=model, dispatch_uid=uid)
        # A deleted team leaves no join rows to find; its matches' deletes bump.
        elif model is not Team:
            post_delete.connect(_on_write, sender=model, dispatch_uid=uid)
    pre_save.connect(_forget_player_slug, sender=Player, dispatch_uid="cache_slug:player_save")
    pre_delete.connect(
        _forget_deleted_player_slug, sender=Player, dispatch_uid="cache_slug:player_delete"
    )
    for model in (Match, Video, *own_models):
        pre_save.connect(
            _remember_old_tournament,
            sender=model,
            dispatch_uid=f"cache_old_tournament:{model._meta.label}",
        )
    pre_save.connect(_forget_match_lookup, sender=Match, dispatch_uid="cache_match_lookup:save")
    pre_save.connect(_stale_for_team_slug, sender=Team, dispatch_uid="cache_slug:team_save")
    # A deleted team's pages by slug were found through no link, so none can be named.
    post_delete.connect(
        _covering(_stale, Team),
        sender=Team,
        weak=False,
        dispatch_uid="cache_slug:team_delete",
    )
    pre_save.connect(_forget_old_event_slug, sender=Event, dispatch_uid="cache_slug:event_save")
    pre_delete.connect(
        _forget_deleted_event_slug, sender=Event, dispatch_uid="cache_slug:event_delete"
    )
    pre_delete.connect(
        _forget_tournament_slug, sender=Tournament, dispatch_uid="cache_slug:tournament_delete"
    )
    post_init.connect(_remember_event, sender=Tournament, dispatch_uid="cache_event:init")
    post_save.connect(_on_event_link, sender=Tournament, dispatch_uid="cache_event:save")
    post_delete.connect(_on_event_link, sender=Tournament, dispatch_uid="cache_event:delete")
    for through in (Tournament.teams.through, Tournament.partial_teams.through):
        m2m_changed.connect(
            _on_teams_changed, sender=through, dispatch_uid=f"public_cache:{through._meta.label}"
        )
    m2m_changed.connect(
        _on_players_changed,
        sender=MatchEvent.players.through,
        dispatch_uid=f"public_cache:{MatchEvent.players.through._meta.label}",
    )
    # Only models with a precise hook are covered, so a write through any other
    # m2m table still reaches the net. The test_cache_reads guard fails if a
    # cached page ever reads one of the unread tables.
    net.watch(
        _FINDERS,
        unread=[
            Player.teams.through,
            Tournament.directors.through,
            Tournament.volunteers.through,
            Team.admins.through,
            PaymentAccount.viewers.through,
            Series.teams.through,
            SquadMember.candidates.through,
            Video.teams.through,
            User.groups.through,
            User.user_permissions.through,
        ],
    )
    for model in _FINDERS:
        uid = f"cache_net:{model._meta.label}"
        pre_save.connect(net.on_pre, sender=model, dispatch_uid=uid)
        pre_delete.connect(net.on_pre, sender=model, dispatch_uid=uid)
    for model, also in cascades.items():
        for other in also:
            pre_delete.connect(
                _covering(net.on_pre, other),
                sender=model,
                weak=False,
                dispatch_uid=f"cache_net:{model._meta.label}:{other._meta.label}:on_pre",
            )
    for through_model in (
        Tournament.teams.through,
        Tournament.partial_teams.through,
        MatchEvent.players.through,
    ):
        m2m_changed.connect(
            net.on_m2m,
            sender=through_model,
            dispatch_uid=f"cache_net:{through_model._meta.label}",
        )
    net.install()
