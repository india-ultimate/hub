from collections import Counter
from typing import Any

from django.core.cache import cache
from django.core.management.base import BaseCommand, CommandParser
from django.db import transaction

from server.cache.store import safe
from server.core.cities import clean_team_city
from server.core.models import Team


class Command(BaseCommand):
    help = "Clean team city names the way saving a team does. Previews unless --apply is given."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--apply", action="store_true", help="Write the changes.")

    def handle(self, *args: Any, **options: Any) -> None:
        groups: Counter[str] = Counter()
        two_cities: list[str] = []
        changed = 0
        dropped: list[str] = []
        with transaction.atomic():
            for team in Team.objects.exclude(city__isnull=True).exclude(city="").order_by("slug"):
                city, state_ut = clean_team_city(team.city, team.state_ut)
                if (city, state_ut) == (team.city, team.state_ut):
                    continue
                changed += 1
                if options["apply"]:
                    Team.objects.filter(pk=team.pk).update(city=city, state_ut=state_ut)
                shown = city or "(no city)"
                if state_ut != team.state_ut:
                    shown += f", state {state_ut}"
                groups[f"{(team.city or '').strip().lower()} → {shown}"] += 1
                if not city:
                    dropped.append(f'{team.slug}: "{team.city}" → (no city)')
                elif any(sep in (team.city or "") for sep in ",/"):
                    two_cities.append(f'{team.slug}: "{team.city}" → {city}')
        if options["apply"]:
            safe(lambda: cache.delete("teams:cities"), None)
        for line, count in groups.most_common():
            self.stdout.write(f"{line} · {count}")
        if dropped:
            self.stdout.write("No city left:")
            for line in dropped:
                self.stdout.write(line)
        if two_cities:
            self.stdout.write("Two cities, kept the first:")
            for line in two_cities:
                self.stdout.write(line)
        verb = "changed" if options["apply"] else "would change"
        self.stdout.write(f"{changed} team{'' if changed == 1 else 's'} {verb}")
