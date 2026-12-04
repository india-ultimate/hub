import logging

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from ninja import Router, UploadedFile
from ninja.params.functions import File

from server.accreditation.certificate import read_certificate
from server.accreditation.models import Accreditation
from server.accreditation.schema import AccreditationFormSchema, AccreditationSchema
from server.core.models import Player
from server.middleware import unlogged
from server.schema import Response
from server.subscription.api import may_see
from server.transaction.models import AuthenticatedHttpRequest
from server.types import message_response
from server.utils import PDF_TYPE, upload_problem

router = Router()
logger = logging.getLogger(__name__)


@router.post("/accreditation", response={200: AccreditationSchema, 400: Response})
def add_accreditation(
    request: AuthenticatedHttpRequest,
    accreditation: AccreditationFormSchema,
    certificate: UploadedFile = File(...),  # noqa: B008
) -> tuple[int, Accreditation | message_response]:
    if problem := upload_problem(certificate, (PDF_TYPE,), "certificate"):
        return 400, {"message": problem}
    try:
        player = Player.objects.get(id=accreditation.player_id)
    except Player.DoesNotExist:
        return 400, {"message": "Player does not exist"}
    if not may_see(request.user, player):
        return 400, {"message": "Only this player or their guardian can add their accreditation"}

    details = read_certificate(certificate)
    if isinstance(details, str):
        logger.warning("Accreditation refused for player %s: %s", player.id, details)
        return 400, {
            "message": "We couldn't read this certificate. Upload the PDF you downloaded "
            "from WFDF Academy or the old rules.wfdf.sport site."
        }
    if not details.is_for(player.user):
        logger.warning("Accreditation refused for player %s: name doesn't match", player.id)
        return 400, {
            "message": f"This certificate is for {unlogged(details.name)}, not "
            f"{unlogged(player.user.get_full_name()) or 'this player'}. Upload the player's own certificate, or "
            "correct the name on their profile if it's wrong."
        }
    certificate.seek(0)

    try:
        acc = player.accreditation
    except Accreditation.DoesNotExist:
        acc = Accreditation(player=player)
    acc.certificate = certificate
    acc.certificate_code = details.code
    acc.level = details.level
    acc.date = details.issued
    acc.expiry_date = details.expires

    try:
        with transaction.atomic():
            acc.save()
    except ValidationError as e:
        logger.warning("Accreditation refused for player %s: %s", player.id, e.messages)
        return 400, {"message": " ".join(e.messages)}
    except IntegrityError:
        # The same upload sent twice at once: the other one saved first.
        saved = Accreditation.objects.filter(player=player).first()
        if saved is None or saved.certificate_code != details.code:
            return 400, {"message": "This certificate is already on another player's profile."}
        return 200, saved
    return 200, acc
