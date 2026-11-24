from typing import Any

from django.core.management.base import BaseCommand

from server.cache import net, store
from server.tournament.models import Tournament
from server.utils import today


class Command(BaseCommand):
    help = "List every draft tournament whose team registration has opened"

    def handle(self, *args: Any, **options: Any) -> None:
        # On or before today, so dates edited after a run, or a missed run, still list it.
        opened = Tournament.objects.filter(
            event__team_registration_start_date__lte=today(), status=Tournament.Status.DRAFT
        )
        ids = []
        for tournament in opened.select_related("event"):
            self.stdout.write(f"Listing {tournament.event.title} ({tournament.pk})")
            ids.append(tournament.pk)
        # A bulk update sends no signals, so the pages are refreshed by hand.
        with net.covered(Tournament):
            Tournament.objects.filter(pk__in=ids, status=Tournament.Status.DRAFT).update(
                status=Tournament.Status.SCHEDULING
            )
            for tid in ids:
                store.bump(str(tid))
            if ids:
                store.bump(store.ALL)
