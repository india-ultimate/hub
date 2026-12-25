from datetime import datetime, timedelta

from django.test import SimpleTestCase

from server.videos.matching import Slot, candidates, field_number, teams_in_title

DAY = datetime(2026, 12, 4)  # noqa: DTZ001 naive IST on purpose


def at(hhmm: str) -> datetime:
    h, m = hhmm.split(":")
    return DAY + timedelta(hours=int(h), minutes=int(m))


def slot(mid: int, field: str, hhmm: str, t1: str, t2: str, tid: int = 98) -> Slot:
    return Slot(mid, tid, at(hhmm), 75, field, t1, t2)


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
