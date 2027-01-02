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
# "7:00", "7:00 am", "7am": enough to tell a slot row from a title or a legend.
TIME_LIKE = re.compile(r"^\d{1,2}(:\d{2}(:\d{2})?\s*([ap]\.?m\.?)?|\s*[ap]\.?m\.?)$", re.IGNORECASE)
# A title like "Day 1 - 8th Jan to Day 3 - 10th Jan" names a second day.
SECOND_DAY = re.compile(r"\bDay\s*\d", re.IGNORECASE)
MAX_EARLY_LINES = 3  # more games than this above the first day row get one line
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
        self.blank_column: int | None = None
        self.late_fields: set[int] = set()  # fields named after the blank, already reported
        # Game names right of the grid: dropped games, or a side list of placed ones.
        self.strays: list[tuple[int, str]] = []
        # Games in slot rows above the first day row, as when a paste misses it.
        self.early: list[tuple[int, str]] = []
        # Seed pairs the grid already reported as ambiguous, however they're written.
        self.ambiguous: set[tuple[str | int, ...]] = set()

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
            if reason.startswith("ambiguous"):
                self.ambiguous.add(tuple(parse_match_name(name)[1] or ()))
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

    def report_strays(self) -> None:
        """A game named only right of the grid would be left out; a side list isn't."""
        where = {
            "stray": ("is in a column with no field name", "Add the field name to the day row."),
            "early": (
                "comes before the first day row",
                'Start the day with a row like "Day 1 - 8th Jan" above it.',
            ),
        }
        noted: set[tuple[int, tuple[str | int, ...]]] = set()
        seen: set[tuple[int, int]] = set()  # one line per game per row
        for kind, found in (("early", self.early), ("stray", self.strays)):
            clause, advice = where[kind]
            lines: list[tuple[int, str] | str] = []  # (row, game) left out, or a whole line
            for row, name in found:
                match, reason = find_match(self.tournament, name, self.named_play_ins)
                pair = tuple(parse_match_name(name)[1] or ())
                if match is not None and match.id not in self.placed_at:
                    if (row, match.id) not in seen:
                        seen.add((row, match.id))
                        lines.append((row, name))
                elif (
                    reason.startswith("ambiguous")
                    and pair not in self.ambiguous
                    and (row, pair) not in noted
                ):
                    noted.add((row, pair))
                    # Only when the sheet never wrote "CP a v b": left out either way.
                    lines.append(f'Row {row}: "{name}" {clause}, and it is {reason}')
            left_out = [line for line in lines if isinstance(line, tuple)]
            if kind == "early" and len(left_out) > MAX_EARLY_LINES:
                (first, a), (_, b), last = left_out[0], left_out[1], left_out[-1][0]
                rows = f"row {first}" if first == last else f"rows {first} to {last}"
                summary = (
                    f"{len(left_out)} games come before the first day row ({rows}), starting"
                    f' with "{a}" and "{b}", so they would be left out. Start the day with a'
                    ' row like "Day 1 - 8th Jan" above them.'
                )
                # The summary takes the first left-out game's place in the list.
                lines = [
                    summary if line is left_out[0] else line
                    for line in lines
                    if isinstance(line, str) or line is left_out[0]
                ]
            self.problems += [
                (
                    line
                    if isinstance(line, str)
                    else f'Row {line[0]}: "{line[1]}" {clause}, so it would be left out. {advice}'
                )
                for line in lines
            ]

    def check_slots_are_free(self) -> None:
        """A slot the sheet uses must not be held by a game the sheet leaves alone."""
        moving = {update["match"].id for update in self.updates}
        held = (
            Match.objects.filter(
                tournament=self.tournament,
                field_id__in={field_id for field_id, _ in self.slot_taken},
                time__in={start for _, start in self.slot_taken},
            )
            .exclude(id__in=moving)
            .select_related("field")
        )
        for game in held:
            if game.field is None or game.time is None:
                continue
            row = self.slot_taken.get((game.field.id, game.time))
            if row is not None:
                self.problems.append(
                    f"Row {row}, {game.field.name}: {game.name} is already there and isn't"
                    " in the sheet. Move it first, or add it to the sheet."
                )

    def read_csv(self, text: str, delimiter: str) -> None:
        lines = text.splitlines()
        # An empty sheet row exports as ",,,," and is skipped like a blank line.
        header_at = next(
            i
            for i, line in enumerate(lines)
            if any(cell.strip() for cell in next(csv.reader([line], delimiter=delimiter), []))
        )
        header = [
            cell.strip() for cell in next(csv.reader([lines[header_at]], delimiter=delimiter))
        ]
        # Given the stripped header, so " Start Time" still finds its column; the
        # header row itself then reads as data and is skipped below.
        reader = csv.DictReader(StringIO(text), fieldnames=header, delimiter=delimiter)
        columns = [col for col in header if col in self.fields]
        if not columns:
            self.blank_column = None  # its games are covered by the problem below
            self.problems.append(
                "No valid field columns found in CSV. Column names should match field names"
                " in tournament settings."
            )
            return
        for row in reader:
            if reader.line_num <= header_at + 1:
                continue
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

    def read_day(self, number: int, cells: list[str], label: int) -> dict[int, TournamentField]:
        """The field columns a day row names, reporting any it can't use."""
        columns: dict[int, TournamentField] = {}
        self.blank_column = None
        self.late_fields = set()
        if cells[label + 1] in self.fields:
            self.problems.append(
                f'Row {number}: "{cells[label + 1]}" sits over the end times. Leave the cell'
                " after the day label empty and start the field names one column right."
            )
        for index in range(label + 2, len(cells)):
            name = cells[index]
            if self.blank_column is not None:
                # Past the field columns (the sheet's own side notes), but a
                # field named here would lose its games without a word.
                if name in self.fields:
                    self.late_fields.add(index)
                    self.problems.append(
                        f'Row {number}: "{name}" comes after a blank column, so its'
                        " games would be left out. Remove the blank column."
                    )
            elif not name:
                self.blank_column = index
            elif name in self.fields:
                columns[index] = self.fields[name]
            else:
                self.problems.append(
                    f'Row {number}: there is no field named "{name}" in this tournament'
                )
        if not columns:
            self.blank_column = None  # its games are covered by the problem below
            self.problems.append(
                f"Row {number}: this day names no fields, so none of its games can be placed."
                " Put the field names on the same row, after the start and end columns."
                " If the row is a title or a note, delete it."
            )
        return columns

    def read_grid(self, rows: list[list[str]]) -> None:
        date: datetime.date | None = None
        columns: dict[int, TournamentField] = {}
        label = 1  # the day label's column; start and end follow it, then the fields
        seen_day = False
        for number, row in enumerate(rows, start=1):
            # A blank or short row reads as empty past its end.
            width = max([len(row), *columns, label + 2, self.blank_column or 0]) + 1
            cells = [cell.strip() for cell in row] + [""] * (width - len(row))
            found = _day_label(cells)
            if (
                found is not None
                and seen_day
                and found[0] > label
                and not any(cell in self.fields for cell in cells[found[0] + 2 :])
            ):
                found = None  # a note right of the grid that mentions a day
            if found is not None:
                label, day = found
                seen_day = True
                date = self.event_date(number, int(day[1]), day[2])
                columns = self.read_day(number, cells, label)
                continue
            if not seen_day:
                # A start time, then games: a slot row whose day row is missing. A
                # title or a legend naming a game is neither. The time may follow a
                # weekday, a date or a slot number, as a day label may.
                filled = [cell for cell in cells if cell]
                at = next((i for i, cell in enumerate(filled[:2]) if TIME_LIKE.match(cell)), None)
                if at is not None:
                    self.early += [
                        (number, cell) for cell in filled[at + 1 :] if parse_match_name(cell)[0]
                    ]
                continue
            games = {index: cells[index] for index in columns if cells[index]}
            if self.blank_column is not None:
                for index, stray in enumerate(cells):
                    if index < self.blank_column or index in self.late_fields:
                        continue
                    if stray and parse_match_name(stray)[0]:
                        self.strays.append((number, stray))
            if not games:
                continue
            start_text, end_text = cells[label], cells[label + 1]
            start_end = (
                [self.clock(start_text), self.clock(end_text)] if start_text else [None, None]
            )
            if start_end[0] is None:
                self.problems.append(f'Row {number}: can\'t read the start time "{start_text}"')
                continue
            if end_text and start_end[1] is None:
                self.problems.append(f'Row {number}: can\'t read the end time "{end_text}"')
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
            self.early = []  # with no day row at all, the one problem below says it
            self.problems.append(
                'No schedule found. Use a "Date,Start Time,End Time,<fields>" header, or a'
                ' row like "Day 1 - 8th Jan" over the start times, with the field names'
                " after an empty cell."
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


def _day_label(cells: list[str]) -> tuple[int, re.Match[str]] | None:
    """Where a day row's label is, if the row has one.

    It is the first filled cell, or the second after a word like "Fri". A label
    further right is a note, since slot rows start with a time and then games.
    """
    filled = [i for i, cell in enumerate(cells) if cell][:2]
    for position, index in enumerate(filled):
        day = DAY_ROW.match(cells[index])
        if day and not SECOND_DAY.search(cells[index], day.end()):
            if position and TIME_LIKE.match(cells[filled[0]]):
                return None  # a slot row: its time comes first
            return index, day
    return None


def _delimiter(text: str) -> str:
    """Tab for cells copied out of a spreadsheet, comma for a downloaded CSV.

    Decided by which one splits out a day row or a Hub CSV header: a count of
    each breaks on a short paste with a long note, since Sheets leaves commas
    inside tab-separated cells unquoted.
    """
    for delimiter in ("\t", ","):
        for row in csv.reader(StringIO(text), delimiter=delimiter):
            cells = [cell.strip() for cell in row]
            # A day row or header always splits into several cells; one that
            # doesn't was split on the wrong character.
            if len(cells) > 1 and (_day_label(cells) or {"Date", "Start Time"} <= set(cells)):
                return delimiter
    return "\t" if text.count("\t") > text.count(",") else ","


def read_schedule(tournament: Tournament, text: str) -> tuple[list[SlotUpdate], list[str]]:
    """The slots an uploaded schedule gives, or every problem with it."""
    # Old Mac exports end lines with a bare \r, which the csv module refuses.
    text = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    delimiter = _delimiter(text)
    rows = list(csv.reader(StringIO(text), delimiter=delimiter))
    # Only a cell that is exactly "CP a v b" names a play-in; a note mentioning
    # one does not.
    named_play_ins = frozenset(
        (int(seeds[0]), int(seeds[1]))
        for row in rows
        for cell in row
        for kind, seeds in [parse_match_name(cell)]
        if kind == "cross_pool" and seeds
    )
    reader = _Reader(tournament, named_play_ins)
    header = next((row for row in rows if any(cell.strip() for cell in row)), [])
    if {"Date", "Start Time"} <= {cell.strip() for cell in header}:
        reader.read_csv(text, delimiter)
    else:
        reader.read_grid(rows)
        reader.report_strays()
    if not reader.problems and not reader.updates:
        reader.problems.append("No games found in the file.")
    reader.check_slots_are_free()
    if reader.problems:
        return [], reader.problems
    return reader.updates, []
