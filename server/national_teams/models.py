from collections.abc import Iterable
from typing import Any

from django.db import models
from django.db.models import Q
from django.utils.text import slugify
from django_prometheus.models import ExportModelOperationsMixin

from server.core.models import Player


class InternationalEvent(ExportModelOperationsMixin("international_event"), models.Model):  # type: ignore[misc]
    class Surface(models.TextChoices):
        GRASS = "Grass"
        BEACH = "Beach"
        INDOOR = "Indoor"

    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=150, unique=True)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    location = models.CharField(max_length=200, blank=True)
    surface = models.CharField(max_length=10, choices=Surface.choices)
    wfdf_url = models.URLField(unique=True, null=True, blank=True)

    class Meta:
        ordering = ["-start_date", "name"]

    def __str__(self) -> str:
        return self.name


class Squad(ExportModelOperationsMixin("squad"), models.Model):  # type: ignore[misc]
    class Division(models.TextChoices):
        MIXED = "Mixed"
        OPEN = "Open"
        WOMENS = "Women's"

    class Age(models.TextChoices):
        OPEN = "Open"
        U17 = "U17"
        U20 = "U20"
        U24 = "U24"
        MASTERS = "Masters"
        GRAND_MASTERS = "Grand Masters"
        GREAT_GRAND_MASTERS = "Great Grand Masters"

    event = models.ForeignKey(InternationalEvent, on_delete=models.CASCADE, related_name="squads")
    division = models.CharField(max_length=10, choices=Division.choices)
    age = models.CharField(max_length=20, choices=Age.choices)
    placing = models.PositiveSmallIntegerField(null=True, blank=True)
    wfdf_team_id = models.PositiveIntegerField(null=True, blank=True)
    # WFDF player ids an editor removed, so a re-import leaves them out.
    removed_wfdf_ids = models.JSONField(null=True, blank=True)
    slug = models.SlugField(max_length=150, unique=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["event", "division", "age"], name="unique_squad")
        ]

    def __str__(self) -> str:
        return f"{self.name} at {self.event.name}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self.slug:
            base = slugify(f"{self.name} {self.event.name}")
            self.slug = base
            number = 1
            while Squad.objects.filter(slug=self.slug).exists():
                self.slug = f"{base}-{number}"
                number += 1
        super().save(*args, **kwargs)

    @property
    def name(self) -> str:
        if self.age == self.Age.OPEN:
            return f"India {self.division}"
        return f"India {self.age} {self.division}"


class SquadMember(ExportModelOperationsMixin("squad_member"), models.Model):  # type: ignore[misc]
    class Status(models.TextChoices):
        LINKED = "linked"
        CONFIRM = "confirm"
        PICK = "pick"
        NONE = "none"
        NAME_ONLY = "name_only"

    class Role(models.TextChoices):
        PLAYER = "Player"
        CAPTAIN = "Captain"
        SPIRIT_CAPTAIN = "Spirit Captain"
        COACH = "Coach"
        ASSISTANT_COACH = "Assistant Coach"
        MANAGER = "Manager"
        PHYSIO = "Physio"

    squad = models.ForeignKey(Squad, on_delete=models.CASCADE, related_name="members")
    name = models.CharField(max_length=150)
    player = models.ForeignKey(
        Player,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="squad_memberships",
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.NONE)
    candidates = models.ManyToManyField(Player, blank=True, related_name="+")
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.PLAYER)
    jersey = models.PositiveSmallIntegerField(null=True, blank=True)
    wfdf_player_id = models.PositiveIntegerField(null=True, blank=True)
    games = models.PositiveSmallIntegerField(null=True, blank=True)
    goals = models.PositiveSmallIntegerField(null=True, blank=True)
    assists = models.PositiveSmallIntegerField(null=True, blank=True)
    set_by_editor = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["squad", "wfdf_player_id"],
                condition=Q(wfdf_player_id__isnull=False),
                name="unique_squad_wfdf_player",
            )
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def is_linked(self) -> bool:
        return self.status == self.Status.LINKED and self.player_id is not None


PLAYING_ROLES = frozenset(
    {SquadMember.Role.PLAYER, SquadMember.Role.CAPTAIN, SquadMember.Role.SPIRIT_CAPTAIN}
)

NEEDS_WORK = Q(
    status__in=[
        SquadMember.Status.CONFIRM,
        SquadMember.Status.PICK,
        SquadMember.Status.NONE,
    ]
) | Q(status=SquadMember.Status.LINKED, player__isnull=True)


def order_squads(squads: Iterable[Squad]) -> list[Squad]:
    divisions = [value for value, _ in Squad.Division.choices]
    ages = [value for value, _ in Squad.Age.choices]
    return sorted(
        squads,
        key=lambda s: (
            -s.event.start_date.toordinal(),
            divisions.index(s.division),
            ages.index(s.age),
        ),
    )
