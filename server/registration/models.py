"""Players a team admin has added for a tournament but not yet paid for."""

from django.db import models

from server.core.models import Player, Team, User
from server.series.models import Role
from server.tournament.models import Event


class RosterEntry(models.Model):
    """One unpaid line. Its state is computed, never stored: see state.py.

    Paying turns it into a Registration (the roster of record) and deletes it.
    """

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="roster_entries")
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="roster_entries")
    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="roster_entries")
    # On a series event the series role decides instead.
    role = models.CharField(max_length=6, choices=Role.choices, default=Role.DEFAULT)
    added_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, blank=True, null=True, related_name="roster_entries_added"
    )
    added_at = models.DateTimeField(auto_now_add=True)
    # Set while the entry is in an open checkout, so two admins can't pay for
    # the same person. Released lazily after 20 minutes unpaid.
    held_by_order = models.ForeignKey(
        "server.RazorpayTransaction",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="held_entries",
    )

    class Meta:
        unique_together = ("event", "team", "player")
        ordering = ["added_at", "id"]

    def __str__(self) -> str:
        return f"{self.player} for {self.team} at {self.event}"


class RosterSwap(models.Model):
    """A paid place passed from one player to another. No money moves."""

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="roster_swaps")
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="roster_swaps")
    out_player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="swapped_out")
    in_player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="swapped_in")
    by = models.ForeignKey(
        User, on_delete=models.SET_NULL, blank=True, null=True, related_name="roster_swaps_made"
    )
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-id"]

    def __str__(self) -> str:
        return f"{self.out_player} → {self.in_player} for {self.team} at {self.event}"


class RosterWindowException(models.Model):
    """A team let into a tournament's roster window, or its team registration
    window, after it closed. Either date is empty when that window is the event's."""

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="roster_exceptions")
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="roster_exceptions")
    until = models.DateField(blank=True, null=True)
    late_days = models.PositiveIntegerField(default=0)
    # Paise per player
    late_fee = models.PositiveIntegerField(default=0)
    team_until = models.DateField(blank=True, null=True)
    team_late_days = models.PositiveIntegerField(default=0)
    # Paise, once for the team
    team_late_fee = models.PositiveIntegerField(default=0)
    granted_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="granted_roster_exceptions",
    )
    ticket = models.ForeignKey(
        "server.Ticket", on_delete=models.SET_NULL, blank=True, null=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("event", "team")

    def __str__(self) -> str:
        return f"{self.team} at {self.event} until {self.until or self.team_until}"


class RosterMove(models.Model):
    """A player moved from one team's roster to another's at an event."""

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="roster_moves")
    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="roster_moves")
    from_team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="moved_out")
    to_team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="moved_in")
    # The payment that went with them, so a later payment on the old team is refunded
    line = models.ForeignKey(
        "server.RazorpayTransactionPlayer",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="roster_moves",
    )
    by = models.ForeignKey(
        User, on_delete=models.SET_NULL, blank=True, null=True, related_name="roster_moves_made"
    )
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-id"]

    def __str__(self) -> str:
        return f"{self.player}: {self.from_team} → {self.to_team} at {self.event}"
