"""The bracket model (rounds, loser ranges, places), run on real API payloads."""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from django.test import Client, TestCase

from server.core.models import Team
from server.tests.test_payment_accounts import open_event
from server.tournament import utils
from server.tournament.models import Tournament

SCRIPT = Path(__file__).parents[2] / "scripts" / "bracket_model_check.mjs"
RANGE_58 = "5–8"  # noqa: RUF001
RANGE_34 = "3–4"  # noqa: RUF001
RANGE_78 = "7–8"  # noqa: RUF001


def model_of(name: str, count: int, completed: "set[int] | None" = None) -> dict[str, Any]:
    node = shutil.which("node")
    if not node:
        raise RuntimeError("node is required for this test")
    tournament = Tournament.objects.create(
        event=open_event(title=f"Bracket {name}", type="OPN"),
        status=Tournament.Status.SCHEDULING,
    )
    tournament.teams.set([Team.objects.create(name=f"T{i}") for i in range(count)])
    utils.build_bracket(tournament, name=name, sequence_number=1)
    matches = Client().get(f"/api/tournament/slug/{tournament.event.slug}/matches").json()
    for match in matches:
        if match["sequence_number"] in (completed or set()):
            match["status"] = "COM"
    proc = subprocess.run(  # noqa: S603
        [node, str(SCRIPT)],
        input=json.dumps({"matches": matches}),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


class TestBracketModel(TestCase):
    def test_eight_teams_halve_cleanly(self) -> None:
        out = model_of("1-8", 8)
        self.assertTrue(out["clean"])
        self.assertEqual(out["rounds"][0], [[1, 8], [2, 7], [3, 6], [4, 5]])
        self.assertEqual(out["rounds"][1], [[1, 4], [2, 3], [5, 8], [6, 7]])
        self.assertEqual(out["labels"], ["Round 1", "Round 2", "Final"])
        self.assertEqual(out["losers"][0], [RANGE_58] * 4)
        self.assertEqual(out["losers"][1], [RANGE_34, RANGE_34, RANGE_78, RANGE_78])
        self.assertEqual(out["losers"][2], [None] * 4)
        self.assertEqual(out["first"], 1)

    def test_places_are_final_only_after_the_last_match_naming_them(self) -> None:
        out = model_of("1-8", 8, completed={1, 2})
        final = {p["place"]: p["final"] for p in out["places"]}
        self.assertEqual(final, dict.fromkeys(range(1, 9), False))
        out = model_of("1-8", 8, completed={1, 2, 3})
        self.assertTrue(all(p["final"] for p in out["places"]))
        self.assertIsNone(out["first"])

    def test_six_teams_are_irregular_and_seed_one_settles_after_round_two(self) -> None:
        out = model_of("1-6", 6, completed={1, 2})
        self.assertFalse(out["clean"])
        self.assertEqual(out["rounds"][2], [[2, 3], [5, 6]])
        self.assertEqual(out["labels"], ["Round 1", "Round 2", "Round 3"])
        final = {p["place"]: p["final"] for p in out["places"]}
        self.assertEqual(final, {1: True, 2: False, 3: False, 4: True, 5: False, 6: False})

    def test_a_placement_bracket_keeps_its_offsets(self) -> None:
        out = model_of("5-8", 8)
        self.assertTrue(out["clean"])
        self.assertEqual(out["rounds"][0], [[5, 8], [6, 7]])
        self.assertEqual(out["losers"][0], ["7–8", "7–8"])  # noqa: RUF001

    def test_twelve_teams_are_irregular(self) -> None:
        out = model_of("1-12", 12)
        self.assertFalse(out["clean"])
        self.assertEqual(out["rounds"][0], [[1, 12], [2, 11], [3, 10], [4, 9], [5, 8], [6, 7]])
        self.assertEqual(len(out["places"]), 12)
        self.assertEqual(out["labels"][-1], "Round " + str(len(out["labels"])))

    def test_undecided_places_group_by_the_match_that_decides_them(self) -> None:
        out = model_of("1-8", 8, completed={1, 2})
        self.assertEqual([r["places"] for r in out["rows"]], [[1, 2], [3, 4], [5, 6], [7, 8]])
        out = model_of("1-8", 8, completed={1, 2, 3})
        self.assertEqual([r["places"] for r in out["rows"]], [[p] for p in range(1, 9)])
        self.assertTrue(all(r["final"] for r in out["rows"]))
