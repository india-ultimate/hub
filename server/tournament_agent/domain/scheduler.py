"""Deterministic schedule recommender for unscheduled matches."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from itertools import groupby
from typing import Any

from django.db.models import Q
from django.utils import timezone

from server.tournament.models import Match, Tournament, TournamentField
from server.tournament_agent.domain.stage_gates import (
    StageKey,
    blocking_keys,
    stage_key,
    stage_tiers,
)
from server.tournament_agent.domain.validate import (
    DEFAULT_MATCH_MINS,
    seed_to_team,
    side_keys,
)


def _parse_date(value: str) -> date:
    return date.fromisoformat(value[:10])


def _rest_keys(match: Match, seeding: dict[int, int]) -> list[str]:
    """Identify the two sides of a match for rest checks.

    Teams are only attached once the tournament starts, but pools are normally
    created and scheduled before that. `side_keys` resolves a placeholder seed back
    to its team, so rest is enforced across a part-way-live tournament where one
    team holds a team id on its pool match and only a seed on its bracket match.
    """
    return [key for key, _team_id, _label in side_keys(match, seeding)]


def _rest_ok(
    windows: dict[str, list[tuple[datetime, datetime]]],
    keys: list[str],
    slot: datetime,
    slot_end: datetime,
    rest: timedelta,
) -> bool:
    """True when this slot has enough rest before and after each side's other games."""
    for key in keys:
        for start, end in windows.get(key) or []:
            if slot_end <= start:
                if start - slot_end < rest:
                    return False
            elif end <= slot:
                if slot - end < rest:
                    return False
            else:
                return False
    return True


def recommend_schedule(
    *,
    tournament: Tournament,
    start_date: str,
    end_date: str | None = None,
    duration_mins: int = 75,
    slot_buffer_mins: int = 15,
    min_rest_mins: int = 60,
    day_start_hour: int = 7,
    day_end_hour: int = 18,
    lunch_start_hour: int | None = 13,
    lunch_end_hour: int | None = 14,
    field_ids: list[int] | None = None,
) -> dict[str, Any]:
    start = _parse_date(start_date)
    end = _parse_date(end_date) if end_date else start

    fields_qs = TournamentField.objects.filter(tournament=tournament)
    if field_ids:
        fields_qs = fields_qs.filter(id__in=field_ids)
    fields = list(fields_qs.order_by("name"))
    if not fields:
        return {"assignments": [], "notes": "No fields available", "meta": {}}

    # Matches are placed tier by tier, so a stage never lands before a stage that
    # feeds it. Within a tier, creation order (id) is kept.
    blockers = blocking_keys(Match.objects.filter(tournament=tournament))
    tiers = stage_tiers(blockers)

    def tier(match: Match) -> int:
        return tiers.get(stage_key(match), 0)

    # "Unscheduled" means missing a time or a field — the same definition the
    # overview counts by. Completed matches are never moved.
    matches = sorted(
        Match.objects.filter(tournament=tournament)
        .filter(Q(time__isnull=True) | Q(field__isnull=True))
        .exclude(status=Match.Status.COMPLETED)
        .select_related("team_1", "team_2"),
        key=lambda m: (tier(m), m.id),
    )

    # Occupancy: (field_id, datetime) slots already taken. Also seed rest and
    # stage gates from matches staff have already timed, so a semi cannot jump
    # onto a free field while a scheduled pool is still on.
    occupied: set[tuple[int, datetime]] = set()
    team_windows: dict[str, list[tuple[datetime, datetime]]] = {}
    stage_latest_end: dict[StageKey, datetime] = {}
    seeding = seed_to_team(tournament)
    for m in Match.objects.filter(tournament=tournament, time__isnull=False, field__isnull=False):
        if m.field_id is None or m.time is None:
            continue
        naive = m.time.replace(tzinfo=None) if m.time.tzinfo else m.time
        occupied.add((m.field_id, naive))
        existing_end = naive + timedelta(minutes=int(m.duration_mins or DEFAULT_MATCH_MINS))
        stage = stage_key(m)
        stage_latest_end[stage] = max(stage_latest_end.get(stage, existing_end), existing_end)
        for key in _rest_keys(m, seeding):
            team_windows.setdefault(key, []).append((naive, existing_end))

    assignments: list[dict[str, Any]] = []
    unplaced = 0

    days: list[date] = []
    d = start
    while d <= end:
        days.append(d)
        d += timedelta(days=1)

    slot_length = timedelta(minutes=duration_mins)
    slot_step = timedelta(minutes=duration_mins + max(0, slot_buffer_mins))
    rest = timedelta(minutes=min_rest_mins)

    def candidate_slots(day: date) -> list[datetime]:
        # Naive on purpose: slots are a wall-clock grid for the day, and each one
        # is made aware in the tournament's timezone only when it is assigned.
        slots: list[datetime] = []
        cursor = datetime(day.year, day.month, day.day, day_start_hour, 0, 0)  # noqa: DTZ001
        day_end = datetime(day.year, day.month, day.day, day_end_hour, 0, 0)  # noqa: DTZ001
        lunch_start = (
            datetime(day.year, day.month, day.day, lunch_start_hour, 0, 0)  # noqa: DTZ001
            if lunch_start_hour is not None
            else None
        )
        lunch_end = (
            datetime(day.year, day.month, day.day, lunch_end_hour, 0, 0)  # noqa: DTZ001
            if lunch_end_hour is not None
            else None
        )
        while cursor + slot_length <= day_end:
            slot_end = cursor + slot_length
            if lunch_start and lunch_end and not (slot_end <= lunch_start or cursor >= lunch_end):
                cursor = lunch_end
                continue
            slots.append(cursor)
            cursor += slot_step
        return slots

    slots_by_day = {day: candidate_slots(day) for day in days}

    def gate_ok(match: Match, slot: datetime) -> bool:
        ends = [
            stage_latest_end[b] for b in blockers.get(stage_key(match), ()) if b in stage_latest_end
        ]
        return not ends or slot >= max(ends)

    # Fill each timeslot with as many same-tier matches as fields allow, so
    # one pool does not exhaust every team at 07:00 and leave 08:30 empty.
    # A match still waits until every stage that feeds its own has ended.
    for _tier, group in groupby(matches, key=tier):
        pending = list(group)
        for day in days:
            for slot in slots_by_day[day]:
                slot_end = slot + slot_length
                for field in fields:
                    if (field.id, slot) in occupied:
                        continue
                    chosen_at = next(
                        (
                            i
                            for i, match in enumerate(pending)
                            if gate_ok(match, slot)
                            and _rest_ok(
                                team_windows,
                                _rest_keys(match, seeding),
                                slot,
                                slot_end,
                                rest,
                            )
                        ),
                        None,
                    )
                    if chosen_at is None:
                        continue
                    match = pending.pop(chosen_at)
                    keys = _rest_keys(match, seeding)
                    occupied.add((field.id, slot))
                    for key in keys:
                        team_windows.setdefault(key, []).append((slot, slot_end))
                    placed = stage_key(match)
                    stage_latest_end[placed] = max(stage_latest_end.get(placed, slot_end), slot_end)
                    aware = timezone.make_aware(slot) if timezone.is_naive(slot) else slot
                    assignments.append(
                        {
                            "match_id": match.id,
                            "time": aware.isoformat(),
                            "field_id": field.id,
                            "duration_mins": duration_mins,
                        }
                    )
        unplaced += len(pending)

    notes = f"Placed {len(assignments)} matches"
    if unplaced:
        notes += f"; {unplaced} could not be placed with current constraints"
    return {
        "assignments": assignments,
        "notes": notes,
        "meta": {
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "duration_mins": duration_mins,
            "slot_buffer_mins": slot_buffer_mins,
            "min_rest_mins": min_rest_mins,
            "fields_used": [f.id for f in fields],
            "unplaced": unplaced,
        },
    }
