"""The came-from and continues-to mapping, run on real API payloads."""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from django.test import Client, TestCase

from server.core.models import Team
from server.tests.test_payment_accounts import open_event
from server.tournament import utils
from server.tournament.models import CrossPool, Match, Tournament

SCRIPT = Path(__file__).parents[2] / "scripts" / "seed_source_check.mjs"
BRACKET_14 = "Bracket 1–4"  # noqa: RUF001
BRACKET_58 = "Bracket 5–8"  # noqa: RUF001
FIRST_PLACE_SEED = 9


def run_js(payload: dict[str, Any]) -> dict[str, Any]:
    node = shutil.which("node")
    if not node:
        raise RuntimeError("node is required for this test")
    proc = subprocess.run(  # noqa: S603
        [node, str(SCRIPT)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


def make(count: int) -> Tournament:
    tournament = Tournament.objects.create(
        event=open_event(title="Seeds", type="OPN"), status=Tournament.Status.SCHEDULING
    )
    teams = [Team.objects.create(name=f"T{i}") for i in range(1, count + 1)]
    tournament.teams.set(teams)
    tournament.initial_seeding = {str(i + 1): t.id for i, t in enumerate(teams)}
    tournament.save()
    return tournament


def cross_match(
    tournament: Tournament, cross: CrossPool, number: int, seeds: tuple[int, int]
) -> None:
    Match.objects.create(
        tournament=tournament,
        cross_pool=cross,
        sequence_number=number,
        placeholder_seed_1=seeds[0],
        placeholder_seed_2=seeds[1],
    )


def check(tournament: Tournament) -> "tuple[dict[str, Any], list[dict[str, Any]]]":
    api = Client()
    slug = tournament.event.slug
    matches = api.get(f"/api/tournament/slug/{slug}/matches").json()
    out = run_js(
        {
            "pools": api.get(f"/api/tournament/pools?slug={slug}").json(),
            "swiss": api.get(f"/api/tournament/swiss-rounds?slug={slug}").json(),
            "matches": matches,
        }
    )
    return out, matches


def labels(
    out: dict[str, Any],
    matches: "list[dict[str, Any]]",
    stage: str,
    name: str,
    number: int,
    seeds: tuple[int, int],
) -> "tuple[str | None, str | None]":
    by_id = {o["id"]: o for o in out["origins"]}
    for m in matches:
        if (
            m[stage]
            and (stage == "cross_pool" or m[stage]["name"] == name)
            and m["sequence_number"] == number
            and (m["placeholder_seed_1"], m["placeholder_seed_2"]) == seeds
        ):
            return by_id[m["id"]]["one"], by_id[m["id"]]["two"]
    raise AssertionError((stage, name, number, seeds))


class TestSeedSource(TestCase):
    def test_pools_swiss_cross_pool_and_brackets(self) -> None:
        tournament = make(8)
        utils.build_pool(tournament, name="A", sequence_number=1, seeding=[1, 4, 5, 8])
        utils.build_swiss_round(
            tournament, name="B", sequence_number=1, seeding=[2, 3, 6, 7], num_rounds=2
        )
        utils.build_bracket(tournament, name="1-4", sequence_number=1)
        utils.build_bracket(tournament, name="5-8", sequence_number=1)
        cross = CrossPool.objects.create(tournament=tournament)
        cross_match(tournament, cross, 1, (2, 3))
        cross_match(tournament, cross, 1, (6, 7))
        out, matches = check(tournament)

        self.assertEqual(out["source"]["1"], {"group": "Pool A", "rank": 1})
        self.assertEqual(out["source"]["8"], {"group": "Pool A", "rank": 4})
        self.assertEqual(out["source"]["3"], {"group": "Swiss B", "rank": 2})
        self.assertEqual(out["destination"]["2"], {"stage": "cross", "label": "Cross Pool"})
        self.assertEqual(
            out["destination"]["1"], {"stage": "bracket", "top": True, "label": BRACKET_14}
        )
        self.assertEqual(out["destination"]["4"]["label"], BRACKET_14)
        self.assertEqual(
            out["destination"]["5"], {"stage": "bracket", "top": False, "label": BRACKET_58}
        )
        self.assertEqual(
            [(r["first"], r["last"], r["dest"]["label"]) for r in out["routes"]["Pool A"]],
            [(1, 2, BRACKET_14), (3, 4, BRACKET_58)],
        )
        self.assertEqual(
            [(r["first"], r["last"], r["dest"]["label"]) for r in out["routes"]["Swiss B"]],
            [(1, 4, "Cross Pool")],
        )
        self.assertEqual(
            labels(out, matches, "bracket", "1-4", 1, (1, 4)), ("1st · Pool A", "2nd · Pool A")
        )
        self.assertEqual(
            labels(out, matches, "bracket", "1-4", 1, (2, 3)), ("W 2v3", "Loser of 2v3")
        )
        self.assertEqual(
            labels(out, matches, "bracket", "1-4", 2, (1, 2)), ("W 1v4", "Winner of 2v3")
        )
        self.assertEqual(labels(out, matches, "bracket", "1-4", 2, (3, 4))[1], "Loser of 1v4")

    def test_a_six_team_bracket_where_seed_two_sits_out_round_two(self) -> None:
        tournament = make(6)
        utils.build_bracket(tournament, name="1-6", sequence_number=1)
        out, matches = check(tournament)
        # Round 3 pairs 2v3: seed 2 last played in round 1 (2v5), seed 3 in round 2 (1v3).
        self.assertEqual(
            labels(out, matches, "bracket", "1-6", 3, (2, 3)), ("W 2v5", "Loser of 1v3")
        )

    def test_twelve_teams_with_a_cross_pool_and_a_position_pool(self) -> None:
        tournament = make(12)
        utils.build_pool(tournament, name="A", sequence_number=1, seeding=[1, 4, 5, 8, 9, 12])
        utils.build_pool(tournament, name="B", sequence_number=1, seeding=[2, 3, 6, 7, 10, 11])
        utils.build_bracket(tournament, name="1-4", sequence_number=1)
        utils.build_position_pool(tournament, name="P", sequence_number=1, seeding=[9, 10, 11, 12])
        cross = CrossPool.objects.create(tournament=tournament)
        cross_match(tournament, cross, 1, (5, 8))
        cross_match(tournament, cross, 1, (6, 7))
        cross_match(tournament, cross, 2, (5, 6))
        out, matches = check(tournament)

        self.assertEqual(out["destination"]["8"]["stage"], "cross")
        self.assertEqual(
            out["destination"]["12"], {"stage": "position", "label": "Position Pool P"}
        )
        self.assertEqual(
            [(r["first"], r["last"], r["dest"]["stage"]) for r in out["routes"]["Pool A"]],
            [(1, 2, "bracket"), (3, 4, "cross"), (5, 6, "position")],
        )
        # A position pool slot nobody fed from the cross pool names its pool rank.
        by_id = {o["id"]: o for o in out["origins"]}
        pool_match = next(
            m for m in matches if m["position_pool"] and m["placeholder_seed_1"] == FIRST_PLACE_SEED
        )
        self.assertEqual(by_id[pool_match["id"]]["one"], "5th · Pool A")
        # Cross pool round 2 is fed by the winners of round 1.
        self.assertEqual(
            labels(out, matches, "cross_pool", "", 2, (5, 6)), ("W 5v8", "Winner of 6v7")
        )

    def test_pools_alone_have_no_later_stage_to_continue_to(self) -> None:
        tournament = make(4)
        utils.build_pool(tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4])
        out, _ = check(tournament)
        self.assertEqual(out["routes"]["Pool A"], [])
