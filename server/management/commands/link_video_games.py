import csv
from collections import Counter
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from server.tournament.models import Match, Tournament
from server.videos.models import Video, VideoLink, VideoRejection
from server.videos.sync import is_field_stream

COLUMNS = ["video_id", "match_id", "start_s", "approve"]


def _clock(seconds: int | None) -> str:
    if seconds is None:
        return "the start"
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def _cell(row: dict[str, str | None], column: str) -> str:
    return (row.get(column) or "").strip()


def _game(match: Match) -> str:
    teams = " v ".join(t.name.strip() for t in (match.team_1, match.team_2) if t)
    return f"match {match.id} ({teams or 'teams to come'}, {match.tournament.event.title})"


class Command(BaseCommand):
    help = (
        "Link the games a long video shows, each where it starts, from a reviewed sheet "
        "(video_id, match_id, start_s, approve). A 'yes' links the game; a 'no' removes it "
        "as a director's Remove does, so the sync leaves the pair alone; blank skips. "
        "A dry run unless --write."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("sheet", help="the review sheet, a CSV")
        parser.add_argument("--write", action="store_true", help="save the links")

    def handle(self, *args: Any, **options: Any) -> None:
        # utf-8-sig reads a spreadsheet export's byte order mark as nothing.
        with open(options["sheet"], newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            if missing := [c for c in COLUMNS if c not in (reader.fieldnames or [])]:
                raise CommandError(f"Nothing written: missing columns: {', '.join(missing)}")
            rows = list(reader)
        self._check(rows)
        counts: Counter[str] = Counter()
        with transaction.atomic():
            for row in rows:
                counts[self._row(row, options["write"])] += 1
            self._dropped_auto(rows)
            if not options["write"]:
                transaction.set_rollback(True)
        for outcome, n in sorted(counts.items()):
            self.stdout.write(f"{n} {outcome}")
        if not options["write"]:
            self.stdout.write("Dry run; add --write to save")

    def _check(self, rows: list[dict[str, str | None]]) -> None:
        """Every row must be sound before anything is written."""
        errors = []
        ids = [(_cell(r, "video_id"), _cell(r, "match_id")) for r in rows]
        videos = Video.objects.in_bulk([int(v) for v, _ in ids if v.isdecimal()])
        matches = Match.objects.select_related("tournament").in_bulk(
            [int(m) for _, m in ids if m.isdecimal()]
        )
        seen = set()
        for row, (video_id, match_id) in zip(rows, ids, strict=True):
            line = f"video {video_id} match {match_id}"
            video = videos.get(int(video_id)) if video_id.isdecimal() else None
            match = matches.get(int(match_id)) if match_id.isdecimal() else None
            if not video_id.isdecimal():
                errors.append(f"{line}: video must be a number")
            elif not video:
                errors.append(f"{line}: unknown video {video_id}")
            if not match_id.isdecimal():
                errors.append(f"{line}: match must be a number")
            elif not match:
                errors.append(f"{line}: unknown match {match_id}")
            elif match.tournament.status == Tournament.Status.DRAFT:
                errors.append(f"{line}: match {match.id} is a draft")
            if _cell(row, "approve").lower() not in {"yes", "no", ""}:
                errors.append(f"{line}: approve must be yes, no or blank")
            start = _cell(row, "start_s")
            if _cell(row, "approve").lower() != "yes" and not start:
                pass  # Only a game being linked needs its start.
            elif not start.isdecimal():
                errors.append(f"{line}: start must be a whole number of seconds")
            elif video and video.duration_s and int(start) >= video.duration_s:
                errors.append(f"{line}: start {start} is past the video's end")
            if video and match:
                if (video.id, match.id) in seen:
                    errors.append(f"{line}: listed twice")
                seen.add((video.id, match.id))
        if errors:
            raise CommandError("Nothing written:\n" + "\n".join(errors))

    def _row(self, row: dict[str, str | None], write: bool) -> str:
        approve = _cell(row, "approve").lower()
        if approve == "no":
            return self._reject(row, write)
        if approve != "yes":
            return "skipped (not approved)"
        video = Video.objects.get(pk=int(_cell(row, "video_id")))
        match = Match.objects.select_related("team_1", "team_2", "tournament__event").get(
            pk=int(_cell(row, "match_id"))
        )
        start_s = int(_cell(row, "start_s"))
        link = VideoLink.objects.filter(video=video, match=match).first()
        director = VideoLink.Source.DIRECTOR
        if link and link.source == director and link.start_s == start_s:
            return "unchanged"
        if link:
            change = f"{_game(match)}: start {_clock(link.start_s)} -> {_clock(start_s)}"
            link.source, link.start_s = director, start_s
            link.save()
        else:
            change = f"link to {_game(match)} at {_clock(start_s)}"
            VideoLink.objects.create(video=video, match=match, source=director, start_s=start_s)
        if VideoRejection.objects.filter(video=video, match=match).delete()[0]:
            change += f"; rejection of match {match.id} dropped"
        # As a director's Add does: the video is shown, filed under the game's tournament.
        if video.tournament_id in (None, match.tournament_id) and (
            video.hidden or video.tournament_id is None
        ):
            video.hidden, video.tournament = False, match.tournament
            video.save()
            change += "; shown"
        self.stdout.write(f"{video.id} {video.title[:50]}: {change}")
        return "linked" if write else "to link"

    def _dropped_auto(self, rows: list[dict[str, str | None]]) -> None:
        """On a stream without a field, the sync drops every automatic link beside a director's."""
        touched = {int(_cell(r, "video_id")) for r in rows if _cell(r, "approve").lower() == "yes"}
        for video in Video.objects.filter(pk__in=touched).order_by("pk"):
            if is_field_stream(video) or not video.links.filter(source=VideoLink.Source.DIRECTOR):
                continue
            auto = video.links.filter(source=VideoLink.Source.AUTO).select_related(
                "match__team_1", "match__team_2", "match__tournament__event"
            )
            for link in auto.order_by("match_id"):
                self.stdout.write(
                    f"{video.id} {video.title[:50]}: auto link to {_game(link.match)} "
                    "goes at the next sync"
                )

    def _reject(self, row: dict[str, str | None], write: bool) -> str:
        """As a director's Remove: the link goes and the sync never makes it again."""
        video = Video.objects.get(pk=int(_cell(row, "video_id")))
        match = Match.objects.select_related("team_1", "team_2", "tournament__event").get(
            pk=int(_cell(row, "match_id"))
        )
        link = VideoLink.objects.filter(video=video, match=match).first()
        removed = link is not None
        if link:
            link.delete()
        _, made = VideoRejection.objects.get_or_create(video=video, match=match)
        if not removed and not made:
            return "unchanged"
        # Unlinked, it would show under More videos; it may be another event's video.
        if not video.links.exists() and video.tournament_id == match.tournament_id:
            video.tournament = None
            video.save()
        change = f"{link.source} link removed" if link else "rejected"
        self.stdout.write(f"{video.id} {video.title[:50]}: not {_game(match)}: {change}")
        if removed:
            return "removed" if write else "to remove"
        return "rejected" if write else "to reject"
