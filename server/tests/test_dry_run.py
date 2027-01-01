import datetime
from typing import Any

from django.core.files.uploadedfile import SimpleUploadedFile

from server.tests.test_power_ranking_format import (
    BEACH_FIXTURES,
    BEACH_SHEET,
    PowerRankingFormatBase,
)
from server.tournament.dry_run import SCENARIOS, dry_run
from server.tournament.models import Match, Pool, Tournament, TournamentField
from server.tournament.utils import parse_match_time
from server.tournament_agent.catalog import default_model_id
from server.tournament_agent.models import TournamentAgentSession
from server.tournament_agent.policy import SCHEDULE_READS
from server.tournament_agent.tools import TOOL_DEFINITIONS, ToolContext, dispatch_tool


class TestDryRun(PowerRankingFormatBase):
    """Beach Nationals 2027 as drawn, played through without saving anything."""

    def setUp(self) -> None:
        super().setUp()
        event = self.beach.event
        event.start_date, event.end_date = datetime.date(2027, 1, 8), datetime.date(2027, 1, 10)
        event.save()
        for n in range(2, 8):
            TournamentField.objects.create(name=f"Field {n}", tournament=self.beach)
        response = self.create_power_pool(BEACH_FIXTURES)
        self.assertEqual(response.status_code, 200, response.content)
        cross_pool = self.post("cross-pool")
        for seed_1, seed_2 in ((26, 31), (27, 30), (28, 29)):
            Match.objects.create(
                tournament=self.beach,
                cross_pool_id=cross_pool["id"],
                sequence_number=1,
                placeholder_seed_1=seed_1,
                placeholder_seed_2=seed_2,
                name=f"{seed_1} vs {seed_2}",
            )
        for number, name in enumerate(("1-8", "9-16", "17-24", "25-28"), start=1):
            self.post("bracket", {"name": name, "sequence_number": number})
        self.post("position-pool", {"name": "E", "sequence_number": 1, "seeding": [29, 30, 31]})
        response = self.client.post(
            f"/api/tournament/{self.beach.id}/update-schedule",
            {
                "schedule_file": SimpleUploadedFile(
                    "sheet.csv", BEACH_SHEET.read_bytes(), content_type="text/csv"
                )
            },
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.beach.refresh_from_db()

    def saved_state(self) -> Any:
        self.beach.refresh_from_db()
        return (
            self.beach.status,
            self.beach.current_seeding,
            sorted(
                Match.objects.filter(tournament=self.beach).values_list(
                    "id", "status", "team_1_id", "team_2_id", "score_team_1", "score_team_2"
                )
            ),
            list(Pool.objects.filter(tournament=self.beach).values_list("results", "lots")),
        )

    def codes(self, scenario: dict[str, Any]) -> list[str]:
        return [problem["code"] for problem in scenario["problems"]]

    def test_the_beach_sheet_plays_through_in_every_scenario_and_saves_nothing(self) -> None:
        before = self.saved_state()
        report = dry_run(self.beach)
        self.assertEqual(before, self.saved_state())

        self.assertEqual([s["name"] for s in report["scenarios"]], [s.name for s in SCENARIOS])
        for scenario in report["scenarios"]:
            self.assertEqual(scenario["games_played"], 124, scenario)
            self.assertEqual(scenario["games_left"], 0, scenario)
            self.assertEqual(scenario["placed"], 31, scenario)
            self.assertEqual(
                [p for p in scenario["problems"] if p["severity"] == "error"], [], scenario
            )
        self.assertTrue(report["ok"], report["summary"])

    def test_the_same_tournament_gives_the_same_report(self) -> None:
        self.assertEqual(dry_run(self.beach), dry_run(self.beach))

    def test_a_game_due_before_its_teams_are_known_is_reported_and_still_played(self) -> None:
        final = Match.objects.get(
            bracket__name="1-8", placeholder_seed_1=1, placeholder_seed_2=2
        )
        final.time = parse_match_time("2027-01-10T06:00")
        final.save()

        report = dry_run(self.beach)

        self.assertFalse(report["ok"])
        for scenario in report["scenarios"]:
            late = [p for p in scenario["problems"] if p["code"] == "teams_not_known"]
            self.assertEqual([p["match_id"] for p in late], [final.id], scenario)
            self.assertIn("06:00", late[0]["message"])
            self.assertEqual(scenario["games_played"], 124)
        errors = [p for p in report["summary"] if p["severity"] == "error"]
        self.assertEqual([p["match_id"] for p in errors], [final.id], errors)
        self.assertEqual(errors[0]["scenarios"], len(SCENARIOS))

    def test_a_game_with_no_time_is_reported_and_still_played(self) -> None:
        game = Match.objects.get(position_pool__name="E", name="E1 vs E2")
        game.time = None
        game.field = None
        game.save()

        report = dry_run(self.beach)

        for scenario in report["scenarios"]:
            self.assertIn("no_time", self.codes(scenario))
            self.assertEqual(scenario["games_played"], 124)

    def test_a_game_that_never_gets_teams_is_reported(self) -> None:
        # Seed 32 does not exist in a 31-team event, so this game can never fill.
        bracket = Match.objects.filter(bracket__name="25-28").first()
        assert bracket is not None
        Match.objects.create(
            tournament=self.beach,
            bracket_id=bracket.bracket_id,
            sequence_number=9,
            placeholder_seed_1=25,
            placeholder_seed_2=32,
            name="25 vs 32",
            time=parse_match_time("2027-01-10T18:00"),
            field=self.field,
        )

        report = dry_run(self.beach)

        for scenario in report["scenarios"]:
            self.assertIn("never_filled", self.codes(scenario))
            self.assertEqual(scenario["games_left"], 1)

    def test_a_live_tournament_plays_only_the_games_left(self) -> None:
        self.post("start")
        first = Match.objects.filter(pool__isnull=False).order_by("time", "id").first()
        assert first is not None
        self.score(first, 15, 10)
        before = self.saved_state()

        report = dry_run(self.beach)

        self.assertEqual(before, self.saved_state())
        for scenario in report["scenarios"]:
            self.assertEqual(scenario["games_played"], 123, scenario)
        self.assertIn("live", report["notes"][0].lower())

    def test_a_completed_tournament_is_refused(self) -> None:
        self.beach.status = Tournament.Status.COMPLETED
        self.beach.save()
        with self.assertRaises(ValueError):
            dry_run(self.beach)

    def test_a_scheduling_tournament_runs_like_a_draft(self) -> None:
        self.beach.status = Tournament.Status.SCHEDULING
        self.beach.save()
        self.assertTrue(dry_run(self.beach)["ok"])
        self.beach.refresh_from_db()
        self.assertEqual(self.beach.status, Tournament.Status.SCHEDULING)

    def test_the_api_runs_it_for_managers_only(self) -> None:
        response = self.client.post(f"/api/tournament/{self.beach.id}/dry-run")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json()["ok"])

        self.user.is_staff = False
        self.user.save()
        response = self.client.post(f"/api/tournament/{self.beach.id}/dry-run")
        self.assertIn(response.status_code, (401, 403))

    def test_the_agent_can_run_it_as_a_schedule_read(self) -> None:
        session = TournamentAgentSession.objects.create(
            user=self.user, tournament=self.beach, model_id=default_model_id()
        )
        ctx = ToolContext(session=session, tournament=self.beach)
        report = dispatch_tool(ctx, "dry_run_tournament", {})

        self.assertTrue(report["ok"], report)
        self.assertEqual(len(report["scenarios"]), len(SCENARIOS))
        self.assertNotIn("problems", report["scenarios"][0])
        self.assertIn("dry_run_tournament", SCHEDULE_READS)
        self.assertIn("dry_run_tournament", {d["function"]["name"] for d in TOOL_DEFINITIONS})

        self.beach.status = Tournament.Status.COMPLETED
        self.beach.save()
        self.assertIn("error", dispatch_tool(ctx, "dry_run_tournament", {}))
