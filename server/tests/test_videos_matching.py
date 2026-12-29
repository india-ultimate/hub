from datetime import datetime, timedelta

from django.test import SimpleTestCase

from server.videos.matching import (
    Slot,
    best_tournaments,
    candidates,
    field_games,
    field_number,
    pick,
    teams_in_title,
)

DAY = datetime(2026, 12, 4)  # noqa: DTZ001 naive IST on purpose


def at(hhmm: str) -> datetime:
    h, m = hhmm.split(":")
    return DAY + timedelta(hours=int(h), minutes=int(m))


def slot(mid: int, field: str, hhmm: str, t1: str, t2: str, tid: int = 98, event: str = "") -> Slot:
    return Slot(mid, tid, at(hhmm), 75, field, t1, t2, event)


# One weekend in October 2025: three regionals, each with a Field 1.
WEST, SOUTH_WEST, SOUTH_EAST = "West Regionals", "South West Regionals", "South East Regionals"
REGIONALS = [
    slot(2166, "Field 1", "09:00", "Night Crawlers", "Razor Blades", 63, WEST),
    slot(2170, "Field 1", "10:30", "catchers", "Storm Chasers", 63, WEST),
    slot(2168, "Field 1", "12:00", "Disc Positive", "Ghosts Ultimate Club", 63, WEST),
    slot(2151, "Field 1", "13:30", "catchers", "FLAME University", 63, WEST),
    slot(2149, "Field 1", "15:00", "Flying Spirits", "Disc Positive", 63, WEST),
    slot(2178, "Field 1", "09:00", "Learning to Fly", "Hammer That Zone", 64, SOUTH_WEST),
    slot(2184, "Field 1", "10:30", "Disc - O - Deewane", "Ultimate Noobs", 64, SOUTH_WEST),
    slot(2176, "Field 1", "12:00", "Sloppy Discs", "Senzu Squad", 64, SOUTH_WEST),
    slot(2183, "Field 1", "13:30", "Disc - O - Deewane", "Cleared For TakeOff", 64, SOUTH_WEST),
    slot(2177, "Field 1", "15:00", "Learning to Fly", "SlipdIISc", 64, SOUTH_WEST),
    slot(2136, "Field 1", "09:15", "Puyal", "Auroville", 65, SOUTH_EAST),
    slot(2135, "Field 1", "11:30", "Stall7", "Auroville", 65, SOUTH_EAST),
]


R1 = [
    slot(1, "Field 1", "07:40", "Phoenix", "Goosebumps"),
    slot(2, "Field 5", "07:40", "Vipers", "Kudla Kai"),
]


class MatchingTests(SimpleTestCase):
    def test_field_number(self) -> None:
        for text, expected in [
            ("Field 1 | National Open Championship | Finals", 1),
            ("Pitch 2: Delhi NCR VS Kerala", 2),
            ("Court 3", 3),
            ("FIELD:12", 12),
            ("IUBN TEST", None),
        ]:
            with self.subTest(text):
                self.assertEqual(field_number(text), expected)

    def test_teams_in_title(self) -> None:
        for title, names, expected in [
            (
                "Field 1 | National Opens Championship | Airborne vs Airbenders",
                ["Airborne", "Airbenders One", "Flywild"],
                {"Airborne", "Airbenders One"},
            ),
            (
                "Field 5 | National Open Championship | HILL CHALLENGERS vs GHOST ULTIMATE",
                ["Hills challengers", "Ghosts Ultimate Club"],
                {"Hills challengers", "Ghosts Ultimate Club"},
            ),
            # near misses must not count
            (
                "Field 1 | National Opens Championship | Airborne vs Flywild",
                ["Airbenders One", "Airborne", "Flywild"],
                {"Airborne", "Flywild"},
            ),
            ("Stall7 NXG vs Phoenix", ["Vipers", "Phoenix"], {"Phoenix"}),
            ("Field 1 | Finals", ["Ultimate Club", "The Team"], set()),
        ]:
            with self.subTest(title):
                self.assertEqual(teams_in_title(title, names), expected)

    def test_live_by_field_and_time(self) -> None:
        title = "National Open Championship | Field 1 | Game 1 | Phoenix vs Goosebumps"
        self.assertEqual(candidates(title, at("07:38"), True, R1), [1])
        self.assertEqual(candidates(title, at("07:57"), True, R1), [1])
        self.assertEqual(candidates(title, at("09:00"), True, R1), [])

    def test_title_without_teams(self) -> None:
        s = [slot(1, "Field 1", "07:45", "Phoenix", "Goosebumps")]
        title = "Field 1 | National Open Championship | Semi Finals"
        self.assertEqual(candidates(title, at("07:55"), True, s), [1])

    def test_title_teams_veto(self) -> None:
        later = slot(2, "Field 5", "09:00", "Vipers", "Kudla Kai")
        title = "Field 1 | Vipers vs Kudla Kai"
        self.assertEqual(candidates(title, at("07:40"), True, [R1[0], later]), [])

    def test_slot_without_teams_waits(self) -> None:
        s = [slot(1, "Field 1", "07:40", "Phoenix", "")]
        self.assertEqual(candidates("Field 1 | Finals", at("07:40"), True, s), [])

    def test_concurrent_tournaments(self) -> None:
        s = [
            slot(1, "Field 1", "13:30", "Alpha", "Bravo", tid=98),
            slot(2, "Field 1", "15:00", "Charlie", "Delta", tid=99),
        ]
        self.assertEqual(candidates("Field 1 | Game", at("13:33"), True, s), [1])

    def test_upload_by_names(self) -> None:
        title = "Airborne vs. Flywild | Finals | 2024 Beach Nationals | Oct 20, Day 3"
        s = [
            slot(1, "Field 1", "10:00", "Airborne", "Flywild"),
            slot(2, "Field 2", "10:00", "Other", "Another"),
        ]
        self.assertEqual(candidates(title, None, False, s), [1])
        s.append(slot(3, "Field 3", "12:00", "Airborne", "Flywild", tid=99))
        self.assertEqual(candidates(title, None, False, s), [1, 3])

    def test_short_names_need_whole_tokens(self) -> None:
        for title, names, expected in [
            ("Setting goals", ["Goa"], set()),
            ("Chakraa vs. Sultans of Swing", ["Av Ultimate", "Chakraa"], {"Chakraa"}),
            ("FINAL MATCH FLYING SPIRITS VS STORM CHASERS", ["ATC"], set()),
            (
                "Field 1 | Game 1 | Air benders one vs ATC",
                ["ATC", "Air benders one"],
                {"ATC", "Air benders one"},
            ),
        ]:
            with self.subTest(title):
                self.assertEqual(teams_in_title(title, names), expected)

    def test_extra_fuzzy_name_does_not_veto(self) -> None:
        s = [
            slot(1, "Field 5", "10:00", "KiduCatchis", "Razor Blades"),
            slot(2, "Field 6", "10:00", "KoCatchis", "Kudla Kai"),
        ]
        title = "Field 5 | National Open Championship | KiduCatchis vs Razor Blades | GAME 4"
        self.assertEqual(candidates(title, at("10:00"), True, s), [1])

    def test_single_foreign_name_vetoes(self) -> None:
        s = [
            slot(1, "Field 5", "10:00", "KiduCatchis", "Razor Blades"),
            slot(2, "Field 6", "10:00", "Phoenix", "Vipers"),
        ]
        self.assertEqual(candidates("Field 5 | Phoenix", at("10:00"), True, s), [])

    def test_window_edges(self) -> None:
        s = [slot(1, "Field 1", "10:00", "Alpha", "Bravo")]  # 75 min
        for hhmm, expected in [("09:30", [1]), ("09:29", []), ("11:00", [1]), ("11:01", [])]:
            with self.subTest(hhmm):
                self.assertEqual(candidates("Field 1", at(hhmm), True, s), expected)

    def test_overlapping_slots_on_one_field(self) -> None:
        s = [
            slot(1, "Field 1", "10:00", "Alpha", "Bravo"),
            slot(2, "Field 1", "10:30", "Charlie", "Delta"),
        ]
        self.assertEqual(candidates("Field 1", at("10:20"), True, s), [1, 2])

    def test_fuzzy_names_do_not_link_uploads(self) -> None:
        s = [
            slot(1, "Field 1", "10:00", "Airborne", "Stallahans"),
            slot(2, "Field 2", "10:00", "Av Ultimate", "Chakraa"),
            slot(3, "Field 3", "10:00", "catchers", "Storm Chasers"),
            slot(4, "Field 4", "10:00", "Jumbish Burn", "Jumbish Sky"),
        ]
        for title in [
            "Airborne vs. Callahans",
            "Chakraa vs. Sultans of Swing",
            "Storm Chasers vs KoCatchis",
            "The Jumbish Story",
        ]:
            with self.subTest(title):
                self.assertEqual(candidates(title, None, False, s), [])

    def test_boilerplate_fuzzy_hit_does_not_veto(self) -> None:
        for title, other in [
            ("Field 1 | National Women's Championship | Finals", ("TIKS - Womens", "Vipers")),
            (
                "Field 1 | Wheelchair Ultimate National Championship | Semi Finals",
                ("National Para Wheelchair Team", "Vipers"),
            ),
        ]:
            with self.subTest(title):
                s = [
                    slot(1, "Field 1", "10:00", "Alpha", "Bravo"),
                    slot(2, "Field 2", "10:00", *other),
                ]
                self.assertEqual(candidates(title, at("10:00"), True, s), [1])

    def test_division_suffixes_and_squad_letters(self) -> None:
        opens = [
            slot(1, "", "10:00", "Tamil Nadu A", "Tamil Nadu B"),
            slot(2, "", "11:00", "Karnataka", "Karnataka B"),
            slot(3, "", "12:00", "Maharashtra", "Kerala Opens"),
            slot(4, "", "13:00", "Tamil Nadu B", "Kerala Opens"),
        ]
        womens = [
            slot(11, "", "10:00", "Tamil Nadu", "Kerala (Women)", tid=51),
            slot(12, "", "11:00", "Tamil Nadu", "Karnataka Women B", tid=51),
            slot(13, "", "12:00", "Tamil Nadu", "Karnataka", tid=51),
        ]
        for title, s, expected in [
            (
                "BHARATH TROPHY 2025 || (OPEN) || FINALS || TAMILNADU-O (A) vs TAMILNADU-O (B)",
                opens,
                [1],
            ),
            ("BHARATH TROPHY 2025 || (OPEN) || - KARNATAKA (A) vs KARNATAKA (B)", opens, [2]),
            ("BHARATH TROPHY 2025 || (OPEN) ||- TAMILNADU (B) vs KERALA", opens, [4]),
            ("BHARATH TROPHY 2025 || (WOMENS) || - TAMILNADU vs KERALA", womens, [11]),
            ("BHARATH TROPHY 2025 || (WOMENS) || - TAMILNADU vs KARNATAKA (B)", womens, [12]),
            (
                "BHARATH TROPHY 2025 || (WOMENS) || FINALS || TAMILNADU-W vs KARNATAKA-W (A)",
                womens,
                [13],
            ),
            # Both divisions in the window and no division word: too unsure to link.
            (
                "BHARATH TROPHY 2025 || TAMILNADU vs KERALA",
                [*opens, slot(14, "", "9:00", "Tamil Nadu", "Kerala Opens"), *womens],
                [],
            ),
        ]:
            with self.subTest(title):
                self.assertEqual(candidates(title, None, False, s), expected)

    def test_best_tournaments_by_title_words(self) -> None:
        bharat = {
            55: ("Bharat Trophy 2025 (Open)", "OPN"),
            51: ("Bharat Trophy 2025 (Women\u2019s)", "WMN"),
            54: ("Parava '25", "MXD"),
        }
        nationals = {67: ("Elite Nationals", "MXD"), 68: ("Challenger Nationals", "MXD")}
        regionals = {
            30: ("South Regionals", "MXD"),
            31: ("West Regionals", "MXD"),
            32: ("North Regionals", "MXD"),
        }
        nocs = {98: ("NOCS 2026-27 Nationals", "OPN"), 99: ("NWCS 2026-27 Nationals", "WMN")}
        for title, events, expected in [
            (
                "BHARATH TROPHY 2025 || (WOMENS) || FINALS || TAMILNADU-W vs KARNATAKA-W (A)",
                bharat,
                [51],
            ),
            (
                "BHARATH TROPHY 2025 || (OPEN) || SEMI-FINALS || TAMILNADU-O (A) vs KARNATAKA-O (B)",
                bharat,
                [55],
            ),
            ("BHARATH TROPHY 2025 || DAY 2 Finals", bharat, [55, 51]),
            ("Elite Nationals Semis 2 - Flywild vs Airbenders", nationals, [67]),
            ("Challenger Nationals Finals", nationals, [68]),
            ("Day 2 | Vipers vs L2F | India Ultimate Mixed Nationals", nationals, [67, 68]),
            (
                "West Regionals | Final - Flying Spirits Vs Jumbish Ultimate Frisbee",
                regionals,
                [31],
            ),
            (
                "|| National OPEN &  WOMEN`S  CHAMPIONSHIP 2026 - 27 || PRESENTATION CEREMONY ||",
                nocs,
                [98, 99],
            ),
            ("Field 1 | Game", nationals, [67, 68]),
        ]:
            with self.subTest(title):
                self.assertEqual(best_tournaments(title, events), expected)

    def test_full_names_win_when_stripped_names_find_too_many(self) -> None:
        s = [
            slot(1, "", "10:00", "Kerala Opens", "Karnataka Opens", tid=55),
            slot(2, "", "11:00", "Kerala", "Karnataka", tid=51),
            slot(3, "", "12:00", "Goa Opens", "Kerala Opens", tid=55),
            slot(4, "", "13:00", "Goa", "Kerala", tid=51),
        ]
        for title, expected in [
            ("Kerala Opens vs Karnataka Opens", [1]),
            ("Goa vs Kerala", [4]),
            ("Goa Opens vs Kerala Opens", [3]),
        ]:
            with self.subTest(title):
                self.assertEqual(candidates(title, None, False, s), expected)

    def test_team_names_do_not_pick_the_tournament(self) -> None:
        events = {1: ("Bengaluru Open", "MXD"), 2: ("Chennai Mixed League", "MXD")}
        title = "Chennai Heat vs Hyderabad Hawks"
        self.assertEqual(
            best_tournaments(title, events, {"Chennai Heat", "Hyderabad Hawks"}), [1, 2]
        )
        s = [
            slot(10, "", "10:00", "Chennai Heat", "Hyderabad Hawks", tid=1),
            slot(20, "", "10:00", "Chennai Rockets", "Kochi Kites", tid=2),
        ]
        self.assertEqual(pick(title, None, False, events, s, set()), (10, 1, False))
        # Only the teams the title names drop out: West Coast Rascals plays, but
        # this title's "West" still means West Regionals.
        regionals = {30: ("South Regionals", "MXD"), 31: ("West Regionals", "MXD")}
        s = [slot(1, "", "10:00", "West Coast Rascals", "Jumbish Burn", tid=31)]
        self.assertEqual(
            pick("West Regionals | Presentation", None, False, regionals, s, set()),
            (None, 31, False),
        )

    def test_pick_falls_back_to_every_tournament(self) -> None:
        # The title's words point at the Women's tournament, but the match is the Open's.
        events = {55: ("Bharat Trophy (Open)", "OPN"), 51: ("Bharat Trophy (Women's)", "WMN")}
        s = [slot(1, "", "10:00", "Phoenix", "Hawks", tid=55)]
        self.assertEqual(
            pick("Women's day: Phoenix vs Hawks", None, False, events, s, set()), (1, 55, False)
        )
        self.assertEqual(
            pick("Women's presentation", None, False, events, s, set()), (None, 51, False)
        )
        self.assertEqual(pick("Phoenix vs Hawks", None, False, events, s, {1}), (None, None, False))

    def test_field_stream_links_every_game_on_its_field(self) -> None:
        # Like West Regionals Field 1: a 6 h stream from 08:57, games every 90 min.
        times = ["09:00", "10:30", "12:00", "13:30", "14:45"]
        s = [slot(10 + i, "Field 1", t, f"A{i}", f"B{i}") for i, t in enumerate(times)]
        s += [slot(20 + i, "Field 2", t, f"C{i}", f"D{i}") for i, t in enumerate(times)]
        title = "LIVE: Day 1 Pools | IU West Regionals 2025 - Pune | Field 1"
        self.assertEqual(
            field_games(title, at("08:57"), at("14:57"), s),
            [(10, 180), (11, 5580), (12, 10980), (13, 16380), (14, 20880)],
        )

    def test_field_stream_window_edges(self) -> None:
        s = [
            slot(1, "Field 1", "08:26", "Alpha", "Bravo"),  # 31 min before the stream
            slot(2, "Field 1", "08:27", "Charlie", "Delta"),  # under way: opens at 0
            slot(3, "Field 1", "14:42", "Echo", "Foxtrot"),  # 10 min before the end
            slot(4, "Field 1", "14:43", "Golf", "Hotel"),  # cut off by the end
        ]
        self.assertEqual(field_games("Field 1", at("08:57"), at("14:52"), s), [(2, 0), (3, 20700)])

    def test_field_stream_needs_a_field(self) -> None:
        s = [slot(1, "Field 1", "09:00", "Alpha", "Bravo")]
        self.assertEqual(field_games("Day 1 Pools", at("08:57"), at("14:57"), s), [])

    def test_field_stream_of_one_weekends_regionals_picks_the_named_event(self) -> None:
        start = at("08:57") + timedelta(seconds=13)  # Qgcq92Ug1KE, 26920 s long
        end = start + timedelta(seconds=26920)
        for title, expected in [
            (
                (
                    "LIVE: Day 1 Pools | IU West Regionals 2025 - Pune | Field 1 | "
                    "Hosted by Disc Positive"
                ),
                [(2166, 167), (2170, 5567), (2168, 10967), (2151, 16367), (2149, 21767)],
            ),
            (
                "LIVE: Day 1 Pools | IU South West Regionals 2025 - Bengaluru | Field 1",
                [(2178, 167), (2184, 5567), (2176, 10967), (2183, 16367), (2177, 21767)],
            ),
            (
                "LIVE: Day 1 | South East Regionals 2025 - Chennai | Field 1",
                [(2136, 1067), (2135, 9167)],
            ),
            ("LIVE: Day 1 Pools | Regionals 2025 | Field 1", []),
        ]:
            with self.subTest(title):
                self.assertEqual(field_games(title, start, end, REGIONALS), expected)

    def test_field_stream_naming_two_events_equally_is_not_linked_by_field(self) -> None:
        s = [
            slot(1, "Field 1", "09:00", "Alpha", "Bravo", 98, "Nationals"),
            slot(2, "Field 1", "10:30", "Charlie", "Delta", 99, "Nationals"),
        ]
        self.assertEqual(field_games("Nationals | Field 1", at("08:57"), at("14:57"), s), [])

    def test_field_stream_naming_an_event_without_field_games_is_not_linked(self) -> None:
        start = at("08:57")
        west = [s for s in REGIONALS if s.event == WEST]
        for event, title in [
            (SOUTH_WEST, "LIVE: Day 1 Pools | IU South West Regionals 2025 - Bengaluru | Field 1"),
            ("Northwest Regionals", "LIVE: Day 1 | IU Northwest Regionals 2025 | Field 1"),
        ]:
            with self.subTest(event):
                # Its schedule names its pitches "Ground A", so no Field 1 game is its own.
                s = [*west, slot(1, "Ground A", "09:00", "Alpha", "Bravo", 64, event)]
                self.assertEqual(field_games(title, start, at("16:25"), s), [])

    def test_live_field_stream_of_one_weekends_regionals(self) -> None:
        start = at("08:57") + timedelta(seconds=13)
        title = (
            "LIVE: Day 1 Pools | IU West Regionals 2025 - Pune | Field 1 | Hosted by Disc Positive"
        )
        self.assertEqual(candidates(title, start, True, REGIONALS), [2166])

    def test_field_stream_title_teams_veto(self) -> None:
        s = [
            slot(1, "Field 1", "09:00", "Phoenix", "Goosebumps"),
            slot(2, "Field 1", "10:30", "Vipers", "Kudla Kai"),
            slot(3, "Field 1", "12:00", "Phoenix", "Vipers"),
        ]
        title = "Field 1 | Phoenix vs Goosebumps"
        self.assertEqual(field_games(title, at("08:57"), at("14:57"), s), [(1, 180)])

    def test_host_team_does_not_veto(self) -> None:
        # Qgcq92Ug1KE: Disc Positive hosted, and its title vetoed every other game.
        s = [
            slot(1, "Field 1", "09:00", "Night Crawlers", "Razor Blades"),
            slot(2, "Field 1", "12:00", "Disc Positive", "Ghosts Ultimate Club"),
        ]
        title = (
            "LIVE: Day 1 Pools | IU West Regionals 2025 - Pune | Field 1 | Hosted by Disc Positive"
        )
        self.assertEqual(candidates(title, at("08:57"), True, s), [1])
        self.assertEqual(field_games(title, at("08:57"), at("16:25"), s), [(1, 180), (2, 10980)])

    def test_field_stream_of_two_tournaments_is_not_linked_by_field(self) -> None:
        # West and South Regionals on one weekend, each with a Field 1.
        s = [
            slot(1, "Field 1", "09:00", "Alpha", "Bravo", tid=98),
            slot(2, "Field 1", "10:30", "Charlie", "Delta", tid=98),
            slot(3, "Field 1", "12:00", "Echo", "Foxtrot", tid=99),
        ]
        self.assertEqual(field_games("Field 1", at("08:57"), at("14:57"), s), [])

    def test_host_team_named_mid_title(self) -> None:
        s = [
            slot(1, "Field 1", "09:00", "Phoenix", "Goosebumps"),
            slot(2, "Field 1", "12:00", "Disc Positive", "Ghosts Ultimate Club"),
            slot(3, "Field 2", "12:00", "Disc", "Vipers"),  # a shorter name, not the host
        ]
        title = "Field 1 - Hosted by Disc Positive - Phoenix vs Goosebumps"
        self.assertEqual(field_games(title, at("08:57"), at("14:57"), s), [(1, 180)])

    def test_host_team_that_also_plays(self) -> None:
        s = [
            slot(1, "Field 1", "09:00", "Night Crawlers", "Razor Blades"),
            slot(2, "Field 1", "12:00", "Disc Positive", "Ghosts Ultimate Club"),
        ]
        upload = "Disc Positive vs Ghosts Ultimate Club | Hosted by Disc Positive"
        self.assertEqual(candidates(upload, None, False, s), [2])
        stream = "Field 1 | Disc Positive vs Ghosts | Hosted by Disc Positive"
        self.assertEqual(field_games(stream, at("08:57"), at("14:57"), s), [(2, 10980)])
        # The host's name holds a shorter team's name: that team still counts.
        s += [
            slot(3, "Field 2", "09:00", "Disc", "Vipers"),
            slot(4, "Field 2", "12:00", "Phoenix", "Vipers"),
        ]
        stream = "Field 2 | Disc vs Vipers | Hosted by Disc Positive"
        self.assertEqual(field_games(stream, at("08:57"), at("14:57"), s), [(3, 180)])
