import csv
import datetime
import importlib
import tempfile
from io import StringIO
from pathlib import Path
from typing import Any

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from server.core.models import Team, User
from server.national_teams.models import InternationalEvent, Squad
from server.tournament.models import Event, Match, Tournament
from server.videos.models import Video, VideoLink, VideoRejection

DAY = datetime.date(2025, 5, 17)
COLUMNS = [
    "video_id",
    "youtube",
    "title",
    "category",
    "kind",
    "tournament_id",
    "match_id",
    "event_id",
    "event_name",
    "team_ids",
    "squad_id",
    "opponent",
    "confidence",
    "flags",
    "approve",
]


def _event(title: str) -> Event:
    return Event.objects.create(
        title=title,
        start_date=DAY,
        end_date=DAY,
        team_registration_start_date=DAY,
        team_registration_end_date=DAY,
        player_registration_start_date=DAY,
        player_registration_end_date=DAY,
    )


class TagVideosTests(TestCase):
    def setUp(self) -> None:
        self.tournament = Tournament.objects.create(
            event=_event("Bharat Trophy 2025 (Open)"), status=Tournament.Status.COMPLETED
        )
        self.old_event = _event("Bharat Trophy 2023")
        self.kerala = Team.objects.create(name="Kerala")
        self.goa = Team.objects.create(name="Goa")
        self.match = Match.objects.create(
            tournament=self.tournament,
            sequence_number=1,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
            team_1=self.kerala,
            team_2=self.goa,
        )
        wbuc = InternationalEvent.objects.create(
            name="WBUC 2025", slug="wbuc-2025", start_date=DAY, surface="Beach"
        )
        self.squad = Squad.objects.create(
            event=wbuc, division=Squad.Division.MIXED, age=Squad.Age.OPEN
        )
        self.videos = [
            Video.objects.create(youtube_id=f"video{i:06d}", title=f"V{i}") for i in range(5)
        ]
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def row(self, video: Video, **fields: str) -> dict[str, str]:
        return {
            "video_id": str(video.id),
            "youtube": video.watch_url,
            "title": video.title,
            "category": "hub_match",
            "kind": "match",
            "confidence": "high",
            **fields,
        }

    def run_sheet(self, rows: list[dict[str, str]], *args: str) -> str:
        path = Path(self.dir.name) / "sheet.csv"
        with path.open("w", newline="") as f:
            writer = csv.DictWriter(f, COLUMNS, restval="")
            writer.writeheader()
            writer.writerows(rows)
        out = StringIO()
        call_command("tag_videos", str(path), *args, stdout=out)
        return out.getvalue()

    def sheet(self) -> list[dict[str, str]]:
        a, b, c, d, e = self.videos
        return [
            self.row(a, match_id=str(self.match.id)),
            self.row(
                b,
                category="legacy_match",
                event_id=str(self.old_event.id),
                team_ids=f"{self.kerala.id}/{self.goa.id}",
            ),
            self.row(
                c,
                category="nt_match",
                squad_id=str(self.squad.id),
                opponent="Philippines",
                event_name="WBUC 2025",
            ),
            self.row(d, category="conference_talk", kind="talk", confidence="medium"),
            self.row(
                e, category="hub_stream", kind="stream", tournament_id=str(self.tournament.id)
            ),
        ]

    def tags_of(self, video: Video) -> dict[str, Any]:
        video.refresh_from_db()
        return {
            "kind": video.kind,
            "tournament": video.tournament_id,
            "event": video.event_id,
            "squad": video.squad_id,
            "event_name": video.event_name,
            "opponent": video.opponent,
            "teams": sorted(video.teams.values_list("id", flat=True)),
            "links": list(video.links.values_list("match_id", "source")),
        }

    def test_dry_run_writes_nothing(self) -> None:
        out = self.run_sheet(self.sheet())
        self.assertIn("Dry run", out)
        self.assertIn("hub_match: 1 to tag", out)
        self.assertIn("conference_talk: 1 skipped (medium confidence)", out)
        self.assertIn(f"link to match {self.match.id}", out)
        self.assertEqual(VideoLink.objects.count(), 0)
        self.assertEqual(set(Video.objects.values_list("kind", flat=True)), {"match"})

    def test_write_tags_every_high_row(self) -> None:
        self.run_sheet(self.sheet(), "--write")
        a, b, c, d, e = self.videos
        base: dict[str, Any] = {
            "kind": "match",
            "tournament": None,
            "event": None,
            "squad": None,
            "event_name": "",
            "opponent": "",
            "teams": [],
            "links": [],
        }
        self.assertEqual(
            self.tags_of(a),
            {**base, "tournament": self.tournament.id, "links": [(self.match.id, "director")]},
        )
        teams = sorted([self.kerala.id, self.goa.id])
        self.assertEqual(self.tags_of(b), {**base, "event": self.old_event.id, "teams": teams})
        self.assertEqual(
            self.tags_of(c),
            {**base, "squad": self.squad.id, "opponent": "Philippines", "event_name": "WBUC 2025"},
        )
        self.assertEqual(self.tags_of(d), base)  # medium: needs --include-medium
        self.assertEqual(
            self.tags_of(e), {**base, "kind": "stream", "tournament": self.tournament.id}
        )

    def test_include_medium_and_approve_column(self) -> None:
        rows = self.sheet()
        rows[0]["approve"] = "no"
        rows[1]["approve"] = "Kerala should be Goa"  # a fix to make first
        rows[2]["flags"] = "which squad?"
        rows[4]["confidence"] = "low"
        rows[4]["approve"] = "yes"
        out = self.run_sheet(rows, "--write", "--include-medium")
        a, b, c, d, e = self.videos
        self.assertIn("nt_match: 1 skipped (flagged, needs a yes)", out)
        self.assertIsNone(self.tags_of(c)["squad"])
        self.assertEqual(self.tags_of(a)["links"], [])
        self.assertEqual(self.tags_of(b)["teams"], [])
        self.assertIn("skipped (needs a fix: Kerala should be Goa)", out)
        self.assertEqual(self.tags_of(d)["kind"], "talk")
        self.assertEqual(self.tags_of(e)["kind"], "stream")

    def test_idempotent(self) -> None:
        self.run_sheet(self.sheet(), "--write")
        out = self.run_sheet(self.sheet(), "--write")
        self.assertIn("hub_match: 1 unchanged", out)
        self.assertEqual(VideoLink.objects.count(), 1)

    def test_keeps_director_links_and_drops_auto_ones(self) -> None:
        a, b, *_ = self.videos
        other = Match.objects.create(
            tournament=self.tournament,
            sequence_number=2,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
        )
        director = User.objects.create(username="director")
        VideoLink.objects.create(video=a, match=other, source="director", linked_by=director)
        VideoLink.objects.create(video=b, match=other, source="auto")
        VideoRejection.objects.create(video=b, match=self.match)
        rows = [
            self.row(a, match_id=str(self.match.id)),
            self.row(b, match_id=str(self.match.id)),
        ]
        out = self.run_sheet(rows, "--write")
        self.assertIn(f"keeps its director link to match {other.id}", out)
        self.assertEqual(self.tags_of(a)["links"], [(other.id, "director")])
        self.assertEqual(self.tags_of(b)["links"], [(self.match.id, "director")])
        self.assertFalse(VideoRejection.objects.exists())

    def test_rejects_unknown_ids(self) -> None:
        a, b, c, d, e = self.videos
        rows = [
            self.row(a, match_id="999999"),
            self.row(b, team_ids="999998"),
            self.row(c, squad_id="999997"),
            self.row(d, kind="lecture"),
            self.row(e, youtube="https://www.youtube.com/watch?v=someoneelse"),
            {**self.row(e), "video_id": "999996"},
            self.row(e, event_id="999995", tournament_id="999994"),
        ]
        with self.assertRaises(CommandError) as raised:
            self.run_sheet(rows, "--write")
        message = str(raised.exception)
        for expected in [
            "unknown match 999999",
            "unknown team 999998",
            "unknown squad 999997",
            "unknown kind lecture",
            "is not https://www.youtube.com/watch?v=someoneelse",
            "unknown video 999996",
            "unknown event 999995",
            "unknown tournament 999994",
        ]:
            self.assertIn(expected, message)
        self.assertFalse(VideoLink.objects.exists())
        self.assertFalse(Video.objects.exclude(teams=None).exists())

    def test_refuses_drafts(self) -> None:
        Tournament.objects.filter(pk=self.tournament.pk).update(status=Tournament.Status.DRAFT)
        a, b, c, *_ = self.videos
        rows = [
            self.row(a, match_id=str(self.match.id)),
            self.row(b, tournament_id=str(self.tournament.id)),
            self.row(c, event_id=str(self.tournament.event_id)),
        ]
        with self.assertRaises(CommandError) as raised:
            self.run_sheet(rows)
        for what in (
            f"match {self.match.id}",
            f"tournament {self.tournament.id}",
            f"event {self.tournament.event_id}",
        ):
            self.assertIn(f"{what} is a draft", str(raised.exception))

    def test_match_must_be_in_the_tournament(self) -> None:
        other = Tournament.objects.create(event=_event("Elsewhere"), status="COM")
        row = self.row(self.videos[0], match_id=str(self.match.id), tournament_id=str(other.id))
        with self.assertRaisesMessage(CommandError, "is not in tournament"):
            self.run_sheet([row])

    def test_team_india_column(self) -> None:
        a, b, c, d, e = self.videos
        Video.objects.filter(id=e.id).update(tournament=self.tournament)
        rows = [
            self.row(a, category="nt_other", kind="feature", team_india="yes"),
            self.row(b, category="nt_match", event_name="WMUC 2024", opponent="USA"),
            self.row(c, category="nt_match", squad_id=str(self.squad.id), opponent="Spain"),
            self.row(d, category="conference_talk", kind="talk"),
            # Filed under a domestic tournament by the sync: "none" takes it away.
            self.row(e, team_india="yes", opponent="Spain", tournament_id="none"),
        ]
        path = Path(self.dir.name) / "v2.csv"
        with path.open("w", newline="") as f:
            writer = csv.DictWriter(f, [*COLUMNS, "team_india"], restval="")
            writer.writeheader()
            writer.writerows(rows)
        out = StringIO()
        call_command("tag_videos", str(path), "--write", stdout=out)
        flags = dict(Video.objects.values_list("id", "team_india"))
        self.assertEqual(
            [True, True, True, False, True], [flags[v.id] for v in self.videos], out.getvalue()
        )
        self.assertIsNone(self.tags_of(e)["tournament"])
        again = StringIO()
        call_command("tag_videos", str(path), "--write", stdout=again)
        self.assertNotIn("to tag", again.getvalue())
        self.assertNotIn("tagged", again.getvalue())

    def test_dry_run_lists_the_flag_an_opponent_turns_on(self) -> None:
        a = self.videos[0]
        out = self.run_sheet([self.row(a, category="nt_match", opponent="USA")])  # Old sheet.
        self.assertIn("team_india False -> True", out)
        self.assertFalse(Video.objects.get(id=a.id).team_india)

    def test_migration_flags_videos_with_a_squad_or_an_opponent(self) -> None:
        from django.apps import apps

        migration = importlib.import_module("server.migrations.0231_video_team_india")
        a, b, c, *_ = self.videos
        Video.objects.filter(id=a.id).update(squad=self.squad)  # update() skips save().
        Video.objects.filter(id=b.id).update(opponent="USA")
        migration.flag_national_team_videos(apps, None)
        flags = dict(Video.objects.values_list("id", "team_india"))
        self.assertEqual([True, True, False], [flags[v.id] for v in (a, b, c)])

    def test_old_sheet_leaves_the_flag(self) -> None:
        a = self.videos[0]
        Video.objects.filter(id=a.id).update(team_india=True)
        self.run_sheet([self.row(a, kind="talk")], "--write")
        self.assertTrue(Video.objects.get(id=a.id).team_india)
