import secrets
from typing import Any

from django.core.exceptions import ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError, transaction
from django.db.models import Count, Exists, Max, OuterRef, Q, QuerySet, Sum
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils.timezone import now
from ninja import Form, Router, Schema, UploadedFile
from ninja.params.functions import File

from server.core.models import User
from server.partners import counts
from server.partners.models import (
    NOTE_MAX,
    ROLE_MAX,
    Link,
    Partner,
    PartnerClickDay,
    TournamentPartner,
    TournamentVisitDay,
)
from server.partners.report import (
    PERIODS,
    build_report,
    partner_placements,
    report_csv,
    visible_placements,
)
from server.partners.schema import (
    CatalogPartnerSchema,
    ManagedPlacementSchema,
    OrderIn,
    PartnerIn,
    PartnerUpdateIn,
    PlacementIn,
    PlacementUpdateIn,
)
from server.tournament.models import Tournament
from server.tournament.utils import can_access_tournament_agent, can_manage_tournament
from server.utils import IMAGE_TYPES, upload_problem

router = Router()


class VisitIn(Schema):
    tournament_id: int


@router.post("/visit", auth=None)
def visit(request: HttpRequest, body: VisitIn) -> HttpResponse:
    tournament = get_object_or_404(Tournament, pk=body.tournament_id)
    if not counts.is_bot(request) and counts.allowed(request, "visit", tournament.pk):
        counts.bump(TournamentVisitDay, tournament=tournament, date=counts.today())
    return HttpResponse(status=204)


@router.api_operation(["GET", "HEAD"], "/go/{placement_id}/{link}", auth=None)
def go(request: HttpRequest, placement_id: int, link: str) -> HttpResponse:
    placement = get_object_or_404(
        TournamentPartner.objects.select_related("partner", "tournament__event"), pk=placement_id
    )
    if link not in placement.partner.links():
        raise Http404
    if (
        placement.removed_at is None
        and not counts.is_bot(request)
        and counts.allowed(request, "click", placement.pk, link)
    ):
        counts.bump(PartnerClickDay, placement=placement, link=link, date=counts.today())
    url = counts.with_utm(placement.partner.url(link), placement.tournament.event.slug or "")
    response = HttpResponseRedirect(url)
    response["Cache-Control"] = "no-store"
    return response


def _message(status: int, message: str) -> JsonResponse:
    return JsonResponse({"message": message}, status=status)


def _user(request: HttpRequest) -> User:
    return request.user  # type: ignore[return-value]


def _locking(user: User) -> Q:
    """Placements that stop the partner's creator editing it: IU's, or on others' tournaments."""
    return Q(added_by_iu=True) | ~Q(tournament__directors=user)


def can_edit_partner(user: User, partner: Partner) -> bool:
    if user.is_staff:
        return True
    return (
        partner.created_by_id == user.id and not partner.placements.filter(_locking(user)).exists()
    )


def can_edit_placement(user: User, placement: TournamentPartner) -> bool:
    return can_manage_tournament(user, placement.tournament) and (
        user.is_staff or not placement.added_by_iu
    )


def _catalog(user: User) -> QuerySet[Partner]:
    return Partner.objects.annotate(
        used_at=Count(
            "placements__tournament",
            filter=Q(placements__removed_at__isnull=True),
            distinct=True,
        ),
        locked=Exists(TournamentPartner.objects.filter(_locking(user), partner=OuterRef("pk"))),
    )


def _catalog_row(user: User, partner: Partner) -> dict[str, Any]:
    editable = user.is_staff or (partner.created_by_id == user.id and not partner.locked)
    return CatalogPartnerSchema(
        id=partner.id,
        slug=partner.slug,
        name=partner.name,
        logo=partner.logo.url if partner.logo else None,
        website_url=partner.website_url,
        shop_url=partner.shop_url,
        instagram_url=partner.instagram_url,
        main_link=partner.main_link,
        used_at=partner.used_at,
        editable=editable,
    ).dict()


def _saved(
    user: User, partner: Partner, fields: dict[str, Any], logo: UploadedFile | None
) -> JsonResponse | dict[str, Any]:
    if logo is not None and (problem := upload_problem(logo, IMAGE_TYPES, "logo")):
        return _message(400, problem)
    for field, value in fields.items():
        setattr(partner, field, value.strip() if isinstance(value, str) else value)
    if logo is not None:
        partner.logo = logo
    try:
        partner.full_clean(exclude=["slug", "created_by"])
    except ValidationError as e:
        return _message(400, " ".join(m for ms in e.message_dict.values() for m in ms))
    partner.save()
    return _catalog_row(user, _catalog(user).get(pk=partner.pk))


@router.get("/catalog")
def search_catalog(request: HttpRequest, text: str = "") -> Any:
    user = _user(request)
    if not can_access_tournament_agent(user):
        return _message(403, "Only tournament directors can see partners.")
    partners = _catalog(user).filter(name__icontains=text.strip())[:20]
    return [_catalog_row(user, p) for p in partners]


@router.post("/catalog")
def create_partner(
    request: HttpRequest,
    data: Form[PartnerIn],
    logo: UploadedFile | None = File(None),  # noqa: B008
) -> Any:
    user = _user(request)
    if not can_access_tournament_agent(user):
        return _message(403, "Only tournament directors can add partners.")
    if logo is None:
        return _message(400, "Add the partner's logo.")
    return _saved(user, Partner(created_by=user), data.dict(), logo)


@router.post("/catalog/{partner_id}")
def update_partner(
    request: HttpRequest,
    partner_id: int,
    data: Form[PartnerUpdateIn],
    logo: UploadedFile | None = File(None),  # noqa: B008
) -> Any:
    user = _user(request)
    partner = get_object_or_404(Partner, pk=partner_id)
    if not can_edit_partner(user, partner):
        return _message(403, "Only IU staff or whoever added this partner can change it.")
    return _saved(user, partner, data.dict(exclude_none=True), logo)


def _managed(request: HttpRequest, tournament_id: int) -> tuple[User, Tournament | None]:
    user = _user(request)
    tournament = get_object_or_404(Tournament, pk=tournament_id)
    return user, tournament if can_manage_tournament(user, tournament) else None


def _clicks_by_placement(placements: QuerySet[TournamentPartner]) -> dict[int, dict[str, int]]:
    found: dict[int, dict[str, int]] = {}
    rows = (
        PartnerClickDay.objects.filter(placement__in=placements)
        .values("placement_id", "link")
        .annotate(total=Sum("count"))
    )
    for row in rows:
        found.setdefault(row["placement_id"], {})[row["link"]] = row["total"]
    return found


def _role_problem(role: str | None, note: str | None) -> str | None:
    if role is not None and not 0 < len(role.strip()) <= ROLE_MAX:
        return f'Give the partner a role of up to {ROLE_MAX} characters, like "Medical partner".'
    if note is not None and len(note.strip()) > NOTE_MAX:
        return f"Keep the note to {NOTE_MAX} characters."
    return None


@router.get("/tournament/{tournament_id}")
def tournament_partners(request: HttpRequest, tournament_id: int) -> Any:
    user, tournament = _managed(request, tournament_id)
    if tournament is None:
        return _message(403, "Only this tournament's directors can see its partners.")
    every = TournamentPartner.objects.filter(tournament=tournament)
    live = every.live().select_related("partner", "tournament")
    clicks = _clicks_by_placement(every)
    catalog = {p.pk: p for p in _catalog(user).filter(placements__tournament=tournament)}
    visits = (
        TournamentVisitDay.objects.filter(tournament=tournament).aggregate(n=Sum("count"))["n"] or 0
    )
    total = sum(sum(by_link.values()) for by_link in clicks.values())
    placements = [
        ManagedPlacementSchema(
            id=p.id,
            partner=CatalogPartnerSchema(**_catalog_row(user, catalog[p.partner_id])),
            role=p.role,
            note=p.note,
            added_by_iu=p.added_by_iu,
            editable=can_edit_placement(user, p),
            clicks={link: clicks.get(p.id, {}).get(link, 0) for link in Link.values},
        ).dict()
        for p in live
    ]
    rate = round(total / visits, 3) if visits else 0
    return {"totals": {"visits": visits, "clicks": total, "rate": rate}, "placements": placements}


@router.post("/tournament/{tournament_id}")
def add_partner(request: HttpRequest, tournament_id: int, body: PlacementIn) -> Any:
    user, tournament = _managed(request, tournament_id)
    if tournament is None:
        return _message(403, "Only this tournament's directors can add partners.")
    if problem := _role_problem(body.role, body.note):
        return _message(400, problem)
    partner = get_object_or_404(Partner, pk=body.partner_id)
    placement = TournamentPartner.objects.filter(tournament=tournament, partner=partner).first()
    if placement is not None and placement.removed_at is None:
        return _message(400, "Already a partner of this tournament")
    last = TournamentPartner.objects.filter(tournament=tournament).live().aggregate(m=Max("order"))
    placement = placement or TournamentPartner(tournament=tournament, partner=partner)
    placement.role, placement.note = body.role.strip(), body.note.strip()
    placement.order = (last["m"] or 0) + 1
    placement.added_by_iu = user.is_staff
    placement.removed_at = None
    try:
        with transaction.atomic():
            placement.save()
    except IntegrityError:  # The same partner, added twice at once.
        return _message(400, "Already a partner of this tournament")
    return {"id": placement.id}


@router.put("/placement/{placement_id}")
def update_placement(request: HttpRequest, placement_id: int, body: PlacementUpdateIn) -> Any:
    placement = get_object_or_404(TournamentPartner.objects.live(), pk=placement_id)
    if not can_edit_placement(_user(request), placement):
        return _message(403, "You can't change this partner.")
    if problem := _role_problem(body.role, body.note):
        return _message(400, problem)
    for field, value in body.dict(exclude_none=True).items():
        setattr(placement, field, value.strip())
    placement.save()
    return {"id": placement.id}


@router.post("/tournament/{tournament_id}/order")
def reorder_partners(request: HttpRequest, tournament_id: int, body: OrderIn) -> Any:
    _, tournament = _managed(request, tournament_id)
    if tournament is None:
        return _message(403, "Only this tournament's directors can reorder its partners.")
    live = {p.id: p for p in TournamentPartner.objects.filter(tournament=tournament).live()}
    if len(body.ids) != len(live) or set(body.ids) != set(live):
        return _message(400, "The order must list each of this tournament's partners once.")
    with transaction.atomic():  # One refresh of the tournament's pages, not one per row.
        for order, pk in enumerate(body.ids):
            if live[pk].order != order:
                live[pk].order = order
                live[pk].save(update_fields=["order"])
    return {"ids": body.ids}


@router.delete("/placement/{placement_id}")
def remove_placement(request: HttpRequest, placement_id: int) -> HttpResponse:
    placement = get_object_or_404(TournamentPartner.objects.live(), pk=placement_id)
    if not can_edit_placement(_user(request), placement):
        return _message(403, "You can't remove this partner.")
    placement.removed_at = now()
    placement.save(update_fields=["removed_at"])
    return HttpResponse(status=204)


def _report_scope(
    request: HttpRequest, partner: str | None, tournament: int | None
) -> tuple[QuerySet[TournamentPartner], Partner | None]:
    placements = visible_placements(_user(request))
    chosen = None
    if partner:
        placements = placements.filter(partner__slug=partner)
        chosen = Partner.objects.filter(slug=partner, placements__in=placements).distinct().first()
    if tournament:
        placements = placements.filter(tournament_id=tournament)
    return placements, chosen


def _share_url(partner: Partner) -> str | None:
    return f"/partners/shared/{partner.share_token}" if partner.share_token else None


@router.get("/report")
def report(
    request: HttpRequest,
    period: str = "season",
    partner: str | None = None,
    tournament: int | None = None,
) -> Any:
    if period not in PERIODS:
        return _message(400, "Pick this season, the last 30 days or all time.")
    placements, chosen = _report_scope(request, partner, tournament)
    data = build_report(placements, period, counts.today(), partner=chosen)
    visible = visible_placements(_user(request))
    data["choices"] = {
        "partners": [
            {"slug": slug, "name": name}
            for slug, name in visible.order_by("partner__name")
            .values_list("partner__slug", "partner__name")
            .distinct()
        ],
        "tournaments": [
            {"id": pk, "title": title}
            for pk, title in visible.order_by("tournament__event__title")
            .values_list("tournament_id", "tournament__event__title")
            .distinct()
        ],
    }
    data["share"] = None
    if chosen is not None:
        can_make = _shareable(request, chosen.slug) is not None
        if can_make or chosen.share_token:
            data["share"] = {"url": _share_url(chosen), "can_make": can_make}
    return data


@router.get("/report.csv")
def report_download(
    request: HttpRequest,
    period: str = "season",
    partner: str | None = None,
    tournament: int | None = None,
) -> HttpResponse:
    if period not in PERIODS:
        return _message(400, "Pick this season, the last 30 days or all time.")
    placements, _ = _report_scope(request, partner, tournament)
    return report_csv(placements, period, counts.today(), "partner-report")


def _shareable(request: HttpRequest, slug: str, *, strict: bool = True) -> Partner | None:
    """None for a partner this user can't share, and for one that doesn't exist.

    The link shows the partner everywhere, so directors make links only for partners
    that are on nothing but their tournaments; `strict=False` is for turning one off.
    """
    user = _user(request)
    partners = Partner.objects.filter(slug=slug, placements__in=visible_placements(user))
    if strict and not user.is_staff:
        partners = partners.exclude(
            placements__in=TournamentPartner.objects.exclude(tournament__directors=user)
        )
    return partners.first()


@router.post("/{slug}/share")
def make_share_link(request: HttpRequest, slug: str, new: bool = False) -> Any:
    """The partner's link, made if there is none; `new` replaces it, so the old one stops."""
    partner = _shareable(request, slug)
    if partner is None:
        return _message(403, "Only IU staff can share a partner that is at other tournaments too.")
    if new or not partner.share_token:
        partner.share_token = secrets.token_urlsafe(24)
        partner.save(update_fields=["share_token"])
    return {"url": _share_url(partner)}


@router.delete("/{slug}/share")
def turn_off_share_link(request: HttpRequest, slug: str) -> HttpResponse:
    partner = _shareable(request, slug, strict=False)
    if partner is None:
        return _message(403, "Only IU staff or this partner's tournament directors can do this.")
    partner.share_token = None
    partner.save(update_fields=["share_token"])
    return HttpResponse(status=204)


def _private(response: HttpResponse) -> HttpResponse:
    response["Cache-Control"] = "no-store"
    response["X-Robots-Tag"] = "noindex"
    response["Referrer-Policy"] = "no-referrer"
    return response


def _shared_partner(token: str) -> Partner:
    if not token:
        raise Http404
    return get_object_or_404(Partner, share_token=token)


@router.get("/shared/{token}.csv", auth=None)
def shared_report_download(
    request: HttpRequest, token: str, period: str = "season"
) -> HttpResponse:
    partner = _shared_partner(token)
    if period not in PERIODS:
        return _message(400, "Pick this season, the last 30 days or all time.")
    placements = partner_placements(partner)
    return _private(report_csv(placements, period, counts.today(), partner.slug))


@router.get("/shared/{token}", auth=None)
def shared_report(request: HttpRequest, token: str, period: str = "season") -> HttpResponse:
    partner = _shared_partner(token)
    if period not in PERIODS:
        return _message(400, "Pick this season, the last 30 days or all time.")
    data = build_report(partner_placements(partner), period, counts.today(), partner=partner)
    data["choices"] = data["share"] = None
    return _private(JsonResponse(data, encoder=DjangoJSONEncoder))
