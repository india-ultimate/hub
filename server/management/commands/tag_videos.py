import csv
from collections import Counter
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from server.core.models import Team
from server.national_teams.models import Squad
from server.tournament.models import Event, Match, Tournament
from server.videos.models import Video, VideoLink, VideoRejection

YES = {"yes", "y", "ok", "approved"}
NO = {"no", "n", "skip"}
TAGS = ["kind", "tournament_id", "event_id", "squad_id", "event_name", "opponent", "team_india"]
NONE = "none"  # A tournament_id that takes the video's tournament away.


def _id(text: str) -> int | None:
    return int(text) if text.strip() and text.strip().lower() != NONE else None


def _ids(text: str) -> list[int]:
    return [int(i) for i in text.replace(";", "/").split("/") if i.strip()]


class Command(BaseCommand):
    help = (
        "Tag videos from a reviewed sheet (kind, tournament, match, event, teams, squad, "
        "team_india). A dry run unless --write."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("sheet", help="the review sheet, a CSV with a video_id column")
        parser.add_argument("--write", action="store_true", help="save the changes")
        parser.add_argument(
            "--include-medium", action="store_true", help="also tag medium-confidence rows"
        )

    def handle(self, *args: Any, **options: Any) -> None:
        with open(options["sheet"], newline="") as f:
            rows = list(csv.DictReader(f))
        self._check(rows)
        counts: Counter[tuple[str, str]] = Counter()
        with transaction.atomic():
            for row in rows:
                category = row.get("category") or row["kind"]
                counts[category, self._row(row, options["include_medium"])] += 1
            if not options["write"]:
                transaction.set_rollback(True)
        for (category, outcome), n in sorted(counts.items()):
            done = "tagged" if options["write"] else "to tag"
            self.stdout.write(f"{category}: {n} {done if outcome == 'tag' else outcome}")
        if not options["write"]:
            self.stdout.write("Dry run; add --write to save")

    def _check(self, rows: list[dict[str, str]]) -> None:
        """Every id must exist before anything is written."""
        errors = []
        videos = Video.objects.in_bulk([int(r["video_id"]) for r in rows])
        matches = Match.objects.in_bulk([i for r in rows if (i := _id(r.get("match_id", "")))])
        known = {
            "tournament": set(Tournament.objects.values_list("id", flat=True)),
            "event": set(Event.objects.values_list("id", flat=True)),
            "squad": set(Squad.objects.values_list("id", flat=True)),
        }
        teams = set(Team.objects.values_list("id", flat=True))
        draft = Tournament.Status.DRAFT
        drafts = {
            "tournament": set(Tournament.objects.filter(status=draft).values_list("id", flat=True)),
            "event": set(
                Tournament.objects.filter(status=draft).values_list("event_id", flat=True)
            ),
        }
        for row in rows:
            line = f"video {row['video_id']}"
            video = videos.get(int(row["video_id"]))
            if not video:
                errors.append(f"{line}: unknown video {row['video_id']}")
            elif row.get("youtube") and row["youtube"] != video.watch_url:
                errors.append(f"{line}: {video.watch_url} is not {row['youtube']}")
            if row["kind"] not in Video.Kind.values:
                errors.append(f"{line}: unknown kind {row['kind']}")
            for name, ids in known.items():
                if (i := _id(row.get(f"{name}_id", ""))) and i not in ids:
                    errors.append(f"{line}: unknown {name} {i}")
                elif i and i in drafts.get(name, ()):
                    errors.append(f"{line}: {name} {i} is a draft")
            errors += [
                f"{line}: unknown team {t}" for t in _ids(row.get("team_ids", "")) if t not in teams
            ]
            if m := _id(row.get("match_id", "")):
                match = matches.get(m)
                tournament = _id(row.get("tournament_id", ""))
                if not match:
                    errors.append(f"{line}: unknown match {m}")
                elif match.tournament_id in drafts["tournament"]:
                    errors.append(f"{line}: match {m} is a draft")
                elif tournament and match.tournament_id != tournament:
                    errors.append(f"{line}: match {m} is not in tournament {tournament}")
        if errors:
            raise CommandError("Nothing written:\n" + "\n".join(errors))

    def _row(self, row: dict[str, str], include_medium: bool) -> str:
        video = Video.objects.get(pk=int(row["video_id"]))
        name = f"{video.id} {video.title[:60]}"
        approve = row.get("approve", "").strip()
        confident = row["confidence"] == "high" or (
            include_medium and row["confidence"] == "medium"
        )
        skip = None
        if approve.lower() in NO:
            skip = "said no"
        elif approve and approve.lower() not in YES:
            skip = "needs a fix"
            self.stdout.write(f"{name}: skipped (needs a fix: {approve})")
        elif not approve and not confident:
            skip = f"{row['confidence']} confidence"
        elif not approve and row.get("flags", "").strip():
            skip = "flagged, needs a yes"
        if skip:
            return f"skipped ({skip})"

        changes: list[str] = []
        match_id = _id(row.get("match_id", ""))
        tags: dict[str, Any] = {
            "kind": row["kind"],
            "event_id": _id(row.get("event_id", "")),
            "squad_id": _id(row.get("squad_id", "")),
            "event_name": row.get("event_name", "").strip(),
            "opponent": row.get("opponent", "").strip(),
        }
        # The sheet adds a tournament, and takes one away only when it says none.
        if tournament := _id(row.get("tournament_id", "")):
            tags["tournament_id"] = tournament
        elif row.get("tournament_id", "").strip().lower() == NONE:
            tags["tournament_id"] = None
        # A squad or an opponent turns it on in save(); listed here so a dry run shows it.
        # Otherwise an older sheet, with no team_india column, leaves the flag as it is.
        implied = bool(tags["squad_id"] or tags["opponent"])
        if implied or "team_india" in row:
            tags["team_india"] = implied or row["team_india"].strip().lower() in YES
        if match_id and self._link(video, match_id, changes):
            tags["tournament_id"] = Match.objects.get(pk=match_id).tournament_id
        fields = [f for f in TAGS if f in tags and getattr(video, f) != tags[f]]
        for field in fields:
            changes.append(f"{field} {getattr(video, field)!r} -> {tags[field]!r}")
            setattr(video, field, tags[field])
        if fields:
            video.save()
        team_ids = set(_ids(row.get("team_ids", "")))
        if set(video.teams.values_list("id", flat=True)) != team_ids:
            video.teams.set(team_ids)
            changes.append(f"teams -> {sorted(team_ids)}")
        if not changes:
            return "unchanged"
        self.stdout.write(f"{name}: " + "; ".join(changes))
        return "tag"

    def _link(self, video: Video, match_id: int, changes: list[str]) -> bool:
        """Link as a director's Add would; another match a director chose stays. Linked?"""
        links = video.links.filter(source=VideoLink.Source.DIRECTOR)
        if kept := list(links.exclude(match_id=match_id).values_list("match_id", flat=True)):
            changes.append(f"keeps its director link to match {', '.join(map(str, kept))}")
            return False
        if video.links.filter(source=VideoLink.Source.AUTO).exclude(match_id=match_id).delete()[0]:
            changes.append("auto links dropped")
        if VideoRejection.objects.filter(video=video, match_id=match_id).delete()[0]:
            changes.append(f"rejection of match {match_id} dropped")
        if not links.filter(match_id=match_id).exists():
            VideoLink.objects.update_or_create(
                video=video, match_id=match_id, defaults={"source": VideoLink.Source.DIRECTOR}
            )
            changes.append(f"link to match {match_id}")
        return True
