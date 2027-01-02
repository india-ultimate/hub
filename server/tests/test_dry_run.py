import datetime
import json
from pathlib import Path
from time import monotonic
from typing import Any
from unittest.mock import patch

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, OperationalError, connection, models, transaction
from django.test import override_settings

from server.cache import store
from server.core.models import Team
from server.tests.base import ApiBaseTestCase, create_event, not_none
from server.tests.test_power_ranking_format import (
    BEACH_FIXTURES,
    BEACH_SHEET,
    PowerRankingFormatBase,
)
from server.tournament.dry_run import DRY_RUN_FAILED, SCENARIOS, _copy, _guards, _Run, dry_run
from server.tournament.models import (
    Bracket,
    CrossPool,
    Event,
    Match,
    Pool,
    PositionPool,
    SpiritScore,
    SwissRound,
    Tournament,
    TournamentField,
)
from server.tournament.utils import (
    build_bracket,
    build_pool,
    build_swiss_round,
    parse_match_time,
    populate_fixtures,
    start_tournament,
    update_match_score_and_results,
)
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

        # A short rest is a fact of the schedule: one line per pair of games,
        # counted in every run it happens, whichever team it hits.
        rests = [p for p in report["summary"] if p["code"] == "short_rest"]
        pairs = [tuple(p["match_ids"]) for p in rests]
        self.assertEqual(len(pairs), len(set(pairs)), pairs)
        self.assertIn(len(SCENARIOS), {p["scenarios"] for p in rests}, rests)
        self.assertTrue(all(p["message"].startswith("A team gets") for p in rests), rests)

    def test_the_same_tournament_gives_the_same_report(self) -> None:
        self.assertEqual(dry_run(self.beach), dry_run(self.beach))

    def test_a_game_due_before_its_teams_are_known_is_reported_and_still_played(self) -> None:
        final = Match.objects.get(bracket__name="1-8", placeholder_seed_1=1, placeholder_seed_2=2)
        final.time = parse_match_time("2027-01-10T06:00")
        final.save()

        report = dry_run(self.beach)

        self.assertFalse(report["ok"])
        for scenario in report["scenarios"]:
            late = [p for p in scenario["problems"] if p["code"] == "teams_not_known"]
            self.assertEqual([p["match_id"] for p in late], [final.id], scenario)
            self.assertIn("06:00", late[0]["message"])
            self.assertIn("the games that decide its teams are not over yet", late[0]["message"])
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
        bracket = not_none(Match.objects.filter(bracket__name="25-28").first())
        game = Match.objects.create(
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
            lines = [p for p in scenario["problems"] if p["match_id"] == game.id]
            # One line: its feeders are all over, so "not over yet" would be wrong.
            self.assertEqual([p["code"] for p in lines], ["never_filled"], scenario)
            self.assertNotIn("not over yet", lines[0]["message"])
            self.assertEqual(scenario["games_left"], 1)

    def test_a_live_tournament_plays_only_the_games_left(self) -> None:
        self.post("start")
        first = not_none(Match.objects.filter(pool__isnull=False).order_by("time", "id").first())
        self.score(first, 15, 10)
        before = self.saved_state()

        report = dry_run(self.beach)

        self.assertEqual(before, self.saved_state())
        for scenario in report["scenarios"]:
            self.assertEqual(scenario["games_played"], 123, scenario)
        self.assertIn("live", report["notes"][0].lower())
        # Each run is its own transaction, so a real score can land between runs.
        self.assertIn("later runs", report["notes"][0].lower())
        # It plays a copy, so real score entry never waits on it.
        self.assertNotIn("wait", report["notes"][0].lower())

    def test_a_run_plays_a_copy_and_only_reads_the_real_tournament(self) -> None:
        self.post("start")
        tournaments, events = Tournament.objects.count(), Event.objects.count()
        touched: list[int] = []
        score = update_match_score_and_results
        fill = populate_fixtures

        def spy_score(game: Match, score_1: int, score_2: int) -> bool:
            touched.append(game.tournament_id)
            return score(game, score_1, score_2)

        def spy_fill(tournament_id: int) -> None:
            touched.append(tournament_id)
            fill(tournament_id)

        with (
            patch("server.tournament.dry_run.update_match_score_and_results", spy_score),
            patch("server.tournament.dry_run.populate_fixtures", spy_fill),
        ):
            report = dry_run(self.beach)

        self.assertTrue(report["ok"], report["summary"])
        self.assertTrue(touched)
        # Scoring and filling lock the tournament they get: never the real one.
        self.assertNotIn(self.beach.id, touched)
        self.assertEqual(Tournament.objects.count(), tournaments)
        self.assertEqual(Event.objects.count(), events)

    def test_the_copy_matches_the_tournament_field_by_field(self) -> None:
        self.post("start")
        first = not_none(Match.objects.filter(pool__isnull=False).order_by("time", "id").first())
        self.score(first, 15, 10)
        first.spirit_score_team_1 = SpiritScore.objects.create(
            rules=2, fouls=2, fair=2, positive=2, communication=2, total=10
        )
        first.save()
        links = ("tournament", "pool", "cross_pool", "bracket", "position_pool", "swiss_round")

        def values(row: models.Model, skip: tuple[str, ...] = ()) -> dict[str, Any]:
            return {
                f.attname: getattr(row, f.attname)
                for f in type(row)._meta.concrete_fields
                if not f.primary_key and f.name not in skip and not f.one_to_one
            }

        def stages(tournament: Tournament) -> list[Any]:
            return [
                sorted(
                    json.dumps(values(row, ("tournament",)), sort_keys=True, default=str)
                    for row in model.objects.filter(tournament=tournament)
                )
                for model in (Pool, CrossPool, Bracket, PositionPool, SwissRound, TournamentField)
            ]

        self.beach.refresh_from_db()
        with transaction.atomic():
            copy, real = _copy(self.beach)

            self.assertNotEqual(copy.pk, self.beach.pk)
            self.assertEqual(values(copy, ("event",)), values(self.beach, ("event",)))
            self.assertEqual(
                values(copy.event, ("ultimate_central_id",)),
                values(self.beach.event, ("ultimate_central_id",)),
            )
            self.assertEqual(set(copy.teams.all()), set(self.beach.teams.all()))
            self.assertEqual(stages(copy), stages(self.beach))
            games = Match.objects.filter(tournament=self.beach)
            self.assertEqual(sorted(real.values()), sorted(games.values_list("id", flat=True)))
            for game in Match.objects.filter(tournament=copy):
                original = Match.objects.get(pk=real[game.pk])
                self.assertEqual(
                    values(game, (*links, "field")), values(original, (*links, "field"))
                )
                for link in (*links[1:], "field"):
                    mine, theirs = getattr(game, link), getattr(original, link)
                    self.assertEqual(mine is None, theirs is None, link)
                    if mine is not None:
                        self.assertEqual(mine.tournament_id, copy.pk, link)
                        self.assertEqual(
                            mine.name if hasattr(mine, "name") else None,
                            theirs.name if hasattr(theirs, "name") else None,
                        )
                for f in Match._meta.concrete_fields:
                    if f.one_to_one and getattr(original, f.attname) is not None:
                        # The copy gets its own row: a one-to-one can't be shared.
                        self.assertNotEqual(getattr(game, f.attname), getattr(original, f.attname))
                        self.assertEqual(
                            values(getattr(game, f.name)), values(getattr(original, f.name))
                        )
            transaction.set_rollback(True)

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
        self.assertEqual(report["summary_total"], len(report["summary"]))
        self.assertIn("dry_run_tournament", SCHEDULE_READS)
        definition = next(
            d["function"] for d in TOOL_DEFINITIONS if d["function"]["name"] == "dry_run_tournament"
        )
        # It plays a copy, so it is safe mid-event and never holds real score entry.
        self.assertIn("safe on a live tournament", definition["description"])
        self.assertNotIn("score entry waits", definition["description"])
        playbook = (
            Path(__file__).parents[1] / "tournament_agent/skills/scheduling_playbook.md"
        ).read_text()
        self.assertIn("safe on a live tournament", playbook)
        self.assertNotIn("score entry waits", playbook)

        self.beach.status = Tournament.Status.COMPLETED
        self.beach.save()
        self.assertIn("error", dispatch_tool(ctx, "dry_run_tournament", {}))


class SmallTournaments(ApiBaseTestCase):
    """Small hand-built tournaments for the edges the Beach sheet does not hit."""

    def setUp(self) -> None:
        super().setUp()
        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)

    def make(self, teams: int, status: str = Tournament.Status.SCHEDULING) -> Tournament:
        tournament = Tournament.objects.create(event=create_event(f"Small {teams}"), status=status)
        tournament.teams.add(*(Team.objects.create(name=f"T{n}") for n in range(1, teams + 1)))
        tournament.refresh_from_db()
        self.field = TournamentField.objects.create(name="F1", tournament=tournament)
        return tournament

    def place(self, games: list[Match], start: str, every: int, field: TournamentField) -> None:
        base = parse_match_time(start)
        for i, game in enumerate(games):
            game.time = base + datetime.timedelta(minutes=every * i)
            game.field, game.duration_mins = field, 45
            game.save()

    def four_team_pool_and_bracket(self, status: str = Tournament.Status.SCHEDULING) -> Tournament:
        tournament = self.make(4, status)
        build_pool(tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4])
        build_bracket(tournament, name="1-4", sequence_number=1)
        games = Match.objects.filter(tournament=tournament).order_by("sequence_number", "id")
        pool = [g for g in games if g.pool_id]
        self.place(pool + [g for g in games if g.bracket_id], "2027-02-06T07:00", 60, self.field)
        return tournament


class TestDryRunSmall(SmallTournaments):
    """The edges of the report itself."""

    def test_a_bracket_fed_by_a_finished_pool_is_not_flagged(self) -> None:
        # Pool B ends 10:20, A3 vs A4 runs 11:35-12:20, the first 5-8 semi is at 12:05.
        tournament = self.make(8)
        field_2 = TournamentField.objects.create(name="F2", tournament=tournament)
        build_pool(tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4])
        build_pool(tournament, name="B", sequence_number=2, seeding=[5, 6, 7, 8])
        build_bracket(tournament, name="1-4", sequence_number=1)
        build_bracket(tournament, name="5-8", sequence_number=2)

        def stage(**where: Any) -> list[Match]:
            return list(Match.objects.filter(tournament=tournament, **where).order_by("id"))

        self.place(stage(pool__name="A"), "2027-02-06T07:00", 55, self.field)
        self.place(stage(pool__name="B"), "2027-02-06T05:00", 55, field_2)
        lower = list(
            Match.objects.filter(tournament=tournament, bracket__name="5-8").order_by(
                "sequence_number", "id"
            )
        )
        self.place(lower, "2027-02-06T12:05", 55, field_2)
        self.place(
            list(
                Match.objects.filter(tournament=tournament, bracket__name="1-4").order_by(
                    "sequence_number", "id"
                )
            ),
            "2027-02-06T13:20",
            55,
            self.field,
        )

        report = dry_run(tournament)

        # Hub fills a first-round bracket game as soon as the pool feeding its
        # seeds is done, so the 12:05 semi has its teams even though A3 vs A4 is
        # still on: the static stage-order check would wrongly call this an error.
        self.assertTrue(report["ok"], report["summary"])

    def test_a_game_that_starts_before_its_feeders_end_is_reported(self) -> None:
        # 90-minute pool games two hours apart, the semis on another field 30
        # minutes after the last one starts: it is still on, so no semi has teams.
        tournament = self.make(4)
        build_pool(tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4])
        build_bracket(tournament, name="1-4", sequence_number=1)
        games = list(Match.objects.filter(tournament=tournament).order_by("sequence_number", "id"))
        field_2 = TournamentField.objects.create(name="F2", tournament=tournament)
        self.place([g for g in games if g.pool_id], "2027-02-06T07:00", 120, self.field)
        self.place([g for g in games if g.bracket_id], "2027-02-06T17:30", 120, field_2)
        Match.objects.filter(pool__isnull=False).update(duration_mins=90)
        semi = min((g for g in games if g.bracket_id), key=lambda g: (g.sequence_number, g.id))

        report = dry_run(tournament)

        self.assertFalse(report["ok"])
        for scenario in report["scenarios"]:
            late = [p["match_id"] for p in scenario["problems"] if p["code"] == "teams_not_known"]
            self.assertIn(semi.id, late, scenario)
            self.assertEqual(scenario["games_left"], 0, scenario)

    def test_a_short_rest_is_one_line_per_pair_counted_once_per_run(self) -> None:
        tournament = self.make(4)
        build_pool(tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4])
        build_bracket(tournament, name="1-2", sequence_number=1)
        pool = list(Match.objects.filter(tournament=tournament, pool__isnull=False).order_by("id"))
        # The 1 vs 2 pool game last, so the final is a rematch an hour later: both
        # teams get a short rest between the same two games.
        pool.sort(key=lambda g: {g.placeholder_seed_1, g.placeholder_seed_2} == {1, 2})
        final = list(Match.objects.filter(tournament=tournament, bracket__isnull=False))
        self.place(pool + final, "2027-02-06T07:00", 60, self.field)

        report = dry_run(tournament)

        rests = [p for p in report["summary"] if p["code"] == "short_rest"]
        self.assertTrue(rests, report["summary"])
        for problem in report["summary"]:
            self.assertLessEqual(problem["scenarios"], len(SCENARIOS), problem)
        pairs = [tuple(p["match_ids"]) for p in rests]
        self.assertEqual(len(pairs), len(set(pairs)), rests)
        rematch = next(p for p in rests if "Finals" in p["matches"])
        self.assertTrue(rematch["message"].startswith("A team gets"), rematch)

    def test_no_internal_key_reaches_the_report(self) -> None:
        # A short rest and a crash both carry wording for the merged line only.
        tournament = self.make(4)
        build_pool(tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4])
        build_bracket(tournament, name="1-2", sequence_number=1)
        pool = list(Match.objects.filter(tournament=tournament, pool__isnull=False).order_by("id"))
        pool.sort(key=lambda g: {g.placeholder_seed_1, g.placeholder_seed_2} == {1, 2})
        final = list(Match.objects.filter(tournament=tournament, bracket__isnull=False))
        self.place(pool + final, "2027-02-06T07:00", 60, self.field)

        def score(game: Match, score_1: int, score_2: int) -> bool:
            if game.name == final[0].name:  # the run plays a copy
                raise KeyError(9)
            return update_match_score_and_results(game, score_1, score_2)

        with (
            patch("server.tournament.dry_run.update_match_score_and_results", score),
            self.assertLogs("server.tournament.dry_run", "ERROR"),
        ):
            report = dry_run(tournament)

        codes = {p["code"] for p in report["summary"]}
        self.assertLessEqual({"short_rest", "crashed"}, codes, report["summary"])
        for scenario in report["scenarios"]:
            for problem in scenario["problems"]:
                self.assertFalse({"any_team", "any_run"} & problem.keys(), problem)
        for line in report["summary"]:
            self.assertFalse({"team", "any_team", "any_run"} & line.keys(), line)

    def test_a_game_with_no_name_is_named_by_its_id(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        bracket = list(
            Match.objects.filter(tournament=tournament, bracket__isnull=False).order_by("id")
        )
        early, untimed = bracket[0], bracket[-1]
        Match.objects.filter(id=early.id).update(
            name=None, time=parse_match_time("2027-02-06T06:00")
        )
        Match.objects.filter(id=untimed.id).update(name=None, time=None)

        report = dry_run(tournament)

        messages = {p["match_id"]: p["message"] for p in report["scenarios"][0]["problems"]}
        self.assertTrue(messages[early.id].startswith(f"match {early.id} ("), messages)
        self.assertEqual(messages[untimed.id], f"match {untimed.id} has no time yet.")

    def test_a_short_rest_lists_unnamed_games_by_their_real_ids(self) -> None:
        tournament = self.make(4)
        build_pool(tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4])
        build_bracket(tournament, name="1-2", sequence_number=1)
        pool = list(Match.objects.filter(tournament=tournament, pool__isnull=False).order_by("id"))
        pool.sort(key=lambda g: {g.placeholder_seed_1, g.placeholder_seed_2} == {1, 2})
        final = list(Match.objects.filter(tournament=tournament, bracket__isnull=False))
        self.place(pool + final, "2027-02-06T07:00", 60, self.field)
        Match.objects.filter(tournament=tournament).update(name=None)

        report = dry_run(tournament)

        rests = [p for p in report["summary"] if p["code"] == "short_rest"]
        self.assertTrue(rests, report["summary"])
        for rest in rests:
            self.assertEqual(rest["matches"], [f"match {i}" for i in rest["match_ids"]], rest)

    def test_close_games_go_the_same_way_whatever_ids_the_copy_gets(self) -> None:
        # Postgres never hands ids back after a rollback, so each test's copy gets new ones.
        tournament = self.four_team_pool_and_bracket()
        played: list[list[tuple[str, int, int]]] = []

        def score(game: Match, score_1: int, score_2: int) -> bool:
            played[-1].append((f"{game.name} {game.sequence_number}", score_1, score_2))
            return update_match_score_and_results(game, score_1, score_2)

        with patch("server.tournament.dry_run.update_match_score_and_results", score):
            played.append([])
            dry_run(tournament)
            other = self.make(2)
            build_pool(other, name="B", sequence_number=1, seeding=[1, 2])  # one game
            played.append([])
            dry_run(tournament)

        self.assertTrue(played[0])
        self.assertEqual(played[0], played[1])

    def test_a_game_with_no_name_that_never_fills_is_named_by_its_id(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        start_tournament(tournament)
        broken = not_none(
            Match.objects.filter(tournament=tournament, pool__isnull=False).order_by("time").last()
        )
        Match.objects.filter(id=broken.id).update(name=None, team_2=None)

        report = dry_run(tournament)

        for scenario in report["scenarios"]:
            for problem in scenario["problems"]:
                self.assertFalse(problem["message"].startswith("None"), problem)

    def test_a_timed_game_with_no_field_is_a_warning(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        final = Match.objects.filter(tournament=tournament, bracket__isnull=False).latest("id")
        Match.objects.filter(id=final.id).update(field=None)

        report = dry_run(tournament)

        for scenario in report["scenarios"]:
            line = next(p for p in scenario["problems"] if p["code"] == "no_field")
            self.assertEqual(line["match_id"], final.id)
            self.assertEqual(line["severity"], "warning")
            self.assertRegex(
                line["message"],
                r"^.+ \(\w{3} \d{2} \w{3} \d{2}:\d{2}\) has no field yet, so Hub "
                r"cannot check it for clashes or short rests\.$",
            )
            self.assertEqual(scenario["games_left"], 0, scenario)

    def test_many_timed_games_with_no_field_share_one_line(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        Match.objects.filter(tournament=tournament).update(field=None)
        games = Match.objects.filter(tournament=tournament).count()

        report = dry_run(tournament)

        lines = [p for p in report["summary"] if p["code"] == "no_field"]
        self.assertEqual(len(lines), 1, lines)
        self.assertEqual(len(lines[0]["match_ids"]), games)
        self.assertRegex(
            lines[0]["message"],
            rf"^{games} games have a time but no field yet \(.+ and {games - 3} more\), so "
            r"Hub cannot check them for clashes or short rests\.$",
        )

    def test_a_swiss_group_with_a_bye_plays_through_and_saves_nothing(self) -> None:
        tournament = self.make(5)
        build_swiss_round(
            tournament, name="Swiss", sequence_number=1, seeding=[1, 2, 3, 4, 5], num_rounds=3
        )
        games = list(Match.objects.filter(tournament=tournament).order_by("sequence_number", "id"))
        self.assertTrue(games)
        self.place(games, "2027-02-06T07:00", 60, self.field)

        report = dry_run(tournament)

        self.assertTrue(report["ok"], report["summary"])
        for scenario in report["scenarios"]:
            self.assertEqual(scenario["games_left"], 0, scenario)
        tournament.refresh_from_db()
        self.assertEqual(tournament.status, Tournament.Status.SCHEDULING)
        self.assertFalse(
            Match.objects.filter(tournament=tournament, status=Match.Status.COMPLETED).exists()
        )

    def test_a_tournament_with_no_games_is_refused_in_plain_words(self) -> None:
        tournament = self.make(4)
        with self.assertRaisesMessage(ValueError, "Nothing to play yet"):
            dry_run(tournament)
        response = self.client.post(f"/api/tournament/{tournament.id}/dry-run")
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn("Nothing to play yet", response.json()["message"])

    def test_a_draft_tournament_with_games_runs(self) -> None:
        tournament = self.four_team_pool_and_bracket(Tournament.Status.DRAFT)
        report = dry_run(tournament)
        self.assertTrue(report["ok"], report["summary"])
        tournament.refresh_from_db()
        self.assertEqual(tournament.status, Tournament.Status.DRAFT)

    def test_an_unexpected_error_is_a_plain_400(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        with patch("server.tournament.dry_run.start_tournament", side_effect=TypeError("boom")):
            response = self.client.post(f"/api/tournament/{tournament.id}/dry-run")
        self.assertEqual(response.status_code, 400, response.content)
        self.assertNotIn("boom", response.json()["message"])

    def test_a_scheduled_game_missing_a_team_is_named(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        start_tournament(tournament)
        broken = not_none(
            Match.objects.filter(tournament=tournament, pool__isnull=False).order_by("time").last()
        )
        broken.team_2 = None
        broken.save()

        report = dry_run(tournament)

        self.assertFalse(report["ok"])
        for scenario in report["scenarios"]:
            named = {p["match_id"] for p in scenario["problems"] if p["severity"] == "error"}
            self.assertIn(broken.id, named, scenario)
            self.assertGreaterEqual(scenario["games_left"], 1, scenario)
            late = next(p for p in scenario["problems"] if p["match_id"] == broken.id)
            self.assertIn("has only one team", late["message"])

    def test_a_run_that_breaks_part_way_counts_the_games_left(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        third = Match.objects.filter(tournament=tournament, pool__isnull=False).order_by("time")[2]

        def score(game: Match, score_1: int, score_2: int) -> bool:
            if game.name == third.name:  # the run plays a copy
                raise KeyError(9)
            return update_match_score_and_results(game, score_1, score_2)

        with (
            patch("server.tournament.dry_run.update_match_score_and_results", score),
            self.assertLogs("server.tournament.dry_run", "ERROR") as logs,
        ):
            report = dry_run(tournament)

        self.assertIn("KeyError", "\n".join(logs.output))
        games = Match.objects.filter(tournament=tournament).count()
        for scenario in report["scenarios"]:
            self.assertEqual(scenario["games_played"], 2, scenario)
            self.assertEqual(scenario["games_left"], games - 2, scenario)
            self.assertEqual(scenario["placed"], 0, scenario)
            codes = [p["code"] for p in scenario["problems"]]
            self.assertNotIn("not_completed", codes)
            self.assertNotIn("not_placed", codes)
            crash = next(p for p in scenario["problems"] if p["code"] == "crashed")
            self.assertRegex(
                crash["message"],
                rf"^Hub could not score {third.name} \(\d+-\d+\)\. Tell the Hub team: "
                r"this would break during the tournament\.$",
            )

    def test_a_late_game_is_scored_a_full_game_after_its_teams_arrive(self) -> None:
        # The pool ends 12:45, the semis are due 12:30 (late), the final and 3rd
        # place at 13:00: the semis cannot end before 13:30, so those are late too.
        tournament = self.make(4)
        build_pool(tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4])
        build_bracket(tournament, name="1-4", sequence_number=1)
        fields = [
            self.field,
            *(TournamentField.objects.create(name=f"F{n}", tournament=tournament) for n in (2, 3)),
        ]
        games = list(Match.objects.filter(tournament=tournament).order_by("sequence_number", "id"))
        self.place([g for g in games if g.pool_id], "2027-02-06T07:00", 60, self.field)
        bracket = [g for g in games if g.bracket_id]
        semis = [g for g in bracket if g.sequence_number == 1]
        later = [g for g in bracket if g.sequence_number > 1]
        for i, game in enumerate(semis):
            self.place([game], "2027-02-06T12:30", 0, fields[i + 1])
        for i, game in enumerate(later):
            self.place([game], "2027-02-06T13:00", 0, fields[i + 1])

        report = dry_run(tournament)

        errors = {p["match_id"] for p in report["summary"] if p["code"] == "teams_not_known"}
        self.assertEqual(errors, {g.id for g in bracket}, report["summary"])

    def test_a_database_error_while_scoring_is_undone_before_the_report(self) -> None:
        # On Postgres a database error aborts the whole transaction unless scoring
        # has its own savepoint, and then no report could be built after it.
        tournament = self.four_team_pool_and_bracket()
        third = Match.objects.filter(tournament=tournament, pool__isnull=False).order_by("time")[2]

        copied: list[int] = []

        def score(game: Match, score_1: int, score_2: int) -> bool:
            if game.name == third.name:  # the run plays a copy
                copied.append(game.id)
                Match.objects.filter(pk=game.id).update(status=Match.Status.COMPLETED)
                raise IntegrityError("duplicate key value violates unique constraint")
            return update_match_score_and_results(game, score_1, score_2)

        at_finish = []
        real_finish = _Run.finish

        def finish(run: _Run, games_left: int, broke: bool) -> dict[str, Any]:
            at_finish.append(Match.objects.get(pk=copied[-1]).status)
            return real_finish(run, games_left, broke)

        with (
            patch("server.tournament.dry_run.update_match_score_and_results", score),
            patch.object(_Run, "finish", finish),
            self.assertLogs("server.tournament.dry_run", "ERROR") as logs,
        ):
            report = dry_run(tournament)

        # The log names the real tournament, not the copy it played.
        self.assertIn(f"of tournament {tournament.id}: ", logs.output[0])

        self.assertEqual(at_finish, [Match.Status.SCHEDULED] * len(SCENARIOS))
        crashes = [p for p in report["summary"] if p["code"] == "crashed"]
        self.assertEqual([p["match_id"] for p in crashes], [third.id], report["summary"])
        # The runs scored this game differently, so the line gives no one score.
        self.assertTrue(
            crashes[0]["message"].startswith(f"Hub could not score {third.name}. Tell"), crashes
        )
        # It hit every run, so the line says so instead of naming all of them.
        self.assertTrue(crashes[0]["message"].endswith(f" Runs: all {len(SCENARIOS)}."), crashes)

    def test_a_game_scored_meanwhile_is_not_counted_as_played(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        third = Match.objects.filter(tournament=tournament, pool__isnull=False).order_by("time")[2]

        def score(game: Match, score_1: int, score_2: int) -> bool:
            if game.name == third.name:  # the run plays a copy
                # Someone else's score landed first: Hub keeps theirs and says False.
                update_match_score_and_results(game, score_1, score_2)
                return False
            return update_match_score_and_results(game, score_1, score_2)

        with patch("server.tournament.dry_run.update_match_score_and_results", score):
            report = dry_run(tournament)

        games = Match.objects.filter(tournament=tournament).count()
        for scenario in report["scenarios"]:
            self.assertEqual(scenario["games_played"], games - 1, scenario)
            self.assertEqual(scenario["games_left"], 0, scenario)
        self.assertTrue(report["ok"], report["summary"])

    def test_pairs_of_games_with_the_same_names_are_separate_lines(self) -> None:
        # Names repeat ("Quarter Finals" four times), so a short rest is keyed on the
        # games themselves and says when and where each one is.
        tournament = self.four_team_pool_and_bracket()
        Match.objects.filter(tournament=tournament, pool__isnull=False).update(name="Pool A")

        report = dry_run(tournament)

        rests = [
            p
            for p in report["summary"]
            if p["code"] == "short_rest" and p["matches"] == ["Pool A", "Pool A"]
        ]
        self.assertGreaterEqual(len(rests), 2, report["summary"])
        self.assertEqual(len({p["message"] for p in rests}), len(rests), rests)
        for problem in rests:
            self.assertRegex(
                problem["message"],
                r"between Pool A \(\w{3} \d\d \w{3} \d\d:\d\d, F1\) and Pool A \(\w{3} ",
            )

    def test_a_clash_says_the_two_games_overlap(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        pool = list(
            Match.objects.filter(tournament=tournament, pool__isnull=False).order_by("time", "id")
        )
        first = pool[0]
        other = next(
            g for g in pool[1:] if {g.team_1_id, g.team_2_id} & {first.team_1_id, first.team_2_id}
        )
        other.time = not_none(first.time) + datetime.timedelta(minutes=30)
        other.field = TournamentField.objects.create(name="F2", tournament=tournament)
        other.save()

        report = dry_run(tournament)

        clash = next(
            p
            for p in report["summary"]
            if p["code"] == "double_booked" and set(p["match_ids"]) == {first.id, other.id}
        )
        self.assertRegex(
            clash["message"],
            r"^A team plays .+ \(Sat 06 Feb 07:00, F1\) and .+ \(Sat 06 Feb 07:30, F2\), "
            r"which overlap\. Teams hit: ",
        )

    def test_fill_crashes_after_different_games_stay_separate(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        calls = []

        # Run 1 breaks after its second game, runs 2 and 3 after their third.
        def fill(tournament_id: int) -> None:
            calls.append(tournament_id)
            if len(calls) in (2, 5, 8):
                raise KeyError(9)
            populate_fixtures(tournament_id)

        with (
            patch("server.tournament.dry_run.populate_fixtures", fill),
            self.assertLogs("server.tournament.dry_run", "ERROR"),
        ):
            report = dry_run(tournament)

        crashes = [p for p in report["summary"] if p["code"] == "crashed"]
        self.assertEqual(sorted(p["scenarios"] for p in crashes), [1, 2], crashes)
        both = max(crashes, key=lambda p: p["scenarios"])
        self.assertIn(SCENARIOS[1].label, both["message"])
        self.assertIn(SCENARIOS[2].label, both["message"])
        self.assertNotIn(SCENARIOS[0].label, both["message"])

    def test_a_clash_already_played_on_a_live_event_is_not_judged(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        start_tournament(tournament)
        pool = list(
            Match.objects.filter(tournament=tournament, pool__isnull=False).order_by("time", "id")
        )
        first = pool[0]
        other = next(
            g for g in pool[1:] if {g.team_1_id, g.team_2_id} & {first.team_1_id, first.team_2_id}
        )
        other.time = first.time
        other.field = TournamentField.objects.create(name="F2", tournament=tournament)
        other.save()
        update_match_score_and_results(first, 15, 10)
        update_match_score_and_results(other, 15, 10)

        report = dry_run(tournament)

        self.assertEqual(
            [p for p in report["summary"] if {first.id, other.id} <= set(p.get("match_ids", ()))],
            [],
        )
        self.assertTrue(report["ok"], report["summary"])


LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


class TestDryRunGuards(SmallTournaments):
    """What keeps a test from slowing the real event: one at a time, time limits, a log."""

    @override_settings(CACHES=LOCMEM)
    def test_a_second_test_of_the_same_tournament_is_refused_until_the_first_ends(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        inner: list[str] = []
        real_run = _Run.run

        def run(self_run: _Run) -> dict[str, Any]:
            if not inner:
                inner.append("started")
                try:
                    dry_run(tournament)
                    inner.append("ran")
                except ValueError as error:
                    inner.append(str(error))
            return real_run(self_run)

        with patch.object(_Run, "run", run):
            dry_run(tournament)

        self.assertEqual(
            inner,
            [
                "started",
                "A test of this tournament is already running. Try again in a couple of minutes.",
            ],
        )
        dry_run(tournament)  # the first one ended, so this one runs

    @override_settings(CACHES=LOCMEM)
    def test_a_test_that_crashes_lets_the_next_one_run(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        with (
            patch("server.tournament.dry_run._copy", side_effect=RuntimeError("boom")),
            self.assertRaises(RuntimeError),
        ):
            dry_run(tournament)
        dry_run(tournament)

    def test_postgres_limits_each_run_and_reads_one_snapshot_when_it_can(self) -> None:
        limits = ["SET LOCAL lock_timeout = '2s'", "SET LOCAL statement_timeout = '30s'"]
        self.assertEqual(_guards(outermost=False), limits)
        # SET TRANSACTION must come first, and only a real transaction can take it.
        self.assertEqual(
            _guards(outermost=True), ["SET TRANSACTION ISOLATION LEVEL REPEATABLE READ", *limits]
        )

    def test_every_run_sets_the_limits_on_postgres(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        sent: list[str] = []

        def postgres_only(execute: Any, sql: str, params: Any, many: bool, context: Any) -> Any:
            if sql.startswith("SET "):
                sent.append(sql)  # SQLite cannot run these
                return None
            return execute(sql, params, many, context)

        with (
            patch.object(connection, "vendor", "postgresql"),
            connection.execute_wrapper(postgres_only),
        ):
            dry_run(tournament)

        # Tests run inside a transaction, so each run is a savepoint and keeps its isolation.
        self.assertEqual(sent, _guards(outermost=False) * len(SCENARIOS))

    def test_each_test_logs_how_long_it_took(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        with self.assertLogs("server.tournament.dry_run", "INFO") as logs:
            dry_run(tournament)
        self.assertTrue(
            any(
                f"Dry run of tournament {tournament.id}: 8 runs in " in line for line in logs.output
            ),
            logs.output,
        )

    @override_settings(CACHES=LOCMEM)
    def test_the_lock_is_let_go_even_while_the_cache_is_paused(self) -> None:
        # One slow cache call pauses every later one; the lock must still go.
        tournament = self.four_team_pool_and_bracket()
        real_run = _Run.run

        def run(self_run: _Run) -> dict[str, Any]:
            store._state["down_until"] = monotonic() + 60
            return real_run(self_run)

        try:
            with patch.object(_Run, "run", run):
                dry_run(tournament)
        finally:
            store._state["down_until"] = 0
        self.assertIsNone(cache.get(f"dry-run:{tournament.id}"))

    def test_the_agent_hears_plain_words_when_the_database_gives_up(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        session = TournamentAgentSession.objects.create(
            user=self.user, tournament=tournament, model_id=default_model_id()
        )
        ctx = ToolContext(session=session, tournament=tournament)
        with (
            patch(
                "server.tournament.dry_run._copy",
                side_effect=OperationalError("canceling statement due to lock timeout"),
            ),
            self.assertLogs("server.tournament_agent.tools.reads", "ERROR") as logs,
        ):
            report = dispatch_tool(ctx, "dry_run_tournament", {})

        self.assertEqual(report["error"], DRY_RUN_FAILED, report)
        self.assertIn(str(tournament.id), logs.output[0])

    @override_settings(CACHES=LOCMEM)
    def test_a_test_that_outlives_its_lock_leaves_the_next_ones_lock_alone(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        key = f"dry-run:{tournament.id}"
        self.addCleanup(cache.delete, key)  # the test cache outlives this test
        real_run = _Run.run

        def run(self_run: _Run) -> dict[str, Any]:
            cache.set(key, "the next test")  # this one's lock ran out and another took it
            return real_run(self_run)

        with patch.object(_Run, "run", run):
            dry_run(tournament)
        self.assertEqual(cache.get(key), "the next test")

    def test_the_database_giving_up_mid_run_is_not_blamed_on_the_schedule(self) -> None:
        tournament = self.four_team_pool_and_bracket()

        def score(game: Match, score_1: int, score_2: int) -> bool:
            raise OperationalError("canceling statement due to statement timeout")

        with (
            patch("server.tournament.dry_run.update_match_score_and_results", score),
            self.assertLogs("server.api", "ERROR"),
        ):
            response = self.client.post(f"/api/tournament/{tournament.id}/dry-run")

        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(response.json()["message"], DRY_RUN_FAILED)

    def test_only_the_tests_own_refusals_reach_staff_word_for_word(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        session = TournamentAgentSession.objects.create(
            user=self.user, tournament=tournament, model_id=default_model_id()
        )
        ctx = ToolContext(session=session, tournament=tournament)
        inner = ValueError("Cannot start a tournament that already has match scores")
        with (
            patch("server.tournament.dry_run._copy", side_effect=inner),
            self.assertLogs("server", "ERROR"),
        ):
            response = self.client.post(f"/api/tournament/{tournament.id}/dry-run")
            report = dispatch_tool(ctx, "dry_run_tournament", {})

        self.assertEqual(response.json()["message"], DRY_RUN_FAILED)
        self.assertEqual(report["error"], DRY_RUN_FAILED)
        Match.objects.filter(tournament=tournament).delete()
        response = self.client.post(f"/api/tournament/{tournament.id}/dry-run")
        self.assertEqual(
            response.json()["message"], "Nothing to play yet: add stages and games first."
        )

    def test_scores_on_a_tournament_not_yet_started_are_refused_in_plain_words(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        Match.objects.filter(tournament=tournament, pool__isnull=False).update(score_team_1=5)
        response = self.client.post(f"/api/tournament/{tournament.id}/dry-run")
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(
            response.json()["message"],
            "Some games already have scores, but the tournament hasn't started, so Hub "
            "can't play it from the start. Clear those scores, then run the test.",
        )

    def test_a_pool_that_no_longer_matches_the_seeding_is_refused_in_plain_words(self) -> None:
        tournament = self.four_team_pool_and_bracket()
        gone = Team.objects.create(name="Gone")
        pool = Pool.objects.get(tournament=tournament)
        pool.initial_seeding = {**pool.initial_seeding, "4": gone.id}
        pool.save()
        response = self.client.post(f"/api/tournament/{tournament.id}/dry-run")
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(
            response.json()["message"],
            "Pool A uses a team that is no longer in the tournament (seed 4). "
            "Edit or delete the pool, then run the test.",
        )
