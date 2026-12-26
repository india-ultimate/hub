"""The pickers on the staff form: rows found by name, labelled without any
email address or phone number."""

from typing import Any

from django.db.models import Q, QuerySet

from server.core.models import Player, Team
from server.receipts.money import rupees
from server.series.models import Series
from server.servicerequests.models import ServiceRequest
from server.ticket.actions.base import FieldKind
from server.tournament.models import Event, Registration
from server.transaction.models import RazorpayTransaction

LIMIT = 20


def _day(value: Any) -> str:
    return f"{value:%-d %b %Y}"


def _names(prefix: str, q: str) -> Q:
    """Every word of `q` in the first or last name of the user at `prefix`; no
    words match everyone."""
    match = Q(pk__isnull=False)
    for word in q.split():
        match &= Q(**{f"{prefix}first_name__icontains": word}) | Q(
            **{f"{prefix}last_name__icontains": word}
        )
    return match


def _by_id(q: str) -> Q:
    # Staff often paste an id; nothing has id 0, so a non-number matches nothing
    return Q(pk=int(q)) if q.isdigit() else Q(pk=0)


def _player_label(player: Player) -> str:
    name = player.user.get_full_name()
    return f"{name} ({player.iu_id})" if player.iu_id else name


def _event_label(e: Event) -> str:
    return f"{e.title} ({_day(e.start_date)} to {_day(e.end_date)})"


def _registration_label(r: Registration) -> str:
    return f"{r.player.user.get_full_name()} on {r.team.name}, {r.event.title}"


def _order_label(o: RazorpayTransaction) -> str:
    return f"{o.order_id}, {rupees(o.amount)}, {_day(o.payment_date)}, {o.get_type_display()}"


def _request_label(s: ServiceRequest) -> str:
    return f"{s.get_type_display()}, {_day(s.created_at)}"


def label(kind: str, value: Any) -> str | None:
    """A picked row's label, as its picker shows it; None when the row is gone."""
    rows: dict[str, tuple[QuerySet[Any], Any]] = {
        FieldKind.EVENT: (Event.objects.all(), _event_label),
        FieldKind.TEAM: (Team.objects.all(), lambda t: t.name),
        FieldKind.PLAYER: (Player.objects.select_related("user"), _player_label),
        FieldKind.REGISTRATION: (
            Registration.objects.select_related("player__user", "team", "event"),
            _registration_label,
        ),
        FieldKind.ORDER: (RazorpayTransaction.objects.all(), _order_label),
        FieldKind.SERVICE_REQUEST: (ServiceRequest.objects.all(), _request_label),
        FieldKind.SERIES: (Series.objects.all(), lambda s: s.name),
    }
    if kind not in rows:
        return None
    found, name = rows[kind]
    row = found.filter(pk=value).first()
    return None if row is None else str(name(row))


def lookup(kind: str, q: str, event: int | None, team: int | None) -> list[dict[str, Any]]:
    """At most LIMIT rows of `kind` matching `q`, narrowed to `event` and `team`."""
    q = q.strip()
    rows: QuerySet[Any]
    if kind == FieldKind.EVENT:
        rows = Event.objects.filter(Q(title__icontains=q) | _by_id(q)).order_by("-start_date")
        return [{"id": e.id, "label": _event_label(e)} for e in rows[:LIMIT]]
    if kind == FieldKind.TEAM:
        rows = Team.objects.filter(Q(name__icontains=q) | _by_id(q))
        if event:
            rows = rows.filter(
                Q(tournaments__event_id=event) | Q(partial_reg_tournaments__event_id=event)
            )
        return [{"id": t.id, "label": t.name} for t in rows.distinct().order_by("name")[:LIMIT]]
    if kind == FieldKind.PLAYER:
        # An exact email finds its account, as Hub's player search does; it is never shown
        rows = Player.objects.filter(
            _names("user__", q) | Q(iu_id__iexact=q) | Q(user__email__iexact=q) | _by_id(q)
        ).select_related("user")
        if team:
            rows = rows.filter(teams=team)
        if event:
            rows = rows.filter(registration__event_id=event)
        rows = rows.distinct().order_by("user__first_name", "user__last_name")
        return [{"id": p.id, "label": _player_label(p)} for p in rows[:LIMIT]]
    if kind == FieldKind.REGISTRATION:
        rows = Registration.objects.filter(_names("player__user__", q) | _by_id(q))
        if event:
            rows = rows.filter(event_id=event)
        if team:
            rows = rows.filter(team_id=team)
        rows = rows.select_related("player__user", "team", "event").order_by("-event__start_date")
        return [{"id": r.id, "label": _registration_label(r)} for r in rows[:LIMIT]]
    if kind == FieldKind.ORDER:
        rows = RazorpayTransaction.objects.filter(
            Q(order_id__icontains=q) | Q(payment_id__icontains=q) | _names("user__", q)
        )
        if event:
            rows = rows.filter(event_id=event)
        if team:
            rows = rows.filter(team_id=team)
        return [
            {"id": o.order_id, "label": _order_label(o)}
            for o in rows.order_by("-payment_date")[:LIMIT]
        ]
    if kind == FieldKind.SERVICE_REQUEST:
        rows = ServiceRequest.objects.filter(_names("user__", q) | _by_id(q)).order_by(
            "-created_at"
        )
        return [{"id": s.id, "label": _request_label(s)} for s in rows[:LIMIT]]
    if kind == FieldKind.SERIES:
        rows = Series.objects.filter(Q(name__icontains=q) | _by_id(q)).order_by("-start_date")
        return [{"id": s.id, "label": s.name} for s in rows[:LIMIT]]
    return []
