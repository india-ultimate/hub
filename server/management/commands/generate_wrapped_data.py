from typing import Any

from django.core.management.base import BaseCommand, CommandParser

from server.core.models import Player
from server.wrapped.models import PlayerWrapped
from server.wrapped.stats import player_year_stats


class Command(BaseCommand):
    help = "Generate year-end wrapped data for all players for specified years"

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--years",
            nargs="+",
            type=int,
            default=[2024, 2025],
            help="Years to generate wrapped data for (default: 2024 2025)",
        )
        parser.add_argument(
            "--player-id",
            type=int,
            default=None,
            help="Generate wrapped data for a specific player only",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Force regenerate even if wrapped data already exists",
        )

    def generate_wrapped_data(
        self, player: Player, year: int, force: bool = False
    ) -> PlayerWrapped | None:
        """Generate wrapped data for a single player for a given year."""
        # Check if already exists
        if not force:
            try:
                existing = PlayerWrapped.objects.get(player=player, year=year)
                self.stdout.write(
                    self.style.WARNING(
                        f"Skipping {player.user.get_full_name()} - {year} (already exists)"
                    )
                )
                return existing
            except PlayerWrapped.DoesNotExist:
                pass

        self.stdout.write(f"Generating wrapped data for {player.user.get_full_name()} - {year}...")

        # Create or update wrapped data
        wrapped_data, created = PlayerWrapped.objects.update_or_create(
            player=player,
            year=year,
            defaults=player_year_stats(player, year),
        )

        action = "Created" if created else "Updated"
        self.stdout.write(
            self.style.SUCCESS(f"{action} wrapped data for {player.user.get_full_name()} - {year}")
        )

        return wrapped_data

    def handle(self, *args: Any, **options: Any) -> None:
        years = options["years"]
        player_id = options.get("player_id")
        force = options.get("force", False)

        if player_id:
            try:
                players = [Player.objects.get(id=player_id)]
            except Player.DoesNotExist:
                self.stderr.write(self.style.ERROR(f"Player with ID {player_id} not found"))
                return
        else:
            players = list(Player.objects.all())

        total_players = len(players)
        self.stdout.write(
            f"Generating wrapped data for {total_players} players for years {years}..."
        )

        for year in years:
            self.stdout.write(f"\n=== Processing year {year} ===")
            for player in players:
                try:
                    self.generate_wrapped_data(player, year, force=force)
                except Exception as e:
                    self.stderr.write(
                        self.style.ERROR(
                            f"Error generating wrapped data for {player.user.get_full_name()} - {year}: {e!s}"
                        )
                    )
                    continue

        self.stdout.write(self.style.SUCCESS("\nCompleted generating wrapped data!"))
