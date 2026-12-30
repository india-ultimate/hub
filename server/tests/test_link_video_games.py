import csv
import datetime
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from server.core.models import Team
from server.tournament.models import Event, Match, Tournament
from server.videos.models import Video, VideoLink, VideoRejection
from server.videos.sync import link

DAY = datetime.date(2025, 12, 20)
COLUMNS = ["video_id", "match_id", "start_s", "teams", "approve"]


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


class LinkVideoGamesTests(TestCase):
    def setUp(self) -> None:
        tournament = Tournament.objects.create(
            event=_event("Mixed Nationals"), status=Tournament.Status.COMPLETED
        )
        a, b = Team.objects.create(name="Stall 7"), Team.objects.create(name="No Fly Zone")
        self.games = [
            Match.objects.create(
                tournament=tournament,
                sequence_number=i,
                placeholder_seed_1=1,
                placeholder_seed_2=2,
                team_1=a,
                team_2=b,
            )
            for i in range(3)
        ]
        draft = Tournament.objects.create(event=_event("Draft"), status=Tournament.Status.DRAFT)
        self.draft_game = Match.objects.create(
            tournament=draft, sequence_number=1, placeholder_seed_1=1, placeholder_seed_2=2
        )
        self.video = Video.objects.create(
            youtube_id="2_TSJSUEW1g", title="Day 2 | Morning Session", duration_s=6 * 3600
        )
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def row(self, match: Match, start_s: int | str, approve: str = "yes") -> dict[str, str]:
        return {
            "video_id": str(self.video.id),
            "match_id": str(match.id),
            "start_s": str(start_s),
            "teams": "Stall 7 v No Fly Zone",
            "approve": approve,
        }

    def run_sheet(
        self,
        rows: list[dict[str, str]],
        *args: str,
        columns: list[str] = COLUMNS,
        encoding: str = "utf-8",
    ) -> str:
        path = Path(self.dir.name) / "sheet.csv"
        with path.open("w", newline="", encoding=encoding) as f:
            writer = csv.DictWriter(f, columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        out = StringIO()
        call_command("link_video_games", str(path), *args, stdout=out)
        return out.getvalue()

    def links(self) -> list[tuple[int, str, int | None]]:
        return list(
            VideoLink.objects.order_by("match_id").values_list("match_id", "source", "start_s")
        )

    def test_a_dry_run_writes_nothing(self) -> None:
        out = self.run_sheet([self.row(self.games[0], 404)])
        game = self.games[0].id
        self.assertIn(
            f"link to match {game} (Stall 7 v No Fly Zone, Mixed Nationals) at 0:06:44", out
        )
        self.assertIn("1 to link", out)
        self.assertIn("Dry run", out)
        self.assertEqual(self.links(), [])

    def test_write_links_every_approved_game_at_its_start(self) -> None:
        rows = [
            self.row(self.games[0], 404),
            self.row(self.games[1], 5700),
            self.row(self.games[2], 11000, approve=""),
        ]
        out = self.run_sheet(rows, "--write")
        self.assertIn("2 linked", out)
        self.assertIn("1 skipped (not approved)", out)
        director = VideoLink.Source.DIRECTOR
        self.assertEqual(
            self.links(), [(self.games[0].id, director, 404), (self.games[1].id, director, 5700)]
        )

    def test_an_auto_link_becomes_the_directors_and_takes_the_new_start(self) -> None:
        VideoLink.objects.create(
            video=self.video, match=self.games[0], source=VideoLink.Source.AUTO, start_s=600
        )
        out = self.run_sheet([self.row(self.games[0], 404)], "--write")
        self.assertIn("start 0:10:00 -> 0:06:44", out)
        self.assertEqual(self.links(), [(self.games[0].id, VideoLink.Source.DIRECTOR, 404)])

    def test_a_link_already_right_is_unchanged(self) -> None:
        VideoLink.objects.create(
            video=self.video, match=self.games[0], source=VideoLink.Source.DIRECTOR, start_s=404
        )
        out = self.run_sheet([self.row(self.games[0], 404)], "--write")
        self.assertIn("1 unchanged", out)

    def test_a_directors_rejection_of_the_pair_is_dropped(self) -> None:
        VideoRejection.objects.create(video=self.video, match=self.games[0])
        self.run_sheet([self.row(self.games[0], 404)], "--write")
        self.assertFalse(VideoRejection.objects.exists())

    def test_other_links_on_the_video_stay(self) -> None:
        VideoLink.objects.create(
            video=self.video, match=self.games[2], source=VideoLink.Source.DIRECTOR
        )
        self.run_sheet([self.row(self.games[0], 404)], "--write")
        self.assertEqual(len(self.links()), 2)

    def test_a_bad_row_stops_everything(self) -> None:
        cases = {
            "unknown video 999999": {**self.row(self.games[0], 1), "video_id": "999999"},
            "unknown match 999999": {**self.row(self.games[0], 1), "match_id": "999999"},
            f"match {self.draft_game.id} is a draft": self.row(self.draft_game, 1),
            "start 21600 is past the video's end": self.row(self.games[1], 6 * 3600),
            "start must be a whole number of seconds": self.row(self.games[1], "1:00"),
            "approve must be yes, no or blank": self.row(self.games[1], 1, approve="maybe"),
            "video must be a number": {**self.row(self.games[1], 1), "video_id": ""},
            "match must be a number": {**self.row(self.games[1], 1), "match_id": "x"},
            "start must be a whole number": self.row(self.games[1], "\u00b2"),
        }
        for message, bad in cases.items():
            with self.subTest(message):
                with self.assertRaisesMessage(CommandError, message):
                    self.run_sheet([self.row(self.games[2], 50), bad], "--write")
                self.assertEqual(self.links(), [])

    def test_a_pair_listed_twice_stops_everything(self) -> None:
        with self.assertRaisesMessage(CommandError, "listed twice"):
            self.run_sheet([self.row(self.games[0], 1), self.row(self.games[0], 2)], "--write")

    def test_the_same_pair_written_differently_still_counts_twice(self) -> None:
        twice = {**self.row(self.games[0], 2), "match_id": f" {self.games[0].id}"}
        with self.assertRaisesMessage(CommandError, "listed twice"):
            self.run_sheet([self.row(self.games[0], 1), twice], "--write")

    def test_a_sheet_without_a_column_says_which(self) -> None:
        with self.assertRaisesMessage(CommandError, "missing columns: start_s"):
            self.run_sheet(
                [self.row(self.games[0], 1)], columns=["video_id", "match_id", "approve"]
            )

    def test_a_spreadsheet_export_with_a_byte_order_mark_reads(self) -> None:
        out = self.run_sheet([self.row(self.games[0], 404)], encoding="utf-8-sig")
        self.assertIn("1 to link", out)

    def test_a_hidden_video_is_shown_and_takes_the_games_tournament(self) -> None:
        self.video.hidden = True
        self.video.save()
        self.run_sheet([self.row(self.games[0], 404)], "--write")
        self.video.refresh_from_db()
        self.assertFalse(self.video.hidden)
        self.assertEqual(self.video.tournament_id, self.games[0].tournament_id)

    def test_the_dry_run_names_auto_links_the_next_sync_drops(self) -> None:
        VideoLink.objects.create(
            video=self.video, match=self.games[2], source=VideoLink.Source.AUTO
        )
        out = self.run_sheet([self.row(self.games[0], 404)])
        game = f"match {self.games[2].id} (Stall 7 v No Fly Zone, Mixed Nationals)"
        self.assertIn(f"auto link to {game} goes at the next sync", out)

    def test_the_sync_keeps_what_the_sheet_wrote(self) -> None:
        self.video.actual_start = datetime.datetime(2025, 12, 20, 1, 0, tzinfo=datetime.UTC)
        self.video.actual_end = self.video.actual_start + datetime.timedelta(hours=6)
        self.video.status = Video.Status.COMPLETED
        self.video.save()
        self.run_sheet([self.row(self.games[0], 404), self.row(self.games[1], 5700)], "--write")
        link(
            Video.objects.get(pk=self.video.pk),
            datetime.datetime.combine(datetime.date(2025, 12, 21), datetime.time()),
        )
        director = VideoLink.Source.DIRECTOR
        self.assertEqual(
            self.links(), [(self.games[0].id, director, 404), (self.games[1].id, director, 5700)]
        )

    def test_no_removes_the_link_as_a_directors_remove_does(self) -> None:
        VideoLink.objects.create(
            video=self.video, match=self.games[0], source=VideoLink.Source.AUTO, start_s=0
        )
        self.video.tournament = self.games[0].tournament
        self.video.save()
        out = self.run_sheet([self.row(self.games[0], "", approve="no")], "--write")
        game = f"match {self.games[0].id} (Stall 7 v No Fly Zone, Mixed Nationals)"
        self.assertIn(f"not {game}: auto link removed", out)
        self.assertIn("1 removed", out)
        self.assertEqual(self.links(), [])
        self.assertTrue(VideoRejection.objects.filter(video=self.video, match=self.games[0]))
        self.video.refresh_from_db()
        self.assertIsNone(self.video.tournament_id)

    def test_no_on_an_unlinked_pair_still_keeps_the_sync_off_it(self) -> None:
        out = self.run_sheet([self.row(self.games[1], "", approve="no")], "--write")
        self.assertIn("1 rejected", out)
        self.assertTrue(VideoRejection.objects.filter(video=self.video, match=self.games[1]))

    def test_a_blank_start_is_fine_only_when_not_linking(self) -> None:
        with self.assertRaisesMessage(CommandError, "start must be a whole number"):
            self.run_sheet([self.row(self.games[0], "")])
        out = self.run_sheet([self.row(self.games[0], "", approve="")])
        self.assertIn("1 skipped (not approved)", out)

    def test_no_says_when_it_overrides_a_director(self) -> None:
        VideoLink.objects.create(
            video=self.video, match=self.games[0], source=VideoLink.Source.DIRECTOR
        )
        out = self.run_sheet([self.row(self.games[0], "", approve="no")])
        self.assertIn("director link removed", out)
