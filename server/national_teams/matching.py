import unicodedata
from dataclasses import dataclass

from server.core.models import Player
from server.national_teams.models import SquadMember


@dataclass
class Match:
    status: str
    player: Player | None
    candidates: list[Player]


def normalise(name: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", name).casefold().split())


class NameIndex:
    def __init__(self) -> None:
        self.full: dict[str, list[int]] = {}
        self.first_last: dict[tuple[str, str], list[int]] = {}
        rows = Player.objects.values_list("pk", "user__first_name", "user__last_name")
        for pk, first_name, last_name in rows:
            first = normalise(first_name)
            hub_full = normalise(f"{first_name} {last_name}")
            self.full.setdefault(hub_full, []).append(pk)
            if first and hub_full:
                key = (first.split()[0], hub_full.split()[-1])
                self.first_last.setdefault(key, []).append(pk)

    def players(self, pks: list[int]) -> list[Player]:
        return list(Player.objects.select_related("user").filter(pk__in=pks).order_by("pk"))


def match_name(name: str, index: NameIndex | None = None) -> Match:
    wanted = normalise(name)
    tokens = wanted.split()
    if not tokens:
        return Match(SquadMember.Status.NONE, None, [])
    index = index or NameIndex()
    full = index.players(index.full.get(wanted, []))
    first_last = index.players(index.first_last.get((tokens[0], tokens[-1]), []))
    if len(full) == 1:
        return Match(SquadMember.Status.LINKED, full[0], [])
    if not full and len(first_last) == 1:
        return Match(SquadMember.Status.CONFIRM, None, first_last)
    if len(full) > 1:
        return Match(SquadMember.Status.PICK, None, full)
    if len(first_last) > 1:
        return Match(SquadMember.Status.PICK, None, first_last)
    return Match(SquadMember.Status.NONE, None, [])


def apply_match(member: SquadMember, index: NameIndex | None = None) -> None:
    if member.set_by_editor:
        return
    match = match_name(member.name, index)
    if match.player and (
        SquadMember.objects.filter(squad_id=member.squad_id, player=match.player)
        .exclude(pk=member.pk)
        .exists()
    ):
        match = Match(SquadMember.Status.CONFIRM, None, [match.player])
    member.status = match.status
    member.player = match.player
    member.save()
    member.candidates.set(match.candidates)
