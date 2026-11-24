from django.db.models import Q

from server.committee.models import Role
from server.core.models import User


def can_manage_national_teams(user: User) -> bool:
    """Staff, and anyone with a current role in a committee that has the switch."""
    if user.is_staff:
        return True
    return (
        Role.objects.current()
        .filter(Q(committee__can_manage_national_teams=True), user=user)
        .exists()
    )
