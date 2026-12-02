from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from ninja import Router, Schema

from server.partners import counts
from server.partners.models import PartnerClickDay, TournamentPartner, TournamentVisitDay
from server.tournament.models import Tournament

router = Router()


class VisitIn(Schema):
    tournament_id: int


@router.post("/visit", auth=None)
def visit(request: HttpRequest, body: VisitIn) -> HttpResponse:
    tournament = get_object_or_404(Tournament, pk=body.tournament_id)
    if not counts.is_bot(request):
        counts.bump(TournamentVisitDay, tournament=tournament, date=counts.today())
    return HttpResponse(status=204)


@router.api_operation(["GET", "HEAD"], "/go/{placement_id}/{link}", auth=None)
def go(request: HttpRequest, placement_id: int, link: str) -> HttpResponse:
    placement = get_object_or_404(
        TournamentPartner.objects.select_related("partner", "tournament__event"), pk=placement_id
    )
    if link not in placement.partner.links():
        raise Http404
    if placement.removed_at is None and not counts.is_bot(request):
        counts.bump(PartnerClickDay, placement=placement, link=link, date=counts.today())
    url = counts.with_utm(placement.partner.url(link), placement.tournament.event.slug or "")
    response = HttpResponseRedirect(url)
    response["Cache-Control"] = "no-store"
    return response
