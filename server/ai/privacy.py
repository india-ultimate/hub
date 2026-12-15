from server.core.models import User
from server.guardians.access import wards_of


def involves_minor(user: User) -> bool:
    player = getattr(user, "player_profile", None)
    return bool(player and player.is_minor) or wards_of(user).exists()
