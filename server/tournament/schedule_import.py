"""Read an uploaded schedule into match slots.

Two layouts are read. The original CSV has one row per timeslot:
`Date,Start Time,End Time,<field>...` with dd/mm/yyyy dates and 24-hour times.
A sheet as drawn by hand has a row per day, like `Day 1 - 8th Jan` followed by
the field names, then one row per slot with the start and end in the next two
columns (`7:00 am`). Anything to the right of the first blank field header, and
any row before the first day, is left alone.

Every problem is reported at once, and nothing is read if there is any.
"""

from __future__ import annotations

import csv
import datetime
import re
from io import StringIO
from typing import TypedDict

from django.db.models import Q

from server.tournament.models import Match, Tournament, TournamentField
from server.tournament.utils import as_match_time

DEFAULT_DURATION_MINS = 75
DAY_ROW = re.compile(
    r"^Day\s*\d+\s*[-\u2013]\s*(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3})", re.IGNORECASE
)
NAMES_HELP = "use names like A1 vs A2, CP 1 vs 2, SW A - 1 M1 or 1 vs 8"


class SlotUpdate(TypedDict):
    match: Match
    time: datetime.datetime
    duration_mins: int
    field: TournamentField


def parse_match_name(name: str) -> tuple[str | None, list[str | int] | None]:
    """
    Parse match name to determine type and seeds.
    Returns: (match_type, seeds) where match_type is 'pool', 'cross_pool', 'swiss_round', or 'bracket'.
    For swiss_round, seeds = [round_num, match_num].
    """
    name = name.strip().upper()

    # Pool match pattern: "A1 vs A2" or "PP1 vs PP2"; "v" works for "vs" throughout
    pool_pattern = r"^([A-Z]+)(\d+)\s+VS?\s+([A-Z]+)(\d+)$"
    pool_match = re.match(pool_pattern, name)
    if pool_match:
        pool1, seed1, pool2, seed2 = pool_match.groups()
        if pool1 == pool2:  # Same pool/position pool
            return "pool", [int(seed1), int(seed2)]
        return None, None

    # Cross pool pattern: "CP 1 vs 2"
    cp_pattern = r"^CP\s+(\d+)\s+VS?\s+(\d+)$"
    cp_match = re.match(cp_pattern, name)
    if cp_match:
        seed1, seed2 = cp_match.groups()
        return "cross_pool", [int(seed1), int(seed2)]

    # Swiss round pattern: "SW A - 1 M1" or "SA R1 M1"
    swiss_pattern = r"^SW\s+([A-Z]+)\s*-\s*(\d+)\s+M(\d+)$"
    swiss_match = re.match(swiss_pattern, name)
    if swiss_match:
        group_name, round_num, match_num = swiss_match.groups()
        return "swiss_round", [group_name, int(round_num), int(match_num)]

    # Legacy format: "SA R1 M1"
    swiss_pattern = r"^S([A-Z]+)\s*R(\d+)\s+M(\d+)$"
    swiss_match = re.match(swiss_pattern, name)
    if swiss_match:
        group_name, round_num, match_num = swiss_match.groups()
        return "swiss_round", [group_name, int(round_num), int(match_num)]

    # Bracket pattern: "1 vs 2"
    bracket_pattern = r"^(\d+)\s+VS?\s+(\d+)$"
    bracket_match = re.match(bracket_pattern, name)
    if bracket_match:
        seed1, seed2 = bracket_match.groups()
        return "bracket", [int(seed1), int(seed2)]

    return None, None


def find_match(
    tournament: Tournament, name: str, named_play_ins: frozenset[tuple[int, int]] = frozenset()
) -> tuple[Match | None, str]:
    """The match a schedule cell names, or why there isn't exactly one.

    A plain seed pair is the bracket game, or the cross-pool game when no bracket has
    that pair. If both have it, the pair is the bracket game only once the sheet
    names the cross-pool one as "CP a v b" (`named_play_ins`); otherwise it's ambiguous.
    """
    match_type, seeds = parse_match_name(name)
    if not match_type or not seeds:
        return None, f"not a game name Hub knows ({NAMES_HELP})"
    games = Match.objects.filter(tournament=tournament)
    if match_type == "pool":
        # Generated pools say "vs", hand-added matches "v", and the two number
        # teams differently, so an exact label always wins.
        pool_games = games.filter(Q(pool__isnull=False) | Q(position_pool__isnull=False))
        for label in (
            name,
            re.sub(r"\s+vs?\s+", " vs ", name, flags=re.IGNORECASE),
            re.sub(r"\s+vs?\s+", " v ", name, flags=re.IGNORECASE),
        ):
            match = pool_games.filter(name__iexact=label).first()
            if match is not None:
                return match, ""
        return None, "not a pool game here"
    if match_type == "swiss_round":
        match = games.filter(
            swiss_round__isnull=False, name=f"Swiss {seeds[0]} R{seeds[1]} M{seeds[2]}"
        ).first()
        return match, "" if match else "not a Swiss game here"
    pair = {"placeholder_seed_1": seeds[0], "placeholder_seed_2": seeds[1]}
    play_in = games.filter(cross_pool__isnull=False, **pair).first()
    if match_type == "cross_pool":
        return play_in, "" if play_in else "not a cross-pool game here"
    bracket_game = games.filter(bracket__isnull=False, **pair).first()
    if bracket_game and play_in and (seeds[0], seeds[1]) not in named_play_ins:
        return None, (
            f"ambiguous: seeds {seeds[0]} and {seeds[1]} meet in a bracket and in the cross pool."
            f" Write CP {seeds[0]} v {seeds[1]} for the cross-pool game; a plain"
            f" {seeds[0]} v {seeds[1]} is then the bracket game"
        )
    if bracket_game or play_in:
        return bracket_game or play_in, ""
    return None, "not a bracket or cross-pool game here"


class _Reader:
    def __init__(self, tournament: Tournament, named_play_ins: frozenset[tuple[int, int]]) -> None:
        self.tournament = tournament
        self.named_play_ins = named_play_ins
        self.slot_taken: dict[tuple[int, datetime.datetime], int] = {}
        self.fields = {f.name: f for f in TournamentField.objects.filter(tournament=tournament)}
        self.updates: list[SlotUpdate] = []
        self.problems: list[str] = []
        self.placed_at: dict[int, int] = {}

    def place(
        self,
        row: int,
        field: TournamentField,
        name: str,
        start: datetime.datetime,
        minutes: int,
    ) -> None:
        match, reason = find_match(self.tournament, name, self.named_play_ins)
        if match is None:
            self.problems.append(f'Row {row}, {field.name}: "{name}" is {reason}')
            return
        if (field.id, start) in self.slot_taken:
            self.problems.append(
                f'Row {row}, {field.name}: "{name}" starts when this field already has'
                f" a game (row {self.slot_taken[(field.id, start)]})"
            )
            return
        if match.id in self.placed_at:
            self.problems.append(
                f'Row {row}, {field.name}: "{name}" is listed twice'
                f" (first at row {self.placed_at[match.id]})"
            )
            return
        self.placed_at[match.id] = row
        self.slot_taken[(field.id, start)] = row
        self.updates.append(
            {"match": match, "time": start, "duration_mins": minutes, "field": field}
        )

    def minutes(
        self, row: int, start: datetime.datetime, end: datetime.datetime | None
    ) -> int | None:
        if end is None:
            return DEFAULT_DURATION_MINS
        minutes = int((end - start).total_seconds() // 60)
        if minutes <= 0:
            self.problems.append(f"Row {row}: the game ends before it starts")
            return None
        return minutes

    def read_csv(self, text: str, delimiter: str) -> None:
        reader = csv.DictReader(StringIO(text), delimiter=delimiter)
        columns = [col for col in reader.fieldnames or [] if col in self.fields]
        if not columns:
            self.problems.append(
                "No valid field columns found in CSV. Column names should match field names"
                " in tournament settings."
            )
            return
        for row in reader:
            date = (row.get("Date") or "").strip()
            start_text = (row.get("Start Time") or "").strip()
            if not date or not start_text:
                continue
            end_text = (row.get("End Time") or "").strip()
            try:
                # Same conversion the manager and the agent use, so a schedule
                # imported from a spreadsheet reads back identically to one typed
                # in by hand. The dd/mm/yyyy layout is this upload's own.
                start = as_match_time(
                    datetime.datetime.strptime(  # noqa: DTZ007 — as_match_time attaches it
                        f"{date} {start_text}", "%d/%m/%Y %H:%M:%S"
                    )
                )
                end = (
                    as_match_time(
                        datetime.datetime.strptime(  # noqa: DTZ007 — as_match_time attaches it
                            f"{date} {end_text}", "%d/%m/%Y %H:%M:%S"
                        )
                    )
                    if end_text
                    else None
                )
            except ValueError:
                self.problems.append(
                    f"Row {reader.line_num}: can't read the date or time"
                    " (use dd/mm/yyyy and hh:mm:ss)"
                )
                continue
            minutes = self.minutes(reader.line_num, start, end)
            if minutes is None:
                continue
            for col in columns:
                name = (row.get(col) or "").strip()
                if name:
                    self.place(reader.line_num, self.fields[col], name, start, minutes)

    def event_date(self, row: int, day: int, month_name: str) -> datetime.date | None:
        event = self.tournament.event
        try:
            month = datetime.datetime.strptime(month_name, "%b").month  # noqa: DTZ007
        except ValueError:
            self.problems.append(f'Row {row}: can\'t read the month "{month_name}"')
            return None
        for year in sorted({event.start_date.year, event.end_date.year}):
            try:
                date = datetime.date(year, month, day)
            except ValueError:
                continue
            if event.start_date <= date <= event.end_date:
                return date
        self.problems.append(
            f"Row {row}: {day} {month_name} is not within the event"
            f" ({event.start_date:%d %b %Y} to {event.end_date:%d %b %Y})"
        )
        return None

    def read_grid(self, rows: list[list[str]]) -> None:
        date: datetime.date | None = None
        columns: dict[int, TournamentField] = {}
        seen_day = False
        for number, row in enumerate(rows, start=1):
            # A blank or short row reads as empty past its end.
            width = max([len(row), *columns, 2]) + 1
            cells = [cell.strip() for cell in row] + [""] * (width - len(row))
            day = DAY_ROW.match(cells[1])
            if day:
                seen_day = True
                date = self.event_date(number, int(day[1]), day[2])
                columns = {}
                blank_at = None
                for index in range(3, len(row)):
                    name = cells[index]
                    if blank_at is not None:
                        # Past the field columns (the sheet's own side notes), but a
                        # field named here would lose its games without a word.
                        if name in self.fields:
                            self.problems.append(
                                f'Row {number}: "{name}" comes after a blank column, so its'
                                " games would be left out. Remove the blank column."
                            )
                    elif not name:
                        blank_at = index
                    elif name in self.fields:
                        columns[index] = self.fields[name]
                    else:
                        self.problems.append(
                            f'Row {number}: there is no field named "{name}" in this tournament'
                        )
                continue
            games = {index: cells[index] for index in columns if cells[index]}
            if not seen_day or not games:
                continue
            start_end = [self.clock(cells[1]), self.clock(cells[2])] if cells[1] else [None, None]
            if start_end[0] is None:
                self.problems.append(f'Row {number}: can\'t read the start time "{cells[1]}"')
                continue
            if cells[2] and start_end[1] is None:
                self.problems.append(f'Row {number}: can\'t read the end time "{cells[2]}"')
                continue
            if date is None:
                continue  # the day row's problem is already reported
            start = as_match_time(datetime.datetime.combine(date, start_end[0]))
            end = (
                as_match_time(datetime.datetime.combine(date, start_end[1]))
                if start_end[1]
                else None
            )
            minutes = self.minutes(number, start, end)
            if minutes is None:
                continue
            for index, name in games.items():
                self.place(number, columns[index], name, start, minutes)
        if not seen_day:
            self.problems.append(
                'No schedule found. Use a "Date,Start Time,End Time,<fields>" header, or a'
                ' row like "Day 1 - 8th Jan" followed by the field names.'
            )

    @staticmethod
    def clock(text: str) -> datetime.time | None:
        text = re.sub(r"\s*([ap])\.?m\.?$", r" \1m", text.strip(), flags=re.IGNORECASE)
        for layout in ("%I:%M %p", "%H:%M", "%H:%M:%S"):
            try:
                return datetime.datetime.strptime(text, layout).time()  # noqa: DTZ007
            except ValueError:
                continue
        return None


def read_schedule(tournament: Tournament, text: str) -> tuple[list[SlotUpdate], list[str]]:
    """The slots an uploaded schedule gives, or every problem with it."""
    text = text.removeprefix("\ufeff")
    first = next((line for line in text.splitlines() if line.strip()), "")
    # Cells copied straight out of a spreadsheet come tab-separated.
    delimiter = "\t" if "\t" in first and "," not in first else ","
    named_play_ins = frozenset(
        (int(a), int(b))
        for a, b in re.findall(r"\bCP\s+(\d+)\s+VS?\s+(\d+)\b", text, flags=re.IGNORECASE)
    )
    reader = _Reader(tournament, named_play_ins)
    rows = list(csv.reader(StringIO(text), delimiter=delimiter))
    header = next((row for row in rows if any(cell.strip() for cell in row)), [])
    if {"Date", "Start Time"} <= {cell.strip() for cell in header}:
        reader.read_csv(text, delimiter)
    else:
        reader.read_grid(rows)
    if reader.problems:
        return [], reader.problems
    return reader.updates, []
