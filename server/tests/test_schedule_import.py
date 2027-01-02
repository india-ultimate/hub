"""The schedule upload reads the old CSV and a sheet's own day-by-day grid."""

import datetime
from typing import Any

from django.core.files.uploadedfile import SimpleUploadedFile

from server.core.models import Team
from server.tests.base import ApiBaseTestCase, create_event
from server.tournament.models import Match, Tournament, TournamentField
from server.tournament.schedule_import import read_schedule
from server.tournament.utils import parse_match_time


class ScheduleImportTests(ApiBaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)
        event = create_event("Nationals")
        event.start_date, event.end_date = datetime.date(2027, 1, 8), datetime.date(2027, 1, 10)
        event.save()
        self.tournament = Tournament.objects.create(event=event)
        self.tournament.teams.add(*(Team.objects.create(name=f"Team {i}") for i in range(1, 9)))
        self.tournament.refresh_from_db()
        self.fields = {
            name: TournamentField.objects.create(name=name, tournament=self.tournament)
            for name in ("Field 1", "Field 2")
        }
        self.api("pool", {"name": "A", "sequence_number": 1, "seeding": [1, 2, 3, 4]})
        self.api("pool", {"name": "B", "sequence_number": 2, "seeding": [5, 6, 7, 8]})
        cross_pool = self.api("cross-pool")
        for seed_1, seed_2 in ((5, 8), (1, 4)):
            Match.objects.create(
                tournament=self.tournament,
                cross_pool_id=cross_pool["id"],
                sequence_number=1,
                placeholder_seed_1=seed_1,
                placeholder_seed_2=seed_2,
                name=f"{seed_1} v {seed_2}",
            )
        self.api("bracket", {"name": "1-4", "sequence_number": 1})

    def api(self, path: str, body: dict[str, Any] | None = None) -> Any:
        response = self.client.post(
            f"/api/tournament/{path}/{self.tournament.id}",
            body or {},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def game(self, **lookup: Any) -> Match:
        return Match.objects.get(tournament=self.tournament, **lookup)

    def slots(self, text: str) -> dict[int, tuple[datetime.datetime, int, str]]:
        updates, problems = read_schedule(self.tournament, text)
        self.assertEqual(problems, [])
        return {u["match"].id: (u["time"], u["duration_mins"], u["field"].name) for u in updates}

    def test_the_old_csv_layout_still_reads(self) -> None:
        slots = self.slots(
            "Date,Start Time,End Time,Field 1,Field 2\r\n"
            "08/01/2027,07:00:00,07:45:00,A1 vs A2,\r\n"
            "09/01/2027,15:30:00,16:45:00,,2 v 3\r\n"
        )
        pool = self.game(pool__name="A", placeholder_seed_1=1, placeholder_seed_2=2)
        semi = self.game(bracket__name="1-4", placeholder_seed_1=2, placeholder_seed_2=3)
        self.assertEqual(slots[pool.id], (parse_match_time("2027-01-08T07:00"), 45, "Field 1"))
        self.assertEqual(slots[semi.id], (parse_match_time("2027-01-09T15:30"), 75, "Field 2"))

    def test_a_sheet_grid_maps_days_times_and_fields(self) -> None:
        slots = self.slots(
            ",,,,,Power Ranking Games,,\n"
            ",Day 1 - 8th Jan,,Field 1,Field 2,,Team,Day 1\n"
            ",7:00 am,7:45 am,A1 vs A2,B1 v B2,,Storm,3\n"
            ",,,,,,Flywild,\n"
            ",Day 2 - 9th Jan,,Field 2,Field 1,,Airborne,2\n"
            ",3:30 pm,4:15 pm,2 v 3,,,KRYA,2\n"
        )
        pool_a = self.game(pool__name="A", placeholder_seed_1=1, placeholder_seed_2=2)
        pool_b = self.game(pool__name="B", placeholder_seed_1=5, placeholder_seed_2=6)
        semi = self.game(bracket__name="1-4", placeholder_seed_1=2, placeholder_seed_2=3)
        self.assertEqual(
            slots,
            {
                pool_a.id: (parse_match_time("2027-01-08T07:00"), 45, "Field 1"),
                pool_b.id: (parse_match_time("2027-01-08T07:00"), 45, "Field 2"),
                semi.id: (parse_match_time("2027-01-09T15:30"), 45, "Field 2"),
            },
        )

    def test_noon_and_half_past_midnight(self) -> None:
        slots = self.slots(
            ",Day 1 - 8th Jan,,Field 1\n,12:00 pm,12:45 pm,A1 vs A2\n,12:30 am,1:15 am,A3 vs A4\n"
        )
        noon = self.game(pool__name="A", placeholder_seed_1=1, placeholder_seed_2=2)
        night = self.game(pool__name="A", placeholder_seed_1=3, placeholder_seed_2=4)
        self.assertEqual(slots[noon.id][0], parse_match_time("2027-01-08T12:00"))
        self.assertEqual(slots[night.id][:2], (parse_match_time("2027-01-08T00:30"), 45))

    def test_a_day_after_new_year_takes_the_next_year(self) -> None:
        self.tournament.event.start_date = datetime.date(2026, 12, 31)
        self.tournament.event.end_date = datetime.date(2027, 1, 2)
        self.tournament.event.save()
        slots = self.slots(
            ",Day 1 - 31st Dec,,Field 1\n,7:00 am,7:45 am,A1 vs A2\n"
            ",Day 3 - 2nd Jan,,Field 1\n,7:00 am,7:45 am,A3 vs A4\n"
        )
        first = self.game(pool__name="A", placeholder_seed_1=1, placeholder_seed_2=2)
        last = self.game(pool__name="A", placeholder_seed_1=3, placeholder_seed_2=4)
        self.assertEqual(slots[first.id][0], parse_match_time("2026-12-31T07:00"))
        self.assertEqual(slots[last.id][0], parse_match_time("2027-01-02T07:00"))

    def test_a_seed_pair_only_in_the_cross_pool_is_the_play_in(self) -> None:
        slots = self.slots(",Day 1 - 8th Jan,,Field 1\n,7:00 am,7:45 am,5 v 8\n")
        play_in = self.game(cross_pool__isnull=False, placeholder_seed_1=5)
        self.assertEqual(list(slots), [play_in.id])

    def test_a_seed_pair_in_a_bracket_and_the_cross_pool_is_ambiguous(self) -> None:
        updates, problems = read_schedule(
            self.tournament, ",Day 1 - 8th Jan,,Field 1\n,7:00 am,7:45 am,1 v 4\n"
        )
        self.assertEqual(updates, [])
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("ambiguous", problems[0])
        self.assertIn("CP 1 v 4", problems[0])
        self.assertIn("plain 1 v 4 is then the bracket game", problems[0])
        self.assertEqual(
            len(self.slots(",Day 1 - 8th Jan,,Field 1\n,7:00 am,7:45 am,CP 1 v 4\n")), 1
        )

    def test_every_unknown_game_is_reported_and_nothing_is_read(self) -> None:
        updates, problems = read_schedule(
            self.tournament,
            ",Day 1 - 8th Jan,,Field 1,Field 2\n,7:00 am,7:45 am,RR1,A1 vs A2\n,7:55 am,8:40 am,,3 v 9\n",
        )
        self.assertEqual(updates, [])
        self.assertEqual(len(problems), 2, problems)
        self.assertIn("Row 2, Field 1", problems[0])
        self.assertIn("RR1", problems[0])
        self.assertIn("Row 3, Field 2", problems[1])
        self.assertIn("3 v 9", problems[1])

    def test_a_field_the_tournament_lacks_is_reported(self) -> None:
        _, problems = read_schedule(
            self.tournament, ",Day 1 - 8th Jan,,Field 1,Field 9\n,7:00 am,7:45 am,A1 vs A2,\n"
        )
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("Field 9", problems[0])

    def test_a_game_listed_twice_is_reported(self) -> None:
        _, problems = read_schedule(
            self.tournament,
            ",Day 1 - 8th Jan,,Field 1,Field 2\n,7:00 am,7:45 am,A1 vs A2,A1 v A2\n",
        )
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("twice", problems[0])

    def test_the_upload_lists_every_problem_and_saves_nothing(self) -> None:
        sheet = ",Day 1 - 8th Jan,,Field 1,Field 2\n,7:00 am,7:45 am,RR1,A1 vs A2\n,7:55 am,8:40 am,,3 v 9\n"
        response = self.client.post(
            f"/api/tournament/{self.tournament.id}/update-schedule",
            {"schedule_file": SimpleUploadedFile("s.csv", sheet.encode(), content_type="text/csv")},
        )
        self.assertEqual(response.status_code, 400, response.content)
        message = response.json()["message"]
        self.assertIn("RR1", message)
        self.assertIn("3 v 9", message)
        self.assertFalse(
            Match.objects.filter(tournament=self.tournament, time__isnull=False).exists()
        )

    def test_blank_and_short_rows_are_read_as_empty(self) -> None:
        slots = self.slots(
            ",Day 1 - 8th Jan,,Field 1,Field 2\n\n,7:00 am,7:45 am,A1 vs A2\n\r\n,7:55 am,8:40 am\n"
        )
        self.assertEqual(len(slots), 1)

    def test_a_plain_pair_is_the_bracket_game_when_the_sheet_names_the_play_in(self) -> None:
        slots = self.slots(
            ",Day 1 - 8th Jan,,Field 1,Field 2\n,7:00 am,7:45 am,CP 1 v 4,\n,8:50 am,9:35 am,1 v 4,\n"
        )
        play_in = self.game(cross_pool__isnull=False, placeholder_seed_1=1)
        semi = self.game(bracket__isnull=False, placeholder_seed_1=1, placeholder_seed_2=4)
        self.assertEqual(slots[play_in.id][0], parse_match_time("2027-01-08T07:00"))
        self.assertEqual(slots[semi.id][0], parse_match_time("2027-01-08T08:50"))

    def test_a_field_after_a_blank_header_is_reported(self) -> None:
        _, problems = read_schedule(
            self.tournament,
            ",Day 1 - 8th Jan,,Field 1,,Field 2,,Team\n,7:00 am,7:45 am,A1 vs A2,,B1 v B2,,Storm\n",
        )
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("Field 2", problems[0])
        self.assertIn("blank", problems[0])

    def test_a_grid_pasted_with_tabs_reads(self) -> None:
        slots = self.slots("\tDay 1 - 8th Jan\t\tField 1\n\t7:00 am\t7:45 am\tA1 vs A2\n")
        self.assertEqual(len(slots), 1)

    def test_a_byte_order_mark_is_ignored(self) -> None:
        slots = self.slots(
            "\ufeffDate,Start Time,End Time,Field 1\n08/01/2027,07:00:00,07:45:00,A1 vs A2\n"
        )
        self.assertEqual(len(slots), 1)

    def test_two_games_on_one_field_at_once_are_reported(self) -> None:
        _, problems = read_schedule(
            self.tournament,
            ",Day 1 - 8th Jan,,Field 1,Field 1\n,7:00 am,7:45 am,A1 vs A2,A3 vs A4\n",
        )
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("already has", problems[0])

    def upload(self, sheet: str) -> Any:
        return self.client.post(
            f"/api/tournament/{self.tournament.id}/update-schedule",
            {"schedule_file": SimpleUploadedFile("s.csv", sheet.encode(), content_type="text/csv")},
        )

    def test_uploading_the_sheet_again_with_two_games_swapped_works(self) -> None:
        first = ",Day 1 - 8th Jan,,Field 1\n,7:00 am,7:45 am,A1 vs A2\n,8:00 am,8:45 am,A3 vs A4\n"
        swapped = (
            ",Day 1 - 8th Jan,,Field 1\n,7:00 am,7:45 am,A3 vs A4\n,8:00 am,8:45 am,A1 vs A2\n"
        )
        self.assertEqual(self.upload(first).status_code, 200)
        response = self.upload(swapped)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(
            self.game(pool__name="A", placeholder_seed_1=3, placeholder_seed_2=4).time,
            parse_match_time("2027-01-08T07:00"),
        )

    def test_a_slot_held_by_a_game_not_in_the_sheet_is_reported(self) -> None:
        self.assertEqual(
            self.upload(",Day 1 - 8th Jan,,Field 1\n,7:00 am,7:45 am,A1 vs A2\n").status_code, 200
        )
        response = self.upload(",Day 1 - 8th Jan,,Field 1\n,7:00 am,7:45 am,A3 vs A4\n")
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn("A1 vs A2", response.json()["message"])

    def test_a_day_row_that_names_no_field_is_reported(self) -> None:
        _, problems = read_schedule(
            self.tournament,
            ",Day 1 - 8th Jan,,Field 1\n,7:00 am,7:45 am,A1 vs A2\n"
            ",Day 2 - 9th Jan,,,\n,7:00 am,7:45 am,A3 vs A4\n",
        )
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("Row 3", problems[0])

    def test_a_game_under_a_missing_field_name_is_reported(self) -> None:
        _, problems = read_schedule(
            self.tournament,
            ",Day 1 - 8th Jan,,Field 1,\n,7:00 am,7:45 am,A1 vs A2,A3 vs A4\n",
        )
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("A3 vs A4", problems[0])

    def test_a_tab_paste_whose_first_line_has_a_comma_reads(self) -> None:
        slots = self.slots(
            "\t\t\t\tPower Ranking Games, Chennai\n"
            "\tDay 1 - 8th Jan, Fri\t\tField 1\n\t7:00 am\t7:45 am\tA1 vs A2\n"
        )
        self.assertEqual(len(slots), 1)

    def test_a_tab_paste_whose_first_line_lost_its_tabs_reads(self) -> None:
        slots = self.slots(
            "Power Ranking Games\n\tDay 1 - 8th Jan\t\tField 1\n\t7:00 am\t7:45 am\tA1 vs A2\n"
        )
        self.assertEqual(len(slots), 1)

    def test_a_paste_that_starts_at_the_day_column_reads(self) -> None:
        slots = self.slots("Day 1 - 8th Jan\t\tField 1\n7:00 am\t7:45 am\tA1 vs A2\n")
        self.assertEqual(len(slots), 1)

    def test_a_sheet_with_no_games_is_a_problem(self) -> None:
        _, problems = read_schedule(
            self.tournament, ",Day 1 - 8th Jan,,Field 1\n,7:00 am,7:45 am,\n"
        )
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("No games", problems[0])

    def test_a_csv_header_with_spaces_reads(self) -> None:
        slots = self.slots(
            "Date, Start Time, End Time, Field 1\n08/01/2027, 07:00:00, 07:45:00, A1 vs A2\n"
        )
        self.assertEqual(len(slots), 1)

    def test_a_blank_line_before_the_csv_header_is_skipped(self) -> None:
        slots = self.slots(
            "\nDate,Start Time,End Time,Field 1\n08/01/2027,07:00:00,07:45:00,A1 vs A2\n"
        )
        self.assertEqual(len(slots), 1)

    def test_a_side_note_naming_the_play_in_does_not_settle_a_plain_pair(self) -> None:
        _, problems = read_schedule(
            self.tournament,
            ",Day 1 - 8th Jan,,Field 1,,Notes\n,7:00 am,7:45 am,1 v 4,,CP 1 v 4 winner to semis\n",
        )
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("ambiguous", problems[0])

    def test_a_side_note_naming_a_day_is_left_alone(self) -> None:
        slots = self.slots(
            ",Day 1 - 8th Jan,,Field 1,Field 2,,Notes\n"
            ",7:00 am,7:45 am,A1 vs A2,B1 v B2,,Day 2 - 9th Jan starts 7am\n"
            ",8:00 am,8:45 am,A3 vs A4,,,\n"
        )
        self.assertEqual(len(slots), 3)

    def test_a_title_naming_the_days_is_left_alone(self) -> None:
        slots = self.slots(
            "Day 1 - 8th Jan to Day 3 - 10th Jan\n,Day 1 - 8th Jan,,Field 1\n,7:00 am,7:45 am,A1 vs A2\n"
        )
        self.assertEqual(len(slots), 1)

    def test_a_tab_paste_with_a_long_comma_note_reads(self) -> None:
        slots = self.slots(
            "\tDay 1 - 8th Jan\t\tField 1\t\tNotes\n"
            "\t7:00 am\t7:45 am\tA1 vs A2\t\tBring: water, sunscreen, hats, cones, discs,"
            " bibs, tape, first aid, chairs, tents, ice\n"
        )
        self.assertEqual(len(slots), 1)

    def test_a_comma_csv_with_tabs_in_a_quoted_note_reads(self) -> None:
        slots = self.slots(
            ',Day 1 - 8th Jan,,Field 1,,Notes\n,7:00 am,7:45 am,A1 vs A2,,"a\tb\tc\td"\n'
        )
        self.assertEqual(len(slots), 1)

    def test_an_empty_sheet_row_before_the_csv_header_is_skipped(self) -> None:
        slots = self.slots(
            ",,,,\nDate,Start Time,End Time,Field 1,Field 2\n08/01/2027,07:00:00,07:45:00,A1 vs A2,\n"
        )
        self.assertEqual(len(slots), 1)

    def test_a_game_further_right_than_the_blank_column_is_reported(self) -> None:
        _, problems = read_schedule(
            self.tournament, ",Day 1 - 8th Jan,,Field 1\n,7:00 am,7:45 am,A1 vs A2,,A3 vs A4\n"
        )
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("A3 vs A4", problems[0])

    def test_old_mac_line_endings_read(self) -> None:
        slots = self.slots(",Day 1 - 8th Jan,,Field 1\r,7:00 am,7:45 am,A1 vs A2\r")
        self.assertEqual(len(slots), 1)

    def test_day_labels_with_a_weekday_or_year_read(self) -> None:
        for label in (
            "Day 1 - 8th Jan (Fri)",
            "Day 1 - 8th Jan 2027",
            "Day 1 - 8th Jan - Fri",
            "Day 1 - 8th Jan.",
            "Day 1 - 8 Jan Pool play",
        ):
            slots = self.slots(f",{label},,Field 1\n,7:00 am,7:45 am,A1 vs A2\n")
            self.assertEqual(len(slots), 1, label)

    def test_a_weekday_before_the_day_label_reads(self) -> None:
        slots = self.slots("Fri,Day 1 - 8th Jan,,Field 1\n,7:00 am,7:45 am,A1 vs A2\n")
        self.assertEqual(len(slots), 1)

    def test_a_side_list_of_the_same_games_is_left_alone(self) -> None:
        slots = self.slots(
            ",Day 1 - 8th Jan,,Field 1,Field 2,,Pool A games\n"
            ",7:00 am,7:45 am,A1 vs A2,B1 v B2,,A1 vs A2\n"
        )
        self.assertEqual(len(slots), 2)

    def test_a_note_holding_only_a_day_label_is_left_alone(self) -> None:
        slots = self.slots(
            ",Day 1 - 8th Jan,,Field 1\n,7:00 am,7:45 am,A1 vs A2\n,,,,,,Day 2 - 9th Jan\n"
        )
        self.assertEqual(len(slots), 1)

    def test_a_field_name_over_the_end_times_is_reported(self) -> None:
        _, problems = read_schedule(
            self.tournament, ",Day 1 - 8th Jan,Field 1,Field 2\n,7:00 am,7:45 am,A1 vs A2\n"
        )
        self.assertTrue(any("Field 1" in p and "end" in p for p in problems), problems)

    def test_a_comma_file_starting_at_the_day_column_reads(self) -> None:
        slots = self.slots("Day 1 - 8th Jan,,Field 1\n7:00 am,7:45 am,A1 vs A2\n")
        self.assertEqual(len(slots), 1)

    def test_games_above_the_first_day_row_are_reported(self) -> None:
        # "Jan 8" is the wrong way round, so day 1 is not a day row: its games
        # would otherwise vanish while day 2 saves.
        _, problems = read_schedule(
            self.tournament,
            ",Day 1 - Jan 8,,Field 1,Field 2\n,7:00 am,7:45 am,A1 vs A2,B1 v B2\n"
            ",Day 2 - 9th Jan,,Field 1,Field 2\n,7:55 am,8:40 am,A3 vs A4,\n",
        )
        self.assertEqual(len(problems), 2, problems)
        self.assertIn('Row 2: "A1 vs A2" comes before the first day row', problems[0])
        self.assertIn('"B1 v B2"', problems[1])

    def test_a_title_row_naming_a_game_above_the_grid_is_not_reported(self) -> None:
        slots = self.slots(
            "Pool games: A1 vs A2\n,Day 1 - 8th Jan,,Field 1\n,7:00 am,7:45 am,A1 vs A2\n"
        )
        self.assertEqual(len(slots), 1)

    def test_an_ambiguous_game_in_a_column_with_no_field_is_reported(self) -> None:
        _, problems = read_schedule(
            self.tournament,
            ",Day 1 - 8th Jan,,Field 1,Field 2,\n,7:00 am,7:45 am,A1 vs A2,B1 v B2,1 v 4\n",
        )
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("ambiguous", problems[0])

    def test_a_title_that_reads_like_a_day_says_how_to_fix_it(self) -> None:
        _, problems = read_schedule(
            self.tournament,
            "Schedule,Day 1 - 8th Jan: pools\n,Day 1 - 8th Jan,,Field 1\n,7:00 am,7:45 am,A1 vs A2\n",
        )
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("Row 1", problems[0])
        self.assertIn("title or a note", problems[0])

    def test_no_schedule_message_says_where_the_field_names_go(self) -> None:
        _, problems = read_schedule(self.tournament, "hello\nworld\n")
        self.assertIn("after an empty cell", problems[-1])

    def test_a_sheet_with_no_day_row_gets_one_problem(self) -> None:
        _, problems = read_schedule(
            self.tournament,
            "Nationals schedule\nDate,Start Time,End Time,Field 1,Field 2\n"
            "08/01/2027,07:00:00,07:45:00,A1 vs A2,B1 v B2\n",
        )
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("No schedule found", problems[0])

    def test_a_legend_above_the_grid_is_left_alone(self) -> None:
        slots = self.slots("Finals,2 v 3\n,Day 1 - 8th Jan,,Field 1\n,7:00 am,7:45 am,A1 vs A2\n")
        self.assertEqual(len(slots), 1)

    def test_a_title_game_is_not_blamed_for_a_bad_time_below(self) -> None:
        _, problems = read_schedule(
            self.tournament, "A1 vs A2\n,Day 1 - 8th Jan,,Field 1\n,7am,7:45 am,A1 vs A2\n"
        )
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("start time", problems[0])

    def test_an_ambiguous_pair_is_reported_once(self) -> None:
        _, problems = read_schedule(
            self.tournament, ",Day 1 - 8th Jan,,Field 1,,\n,7:00 am,7:45 am,1 v 4,,1 v 4\n"
        )
        self.assertEqual(len(problems), 1, problems)

    def test_an_ambiguous_note_says_where_it_is(self) -> None:
        _, problems = read_schedule(
            self.tournament, ",Day 1 - 8th Jan,,Field 1,,\n,7:00 am,7:45 am,A1 vs A2,,1 v 4\n"
        )
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("no field name", problems[0])
        self.assertIn("ambiguous", problems[0])

    def test_early_rows_with_a_column_before_the_time_are_reported(self) -> None:
        day_2 = ",Day 2 - 9th Jan,,Field 1\n,7:55 am,8:40 am,A3 vs A4\n"
        for first in ("Fri", "1", "08/01/2027"):
            with self.subTest(first):
                _, problems = read_schedule(
                    self.tournament, f"{first},7:00 am,7:45 am,A1 vs A2\n{day_2}"
                )
                self.assertEqual(len(problems), 1, problems)
                self.assertIn("comes before the first day row", problems[0])

    def test_an_early_row_with_a_loose_time_is_reported(self) -> None:
        _, problems = read_schedule(
            self.tournament,
            ",7am,,A1 vs A2\n,Day 2 - 9th Jan,,Field 1\n,7:55 am,8:40 am,A3 vs A4\n",
        )
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("A1 vs A2", problems[0])

    def test_an_ambiguous_pair_written_two_ways_is_reported_once(self) -> None:
        _, problems = read_schedule(
            self.tournament, ",Day 1 - 8th Jan,,Field 1,,\n,7:00 am,7:45 am,1 v 4,,1 vs 4\n"
        )
        self.assertEqual(len(problems), 1, problems)

    def test_each_ambiguous_note_row_is_named(self) -> None:
        _, problems = read_schedule(
            self.tournament,
            ",Day 1 - 8th Jan,,Field 1,,\n,7:00 am,7:45 am,A1 vs A2,,1 v 4\n"
            ",7:55 am,8:40 am,A3 vs A4,,1 v 4\n",
        )
        self.assertEqual([p[:5] for p in problems], ["Row 2", "Row 3"], problems)

    def test_times_with_no_day_row_get_one_problem(self) -> None:
        _, problems = read_schedule(
            self.tournament, "Start,End,Field 1\n7:00 am,7:45 am,A1 vs A2\n"
        )
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("No schedule found", problems[0])

    def test_many_games_above_the_first_day_row_are_one_problem(self) -> None:
        rows = "".join(
            f",{7 + i}:00 am,{7 + i}:45 am,{game}\n"
            for i, game in enumerate(["A1 vs A2", "A3 vs A4", "B1 v B2", "B3 v B4"])
        )
        _, problems = read_schedule(
            self.tournament, f"{rows},Day 2 - 9th Jan,,Field 1\n,7:55 am,8:40 am,A1 vs A3\n"
        )
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("4 games come before the first day row", problems[0])
        self.assertIn("rows 1 to 4", problems[0])

    def test_many_early_games_on_one_row_name_that_row(self) -> None:
        _, problems = read_schedule(
            self.tournament,
            ",7:00 am,7:45 am,A1 vs A2,A3 vs A4,B1 v B2,B3 v B4\n"
            ",Day 2 - 9th Jan,,Field 1\n,7:55 am,8:40 am,A1 vs A3\n",
        )
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("4 games come before the first day row (row 1)", problems[0])

    def test_the_same_left_out_game_twice_on_a_row_is_one_problem(self) -> None:
        for sheet in (
            (
                ",7:00 am,7:45 am,A1 vs A2,,A1 v A2\n,Day 2 - 9th Jan,,Field 1\n"
                ",7:55 am,8:40 am,A3 vs A4\n"
            ),
            ",Day 1 - 8th Jan,,Field 1\n,7:00 am,7:45 am,A3 vs A4,B1 v B2,B1 vs B2\n",
        ):
            with self.subTest(sheet):
                _, problems = read_schedule(self.tournament, sheet)
                self.assertEqual(len(problems), 1, problems)

    def test_left_out_games_are_listed_in_row_order(self) -> None:
        _, problems = read_schedule(
            self.tournament,
            ",7:00 am,7:45 am,A1 vs A2\n,Day 2 - 9th Jan,,Field 1\n"
            ",7:55 am,8:40 am,A3 vs A4,B1 v B2\n",
        )
        self.assertEqual(len(problems), 2, problems)
        self.assertIn("A1 vs A2", problems[0])
        self.assertIn("B1 v B2", problems[1])

    def test_the_early_summary_keeps_its_place_before_a_later_ambiguous_row(self) -> None:
        rows = "".join(
            f",{7 + i}:00 am,{7 + i}:45 am,{game}\n"
            for i, game in enumerate(["A1 vs A2", "A3 vs A4", "B1 v B2", "B3 v B4", "1 v 4"])
        )
        _, problems = read_schedule(
            self.tournament, f"{rows},Day 2 - 9th Jan,,Field 1\n,7:55 am,8:40 am,A1 vs A3\n"
        )
        self.assertEqual(len(problems), 2, problems)
        self.assertIn("4 games come before the first day row (rows 1 to 4)", problems[0])
        self.assertIn('Row 5: "1 v 4"', problems[1])

    def test_an_ambiguous_row_above_the_early_summary_stays_first(self) -> None:
        rows = "".join(
            f",{8 + i}:00 am,{8 + i}:45 am,{game}\n"
            for i, game in enumerate(["A1 vs A2", "A3 vs A4", "B1 v B2", "B3 v B4"])
        )
        _, problems = read_schedule(
            self.tournament,
            f",7:00 am,7:45 am,1 v 4\n{rows},Day 2 - 9th Jan,,Field 1\n"
            ",7:55 am,8:40 am,A1 vs A3\n",
        )
        self.assertEqual(len(problems), 2, problems)
        self.assertIn('Row 1: "1 v 4"', problems[0])
        self.assertIn("4 games come before the first day row (rows 2 to 5)", problems[1])

    def test_a_day_row_can_start_with_its_date(self) -> None:
        slots = self.slots("08/01/2027,Day 1 - 8th Jan,,Field 1\n,7:00 am,7:45 am,A1 vs A2\n")
        self.assertEqual(len(slots), 1)

    def test_one_ambiguous_pair_twice_on_a_note_row_is_one_problem(self) -> None:
        _, problems = read_schedule(
            self.tournament,
            ",Day 1 - 8th Jan,,Field 1,,\n,7:00 am,7:45 am,A1 vs A2,,1 v 4,1 vs 4\n",
        )
        self.assertEqual(len(problems), 1, problems)
