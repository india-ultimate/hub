from collections import Counter
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from server.tournament.models import Match
from server.utils import ist_now
from server.videos.models import Video
from server.videos.schema import public_videos
from server.videos.sync import in_play, refresh, sync
from server.videos.youtube import YouTubeError


class Command(BaseCommand):
    help = "Store the channels' YouTube videos and link them to their matches."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--if-in-play", action="store_true", help="only while matches run")
        parser.add_argument("--backfill", action="store_true", help="every upload; a dry run")
        parser.add_argument("--write", action="store_true", help="save a backfill")
        parser.add_argument("--refresh", action="store_true", help="re-read every stored video")

    def handle(self, *args: Any, **options: Any) -> None:
        now = ist_now()
        if options["if_in_play"] and not in_play(now):
            return
        if not settings.YOUTUBE_API_KEY:
            self.stdout.write("YOUTUBE_API_KEY is not set; nothing to sync")
            return
        try:
            if options["refresh"]:
                self.stdout.write(f"Refreshed {refresh(now)} videos")
            elif options["backfill"]:
                # The report reads the videos before a dry run takes them back.
                with transaction.atomic():
                    self._report(sync(now, pages=None), options["write"])
                    if not options["write"]:
                        transaction.set_rollback(True)
            else:
                sync(now)
        except YouTubeError as e:
            raise CommandError(str(e)) from None

    def _report(self, proposals: list[tuple[str, int | None]], write: bool) -> None:
        titles = dict(Video.objects.values_list("youtube_id", "title"))
        matches = Match.objects.select_related("tournament__event").in_bulk(
            [m for _, m in proposals if m]
        )
        totals: Counter[str] = Counter()
        for youtube_id, match_id in proposals:
            if match_id:
                match = matches[match_id]
                event = match.tournament.event.title
                totals[event] += 1
                self.stdout.write(f"{event} | {match.name} | {titles.get(youtube_id, youtube_id)}")
        linked = sum(totals.values())
        # Unlinked videos the sync put on one tournament show there under More videos.
        more = public_videos(
            Video.objects.filter(
                youtube_id__in=[i for i, m in proposals if not m], links=None
            ).exclude(tournament=None)
        ).values_list("title", "tournament__event__title")
        for title, event in more:
            totals[event] += 1
            self.stdout.write(f"{event} | More videos | {title}")
        for event, count in totals.items():
            self.stdout.write(f"{event}: {count}")
        self.stdout.write(
            f"Videos: {len({i for i, _ in proposals})}. Match links: {linked}. "
            f"Videos under More videos: {len(more)}."
        )
        if not write:
            self.stdout.write("Dry run; add --write to save")
