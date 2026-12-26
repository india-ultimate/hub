"""A player's participation letters, each as a page or a PDF, and the public check."""

from typing import Any, cast

from django.core import signing
from django.db.models import Q
from django.http import HttpRequest, HttpResponse, HttpResponseForbidden, HttpResponseNotFound
from django.shortcuts import get_object_or_404
from ninja import Router

from server.core.models import User
from server.guardians.access import is_guardian_of, wards_of
from server.letters.render import SALT, letters, render_html, render_pdf
from server.tournament.models import Registration, Tournament

router = Router()


def _may_see(request: HttpRequest, registration: Registration) -> bool:
    user = request.user
    return bool(
        user.is_staff
        or registration.player.user_id == user.pk
        or is_guardian_of(user, registration.player)
    )


def _letter(request: HttpRequest, registration_id: int) -> Registration | HttpResponse:
    registration = get_object_or_404(letters(), pk=registration_id)
    if not _may_see(request, registration):
        return HttpResponseForbidden("This letter is not yours.")
    return registration


@router.get("/letters", response={200: list[dict[str, Any]]})
def list_letters(request: HttpRequest) -> list[dict[str, Any]]:
    user = cast(User, request.user)
    mine = letters().filter(Q(player__user=user) | Q(player__in=wards_of(user).values("player")))
    return [
        {
            "id": r.pk,
            "event": r.event.title,
            "team": r.team.name,
            "start_date": r.event.start_date.isoformat(),
            "end_date": r.event.end_date.isoformat(),
            "status": (
                "Played"
                if r.event.tournament.status == Tournament.Status.COMPLETED
                else "Registered"
            ),
            # A guardian sees their wards' letters beside their own.
            "player": "" if r.player.user_id == user.pk else r.player.user.get_full_name(),
        }
        for r in mine.order_by("-event__start_date", "-pk")
    ]


@router.get("/letters/{registration_id}/page")
def letter_page(request: HttpRequest, registration_id: int) -> HttpResponse:
    registration = _letter(request, registration_id)
    if isinstance(registration, HttpResponse):
        return registration
    response = HttpResponse(render_html(registration, "page"), content_type="text/html")
    # The Hub shows this page in an iframe; Django's default would refuse that.
    response["X-Frame-Options"] = "SAMEORIGIN"
    response["Cache-Control"] = "private, no-store"
    return response


@router.get("/letters/{registration_id}/pdf")
def letter_pdf(request: HttpRequest, registration_id: int) -> HttpResponse:
    registration = _letter(request, registration_id)
    if isinstance(registration, HttpResponse):
        return registration
    response = HttpResponse(render_pdf(registration), content_type="application/pdf")
    name = f"participation-{registration.event.slug or registration.event_id}"
    response["Content-Disposition"] = f'attachment; filename="{name}.pdf"'
    response["Cache-Control"] = "private, no-store"
    return response


@router.get("/letters/verify/{token}", auth=None)
def verify_letter(request: HttpRequest, token: str) -> HttpResponse:
    """Anyone holding a letter can check it against today's records."""
    try:
        registration_id = signing.Signer(salt=SALT).unsign_object(token)
        registration = letters().get(pk=int(registration_id))
    except (signing.BadSignature, ValueError, TypeError, Registration.DoesNotExist):
        return HttpResponseNotFound(
            "This letter can't be verified: India Ultimate Hub has no matching record."
        )
    response = HttpResponse(render_html(registration, "verify"), content_type="text/html")
    response["X-Frame-Options"] = "SAMEORIGIN"
    # It names a person to anyone with the link: always fresh, never in a search index.
    response["Cache-Control"] = "no-store"
    response["X-Robots-Tag"] = "noindex"
    return response
