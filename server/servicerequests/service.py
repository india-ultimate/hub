from django.db import transaction

from server.core.models import Player, User
from server.season.models import Season
from server.servicerequests.models import ServiceRequest, ServiceRequestStatus
from server.subscription import sponsorship


def approve_sponsorship(item: ServiceRequest, by: User) -> tuple[Season | None, list[Player]]:
    """Grant the season to each requested player, then mark the request approved.

    Granted before the status is saved, so the grant records who approved it:
    the status signal grants too, and whichever runs first wins. It also covers
    a request created already approved, whose players the signal cannot see.
    """
    season = item.season or Season.current()
    if season is None:
        return None, []
    players = list(item.service_players.all())
    for player in players:
        sponsorship.grant(player, season, by=by, request=item)
    if item.status != ServiceRequestStatus.APPROVED:
        item.status = ServiceRequestStatus.APPROVED
        item.save()
    return season, players


def reject(item: ServiceRequest) -> None:
    item.status = ServiceRequestStatus.REJECTED
    item.save()


def decide(item_id: int, approve: bool, by: User) -> ServiceRequest:
    """Approve or reject a pending request, on a locked row so only one decision lands.

    Raises ValueError, with a message to show staff, when it was already decided
    or there is no season to grant.
    """
    with transaction.atomic():
        item = ServiceRequest.objects.select_for_update().get(pk=item_id)
        if item.status != ServiceRequestStatus.PENDING:
            raise ValueError("Someone else decided this request first.")
        if not approve:
            reject(item)
        elif approve_sponsorship(item, by)[0] is None:
            raise ValueError("There is no season to grant. Ask an admin to add one.")
    return item
