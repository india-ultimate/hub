import csv
import datetime
from collections import defaultdict
from typing import Any

from django.db.models import Q, QuerySet, Sum
from django.http import HttpResponse

from server.core.models import User
from server.partners.models import (
    Link,
    Partner,
    PartnerClickDay,
    TournamentPartner,
    TournamentVisitDay,
)
from server.payment_account.api import _safe
from server.season.models import Season

PERIODS = ("season", "30d", "all")
APRIL = 4  # Without a season row, a season runs April to March.
Range = tuple[datetime.date | None, datetime.date | None]


def visible_placements(user: User) -> QuerySet[TournamentPartner]:
    """Removed placements too: their past numbers still count."""
    placements = TournamentPartner.objects.select_related("partner", "tournament__event")
    if user.is_staff:
        return placements
    return placements.filter(tournament__directors=user).distinct()


def partner_placements(partner: Partner) -> QuerySet[TournamentPartner]:
    return TournamentPartner.objects.select_related("partner", "tournament__event").filter(
        partner=partner
    )


def _season_range(day: datetime.date) -> tuple[datetime.date, datetime.date]:
    season = Season.containing(day)
    if season is not None:
        return season.start_date, season.end_date
    start = datetime.date(day.year if day.month >= APRIL else day.year - 1, APRIL, 1)
    return start, datetime.date(start.year + 1, 3, 31)


def period_range(period: str, today: datetime.date) -> Range:
    if period == "season":
        return _season_range(today)
    if period == "30d":
        return today - datetime.timedelta(days=29), today
    return None, None


def previous_range(period: str, today: datetime.date) -> Range | None:
    if period == "season":
        start, _ = _season_range(today)
        return _season_range(start - datetime.timedelta(days=1))
    if period == "30d":
        return today - datetime.timedelta(days=59), today - datetime.timedelta(days=30)
    return None


def _within(span: Range) -> Q:
    start, end = span
    q = Q()
    if start is not None:
        q &= Q(date__gte=start)
    if end is not None:
        q &= Q(date__lte=end)
    return q


def _numbers(
    placements: list[TournamentPartner], span: Range
) -> tuple[dict[int, int], dict[int, dict[str, int]]]:
    """Visits per tournament and clicks per placement and link, inside the span."""
    visits = {
        row["tournament_id"]: row["n"]
        for row in TournamentVisitDay.objects.filter(
            _within(span), tournament_id__in={p.tournament_id for p in placements}
        )
        .values("tournament_id")
        .annotate(n=Sum("count"))
    }
    clicks: dict[int, dict[str, int]] = defaultdict(dict)
    for row in (
        PartnerClickDay.objects.filter(_within(span), placement__in=placements)
        .values("placement_id", "link")
        .annotate(n=Sum("count"))
    ):
        clicks[row["placement_id"]][row["link"]] = row["n"]
    return visits, clicks


def _totals(
    placements: list[TournamentPartner],
    visits: dict[int, int],
    clicks: dict[int, dict[str, int]],
) -> tuple[int, int]:
    # A page's visits count once, however many partners were on it.
    page_visits = sum(visits.get(t, 0) for t in {p.tournament_id for p in placements})
    return page_visits, sum(sum(clicks.get(p.id, {}).values()) for p in placements)


def _rate(clicks: int, visits: int) -> float:
    return round(clicks / visits, 3) if visits else 0


def _change(now: int, before: int) -> float | None:
    return round((now - before) / before, 3) if before else None


def _in_span(placement: TournamentPartner, span: Range, has_numbers: bool) -> bool:
    start, end = span
    event = placement.tournament.event
    overlaps = (start is None or event.end_date >= start) and (
        end is None or event.start_date <= end
    )
    return has_numbers or overlaps


def build_report(
    placements: QuerySet[TournamentPartner],
    period: str,
    today: datetime.date,
    *,
    partner: Partner | None,
) -> dict[str, Any]:
    span = period_range(period, today)
    every = list(placements)
    visits, clicks = _numbers(every, span)
    shown = [
        p for p in every if _in_span(p, span, bool(visits.get(p.tournament_id) or clicks.get(p.id)))
    ]
    shown.sort(key=lambda p: (p.tournament.event.start_date, p.id), reverse=True)
    page_visits, total_clicks = _totals(shown, visits, clicks)
    totals: dict[str, Any] = {
        "events": len({p.tournament_id for p in shown}),
        "visits": page_visits,
        "clicks": total_clicks,
        "rate": _rate(total_clicks, page_visits),
        "visits_change": None,
        "clicks_change": None,
    }
    before = previous_range(period, today)
    if partner is not None and before is not None:
        old_visits, old_clicks = _totals(every, *_numbers(every, before))
        totals["visits_change"] = _change(page_visits, old_visits)
        totals["clicks_change"] = _change(total_clicks, old_clicks)
    links = {link: sum(clicks.get(p.id, {}).get(link, 0) for p in shown) for link in Link.values}
    rows = [
        {
            "tournament_id": p.tournament_id,
            "event": p.tournament.event.title,
            "start_date": p.tournament.event.start_date,
            "end_date": p.tournament.event.end_date,
            "partner_slug": p.partner.slug,
            "partner": p.partner.name,
            "role": p.role,
            "visits": visits.get(p.tournament_id, 0),
            "clicks": sum(clicks.get(p.id, {}).values()),
            "rate": _rate(sum(clicks.get(p.id, {}).values()), visits.get(p.tournament_id, 0)),
        }
        for p in shown
    ]
    header = None
    if partner is not None:
        header = {
            "name": partner.name,
            "logo": partner.logo.url if partner.logo else None,
            "roles": sorted({p.role for p in shown}),
            "events": totals["events"],
        }
    return {"header": header, "totals": totals, "rows": rows, "links": links}


def report_csv(
    placements: QuerySet[TournamentPartner], period: str, today: datetime.date, filename: str
) -> HttpResponse:
    span = period_range(period, today)
    every = list(placements)
    visits: dict[tuple[int, datetime.date], int] = {
        (row.tournament_id, row.date): row.count
        for row in TournamentVisitDay.objects.filter(
            _within(span), tournament_id__in={p.tournament_id for p in every}
        )
    }
    clicks: dict[tuple[int, datetime.date], dict[str, int]] = defaultdict(dict)
    for click in PartnerClickDay.objects.filter(_within(span), placement__in=every):
        clicks[(click.placement_id, click.date)][click.link] = click.count
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{filename}.csv"'
    writer = csv.writer(response)
    writer.writerow(
        ["date", "event", "partner", "role", "visits"] + [f"{link}_clicks" for link in Link.values]
    )
    for p in every:
        days = {d for t, d in visits if t == p.tournament_id} | {
            d for pk, d in clicks if pk == p.id
        }
        for day in sorted(days):
            by_link = clicks.get((p.id, day), {})
            writer.writerow(
                [
                    day.isoformat(),
                    _safe(p.tournament.event.title),
                    _safe(p.partner.name),
                    _safe(p.role),
                    visits.get((p.tournament_id, day), 0),
                ]
                + [by_link.get(link, 0) for link in Link.values]
            )
    return response
