"""A participation letter, drawn as the Hub page, the PDF or the public check."""

import io
from typing import Any, Literal

from django.conf import settings
from django.core import signing
from django.db.models import Count, F, Q, QuerySet
from django.template.loader import render_to_string
from django.utils.timezone import now

from server.receipts.money import india_date
from server.receipts.render import _logo_data_uri, _register_fonts
from server.tournament.models import Match, Registration, Tournament

Mode = Literal["page", "pdf", "verify"]
SALT = "server.letters.verify"


def letters() -> QuerySet[Registration]:
    """Rosters a letter can speak for: a team in a sanctioned event that is on or done."""
    return Registration.objects.filter(
        event__is_iu_sanctioned=True,
        event__tournament__teams=F("team"),
        event__tournament__status__in=[
            Tournament.Status.SCHEDULING,
            Tournament.Status.LIVE,
            Tournament.Status.COMPLETED,
        ],
    ).select_related("event__tournament", "team", "player__user")


def verify_token(registration: Registration) -> str:
    return signing.Signer(salt=SALT).sign_object(registration.pk)


def _settled(registration: Registration) -> bool:
    """Whether the team's standing is final: it played, and every match of its own is completed.

    With no match at all, the seeding is only the draw."""
    team = registration.team_id
    counts = (
        Match.objects.filter(tournament=registration.event.tournament)
        .filter(Q(team_1=team) | Q(team_2=team))
        .aggregate(total=Count("id"), open=Count("id", filter=~Q(status=Match.Status.COMPLETED)))
    )
    return counts["total"] > 0 and counts["open"] == 0


def _context(registration: Registration, mode: Mode) -> dict[str, Any]:
    event = registration.event
    tournament = event.tournament
    played = tournament.status == Tournament.Status.COMPLETED
    seeding = tournament.current_seeding or {}
    # As the team profile reads a final placing: the position the team holds.
    place = next(
        (int(k) for k, tid in seeding.items() if tid == registration.team_id and str(k).isdigit()),
        None,
    )
    return {
        "mode": mode,
        "r": registration,
        "event": event,
        "name": registration.player.user.get_full_name(),
        "played": played,
        "role": (
            registration.get_role_display()
            if registration.role != Registration.Role.DEFAULT
            else ""
        ),
        "location": "" if event.location == "unknown" else event.location,
        "place": place if played and _settled(registration) else None,
        "teams": len(seeding),
        "issuer": settings.RECEIPT_ISSUER,
        "logo": _logo_data_uri(),
        "date": india_date(now()),
        "verify_url": f"{settings.PUBLIC_URL}/verify/{verify_token(registration)}",
    }


def render_html(registration: Registration, mode: Mode) -> str:
    return render_to_string("letters/letter.html", _context(registration, mode))


def render_pdf(registration: Registration) -> bytes:
    from xhtml2pdf import pisa

    _register_fonts()
    out = io.BytesIO()
    result = pisa.CreatePDF(render_html(registration, "pdf"), dest=out)
    if result.err:
        raise RuntimeError(f"Could not draw letter {registration.pk} as a PDF")
    return out.getvalue()
