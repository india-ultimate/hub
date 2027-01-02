"""What staff can do in the classic tournament manager, they can ask the agent for."""

from __future__ import annotations

from typing import Any
from unittest import mock

from django.db import IntegrityError, connection
from django.db.models import QuerySet
from django.test import TestCase

from server.core.models import User
from server.tests.base import ApiBaseTestCase
from server.tests.test_seed_source import make
from server.tournament import utils
from server.tournament.models import CrossPool, Match, SwissRound, Tournament, TournamentField
from server.tournament_agent.catalog import default_model_id
from server.tournament_agent.domain.phase import Phase
from server.tournament_agent.models import AgentProposal, TournamentAgentSession
from server.tournament_agent.policy import tools_for
from server.tournament_agent.services.proposals import ProposalApplyError, apply_proposal
from server.tournament_agent.tools import HANDLERS
from server.tournament_agent.tools.context import ToolContext


class SwissRerunTests(TestCase):
    def setUp(self) -> None:
        self.tournament = make(8)
        TournamentField.objects.create(tournament=self.tournament, name="Field 1")
        self.swiss = utils.build_swiss_round(
            self.tournament, name="A", sequence_number=1, seeding=list(range(1, 9)), num_rounds=3
        )
        user = User.objects.create(username="staff-parity", is_staff=True)
        session = TournamentAgentSession.objects.create(
            user=user, tournament=self.tournament, model_id=default_model_id()
        )
        self.ctx = ToolContext(session=session, tournament=self.tournament)

    def _start(self) -> None:
        utils.start_tournament(self.tournament)
        self.tournament.refresh_from_db()
        self.swiss.refresh_from_db()

    def _call(self, **kwargs: Any) -> dict[str, Any]:
        return HANDLERS["propose_rerun_swiss_round"](self.ctx, **kwargs)

    def _ranks(self) -> dict[str, int]:
        self.swiss.refresh_from_db()
        return {team: row["rank"] for team, row in self.swiss.results.items()}

    def test_a_rerun_puts_scrambled_ranks_right(self) -> None:
        self._start()
        # Distinct goal differences decide the order, so lots never come into it.
        results = self.swiss.results
        by_diff = sorted(results, key=lambda team: results[team]["rank"])
        for place, team in enumerate(by_diff):
            results[team]["GF"] = 20 - place
            results[team]["rank"] = len(results) - place  # scrambled: worst first
        SwissRound.objects.filter(pk=self.swiss.pk).update(results=results)
        right = {team: place for place, team in enumerate(by_diff, start=1)}
        self.assertNotEqual(self._ranks(), right)

        result = self._call(swiss_round_id=self.swiss.id)
        self.assertIn("Rerun", result["summary"])
        apply_proposal(AgentProposal.objects.get(id=result["proposal_id"]))

        self.assertEqual(self._ranks(), right)

    def test_refused_before_the_tournament_starts(self) -> None:
        result = self._call(swiss_round_id=self.swiss.id)

        self.assertIn("once the tournament has started", result["error"])
        self.assertFalse(AgentProposal.objects.exists())

    def test_refused_for_another_tournaments_round(self) -> None:
        self._start()
        other = make(4)
        theirs = utils.build_swiss_round(
            other, name="B", sequence_number=1, seeding=[1, 2, 3, 4], num_rounds=2
        )

        result = self._call(swiss_round_id=theirs.id)

        self.assertIn("No Swiss group", result["error"])
        self.assertFalse(AgentProposal.objects.exists())

    def test_refused_once_every_round_is_finished(self) -> None:
        self._start()
        pending = self._call(swiss_round_id=self.swiss.id)
        Match.objects.filter(swiss_round=self.swiss).update(status=Match.Status.COMPLETED)

        result = self._call(swiss_round_id=self.swiss.id)

        self.assertIn("every round of Swiss group A is finished", result["error"])
        with self.assertRaisesMessage(ProposalApplyError, "is finished"):
            apply_proposal(AgentProposal.objects.get(id=pending["proposal_id"]))

    def test_offered_only_while_live(self) -> None:
        self.assertIn("propose_rerun_swiss_round", tools_for(Phase.LIVE))
        self.assertNotIn("propose_rerun_swiss_round", tools_for(Phase.NO_STAGES))
        self.assertEqual(self.tournament.status, Tournament.Status.SCHEDULING)


class CreateMatchTests(ApiBaseTestCase):
    """One match added by hand, from the classic manager or the agent."""

    def setUp(self) -> None:
        super().setUp()
        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)
        self.tournament = make(8)
        self.field = TournamentField.objects.create(tournament=self.tournament, name="Field 1")
        self.pool = utils.build_pool(
            self.tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4]
        )
        session = TournamentAgentSession.objects.create(
            user=self.user, tournament=self.tournament, model_id=default_model_id()
        )
        self.ctx = ToolContext(session=session, tournament=self.tournament)

    def _post(self, **body: Any) -> Any:
        payload = {
            "stage": "pool",
            "stage_id": self.pool.id,
            "seq_num": 2,
            "time": "2027-01-08T09:00",
            "field_id": self.field.id,
            "seed_1": 3,
            "seed_2": 1,
            **body,
        }
        return self.client.post(
            f"/api/tournament/match/{self.tournament.id}", payload, content_type="application/json"
        )

    def test_the_manager_adds_a_pool_match(self) -> None:
        response = self._post()

        self.assertEqual(response.status_code, 200, response.content)
        match = Match.objects.get(id=response.json()["id"])
        self.assertEqual((match.pool_id, match.name), (self.pool.id, "A1 v A3"))

    def test_a_stage_from_another_tournament_is_refused(self) -> None:
        other = make(4)
        theirs = utils.build_pool(other, name="Z", sequence_number=1, seeding=[1, 2, 3, 4])
        before = Match.objects.filter(pool=theirs).count()

        response = self._post(stage_id=theirs.id)

        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(Match.objects.filter(pool=theirs).count(), before)

    def test_the_agent_adds_the_same_match(self) -> None:
        result = HANDLERS["propose_create_match"](
            self.ctx,
            stage="pool",
            stage_id=self.pool.id,
            seed_1=3,
            seed_2=1,
            sequence_number=2,
            time="2027-01-08T09:00",
            field_id=self.field.id,
        )
        applied = apply_proposal(AgentProposal.objects.get(id=result["proposal_id"]))

        match = Match.objects.get(id=applied["match_id"])
        self.assertEqual((match.pool_id, match.name), (self.pool.id, "A1 v A3"))
        self.assertEqual(match.field_id, self.field.id)

    def test_the_agent_can_leave_the_slot_for_later(self) -> None:
        result = HANDLERS["propose_create_match"](
            self.ctx, stage="pool", stage_id=self.pool.id, seed_1=2, seed_2=4
        )
        applied = apply_proposal(AgentProposal.objects.get(id=result["proposal_id"]))

        match = Match.objects.get(id=applied["match_id"])
        self.assertIsNone(match.time)
        self.assertIsNone(match.field_id)

    def test_the_agent_is_refused_a_stage_from_another_tournament(self) -> None:
        other = make(4)
        theirs = utils.build_pool(other, name="Z", sequence_number=1, seeding=[1, 2, 3, 4])

        result = HANDLERS["propose_create_match"](
            self.ctx, stage="pool", stage_id=theirs.id, seed_1=1, seed_2=2
        )

        self.assertIn("No pool", result["error"])
        self.assertFalse(AgentProposal.objects.exists())

    def test_the_agent_is_refused_a_team_playing_itself(self) -> None:
        result = HANDLERS["propose_create_match"](
            self.ctx, stage="pool", stage_id=self.pool.id, seed_1=2, seed_2=2
        )

        self.assertIn("two different seeds", result["error"])

    def test_the_agent_adds_a_match_once_stages_exist(self) -> None:
        for phase in (Phase.NO_SCHEDULE, Phase.READY, Phase.LIVE):
            with self.subTest(phase):
                self.assertIn("propose_create_match", tools_for(phase))
        self.assertNotIn("propose_create_match", tools_for(Phase.NO_STAGES))
        self.assertNotIn("propose_create_match", tools_for(Phase.COMPLETE))

    def _agent(self, **kwargs: Any) -> dict[str, Any]:
        return HANDLERS["propose_create_match"](self.ctx, **kwargs)

    def test_seeds_and_the_round_start_at_1(self) -> None:
        for body in ({"seed_1": -1}, {"seq_num": 0}):
            with self.subTest(body):
                response = self._post(**body)

                self.assertEqual(response.status_code, 400, response.content)
                self.assertEqual(
                    response.json()["message"], "Seeds and the round number start at 1."
                )
        result = self._agent(stage="pool", stage_id=self.pool.id, seed_1=0, seed_2=1)
        self.assertEqual(result["error"], "Seeds and the round number start at 1.")
        self.assertFalse(Match.objects.filter(placeholder_seed_1__lt=1).exists())

    def test_an_unknown_stage_is_refused(self) -> None:
        response = self._post(stage="league")

        self.assertEqual(response.json()["message"], "Stage does not exist")

    def test_a_seed_outside_the_pool_is_refused(self) -> None:
        response = self._post(seed_1=7, seed_2=40)

        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(response.json()["message"], "Seed 7 is not in pool A")
        result = self._agent(stage="pool", stage_id=self.pool.id, seed_1=1, seed_2=7)
        self.assertEqual(result["error"], "Seed 7 is not in pool A")
        self.assertFalse(AgentProposal.objects.exists())

    def test_a_seed_outside_the_swiss_group_is_refused(self) -> None:
        swiss = utils.build_swiss_round(
            self.tournament, name="S", sequence_number=2, seeding=[5, 6, 7, 8], num_rounds=1
        )

        response = self._post(stage="swiss_round", stage_id=swiss.id, seed_1=1, seed_2=5)

        self.assertEqual(response.json()["message"], "Seed 1 is not in Swiss group S")

    def test_a_seed_already_playing_that_round_is_refused(self) -> None:
        swiss = utils.build_swiss_round(
            self.tournament, name="S", sequence_number=2, seeding=[5, 6, 7, 8], num_rounds=1
        )

        response = self._post(stage="swiss_round", stage_id=swiss.id, seq_num=1, seed_1=5, seed_2=6)

        self.assertEqual(
            response.json()["message"], "Seed 5 already plays in round 1 of this stage."
        )

    def test_the_round_1_bye_seed_cannot_play_in_round_1(self) -> None:
        self.pool.delete()
        swiss = utils.build_swiss_round(
            self.tournament, name="S", sequence_number=2, seeding=list(range(1, 8)), num_rounds=2
        )
        Match.objects.get(swiss_round=swiss, sequence_number=1, placeholder_seed_1=3).delete()
        message = "Seed 7 has the round 1 bye in Swiss group S, so it can't play in round 1."

        response = self._post(stage="swiss_round", stage_id=swiss.id, seq_num=1, seed_1=7, seed_2=3)

        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(response.json()["message"], message)
        result = self._agent(
            stage="swiss", stage_id=swiss.id, seed_1=3, seed_2=7, sequence_number=1
        )
        self.assertEqual(result["error"], message)

    def test_the_round_1_bye_seed_of_a_group_not_starting_at_seed_1_is_refused(self) -> None:
        self.pool.delete()
        swiss = utils.build_swiss_round(
            self.tournament, name="S", sequence_number=2, seeding=list(range(2, 9)), num_rounds=2
        )
        game = Match.objects.filter(swiss_round=swiss, sequence_number=1).earliest("id")
        other = game.placeholder_seed_1
        game.delete()

        response = self._post(
            stage="swiss_round", stage_id=swiss.id, seq_num=1, seed_1=8, seed_2=other
        )

        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(
            response.json()["message"],
            "Seed 8 has the round 1 bye in Swiss group S, so it can't play in round 1.",
        )

    def test_the_field_clash_message_needs_a_time_and_field(self) -> None:
        self.assertEqual(self._post().status_code, 200)

        response = self._post(seed_1=2, seed_2=4)

        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(response.json()["message"], "That field already has a game at that time.")
        with (
            mock.patch.object(Match, "save", side_effect=IntegrityError("boom")),
            self.assertRaisesMessage(ValueError, "The match could not be saved."),
        ):
            utils.add_match(
                self.tournament,
                stage="pool",
                stage_id=self.pool.id,
                sequence_number=1,
                seed_1=1,
                seed_2=2,
            )

    def test_adding_a_match_locks_the_tournament_before_its_checks(self) -> None:
        # SQLite can't show two adds racing past the round's game count; the order can.
        events: list[tuple[str, bool]] = []
        depth = len(connection.savepoint_ids)
        real_lock, real_check = QuerySet.select_for_update, utils.new_match

        def lock(qs: QuerySet[Any], *args: Any, **kwargs: Any) -> Any:
            if qs.model is Tournament:
                events.append(("lock", len(connection.savepoint_ids) > depth))
            return real_lock(qs, *args, **kwargs)

        def check(*args: Any, **kwargs: Any) -> Match:
            events.append(("check", len(connection.savepoint_ids) > depth))
            return real_check(*args, **kwargs)

        with (
            mock.patch.object(QuerySet, "select_for_update", autospec=True, side_effect=lock),
            mock.patch.object(utils, "new_match", side_effect=check),
        ):
            utils.add_match(
                self.tournament,
                stage="pool",
                stage_id=self.pool.id,
                sequence_number=2,
                seed_1=1,
                seed_2=3,
            )

        self.assertEqual(events, [("lock", True), ("check", True)])

    def test_the_agent_restores_a_deleted_swiss_game(self) -> None:
        swiss = utils.build_swiss_round(
            self.tournament, name="S", sequence_number=2, seeding=[5, 6, 7, 8], num_rounds=2
        )
        Match.objects.filter(swiss_round=swiss, sequence_number=2).delete()

        result = self._agent(
            stage="swiss", stage_id=swiss.id, seed_1=5, seed_2=6, sequence_number=2
        )
        applied = apply_proposal(AgentProposal.objects.get(id=result["proposal_id"]))

        match = Match.objects.get(id=applied["match_id"])
        self.assertEqual((match.swiss_round_id, match.name), (swiss.id, "Swiss S R2"))

    def test_a_pool_game_added_while_live_gets_its_teams(self) -> None:
        utils.start_tournament(self.tournament)

        response = self._post()

        match = Match.objects.get(id=response.json()["id"])
        self.pool.refresh_from_db()
        seeding = self.pool.initial_seeding
        self.assertEqual(match.status, Match.Status.SCHEDULED)
        self.assertEqual((match.team_1_id, match.team_2_id), (seeding["3"], seeding["1"]))

    def test_a_bracket_game_added_while_live_waits_for_its_teams(self) -> None:
        bracket = utils.build_bracket(self.tournament, name="1-4", sequence_number=2)
        Match.objects.filter(bracket=bracket, sequence_number=2, placeholder_seed_1=1).delete()
        utils.start_tournament(self.tournament)
        self.tournament.refresh_from_db()

        result = self._agent(
            stage="bracket", stage_id=bracket.id, seed_1=1, seed_2=2, sequence_number=2
        )
        applied = apply_proposal(AgentProposal.objects.get(id=result["proposal_id"]))

        self.assertIn("gets its teams when the earlier games finish", result["summary"])
        match = Match.objects.get(id=applied["match_id"])
        self.assertEqual(match.status, Match.Status.YET_TO_FIX)
        self.assertIsNone(match.team_1_id)

    def test_a_swiss_game_needs_its_round(self) -> None:
        swiss = utils.build_swiss_round(
            self.tournament, name="S", sequence_number=2, seeding=[5, 6, 7, 8], num_rounds=2
        )
        Match.objects.filter(swiss_round=swiss, sequence_number=2).delete()

        result = self._agent(stage="swiss", stage_id=swiss.id, seed_1=5, seed_2=6)

        self.assertEqual(result["error"], "Give sequence_number: the Swiss round the game is in.")
        self.assertFalse(AgentProposal.objects.exists())

    def test_a_bracket_game_needs_its_round(self) -> None:
        bracket = utils.build_bracket(self.tournament, name="1-4", sequence_number=2)

        result = self._agent(stage="bracket", stage_id=bracket.id, seed_1=1, seed_2=3)

        self.assertIn("sequence_number", result["error"])
        self.assertFalse(AgentProposal.objects.exists())

    def test_the_agent_card_fails_once_the_tournament_is_over(self) -> None:
        result = self._agent(stage="pool", stage_id=self.pool.id, seed_1=2, seed_2=4)
        Tournament.objects.filter(pk=self.tournament.pk).update(status=Tournament.Status.COMPLETED)
        before = Match.objects.count()

        with self.assertRaisesMessage(ProposalApplyError, "The tournament is over"):
            apply_proposal(AgentProposal.objects.get(id=result["proposal_id"]))

        self.assertEqual(Match.objects.count(), before)

    def _live_swiss(self) -> SwissRound:
        swiss = utils.build_swiss_round(
            self.tournament, name="S", sequence_number=1, seeding=[5, 6, 7, 8], num_rounds=3
        )
        utils.start_tournament(self.tournament)
        self.tournament.refresh_from_db()
        return swiss

    def test_a_swiss_game_in_a_paired_round_is_refused_while_live(self) -> None:
        swiss = self._live_swiss()
        message = "Round 1 of Swiss group S is already paired, so no game can be added to it."

        response = self._post(stage="swiss_round", stage_id=swiss.id, seq_num=1, seed_1=5, seed_2=6)

        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(response.json()["message"], message)
        result = self._agent(
            stage="swiss", stage_id=swiss.id, seed_1=5, seed_2=6, sequence_number=1
        )
        self.assertEqual(result["error"], message)

    def test_a_game_deleted_from_a_paired_swiss_round_says_it_cannot_come_back(self) -> None:
        swiss = self._live_swiss()
        Match.objects.get(swiss_round=swiss, sequence_number=1, placeholder_seed_1=6).delete()
        message = (
            "Round 1 of Swiss group S is already paired, and a game deleted from a paired round "
            "can't be added back, so the teams left without a game sit out this round."
        )

        response = self._post(stage="swiss_round", stage_id=swiss.id, seq_num=1, seed_1=6, seed_2=7)

        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(response.json()["message"], message)
        result = self._agent(
            stage="swiss", stage_id=swiss.id, seed_1=6, seed_2=7, sequence_number=1
        )
        self.assertEqual(result["error"], message)

    def test_a_full_swiss_round_takes_no_more_games_while_live(self) -> None:
        swiss = self._live_swiss()

        response = self._post(stage="swiss_round", stage_id=swiss.id, seq_num=2, seed_1=5, seed_2=6)

        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(
            response.json()["message"], "Round 2 of Swiss group S already has all its games."
        )

    def test_a_deleted_swiss_game_is_restored_while_live_and_paired_later(self) -> None:
        swiss = self._live_swiss()
        Match.objects.get(swiss_round=swiss, sequence_number=2, placeholder_seed_1=7).delete()

        # Placeholder seeds: pairing overwrites them, so 5 may repeat beside the 5 v 6 slot.
        response = self._post(stage="swiss_round", stage_id=swiss.id, seq_num=2, seed_1=7, seed_2=5)

        self.assertEqual(response.status_code, 200, response.content)
        match = Match.objects.get(id=response.json()["id"])
        self.assertEqual(match.status, Match.Status.YET_TO_FIX)
        self.assertEqual((match.team_1_id, match.team_2_id), (None, None))
        self._finish(swiss_round=swiss, sequence_number=1)
        match.refresh_from_db()
        self.assertEqual(match.status, Match.Status.SCHEDULED)
        teams = [
            team
            for row in Match.objects.filter(swiss_round=swiss, sequence_number=2)
            for team in (row.team_1_id, row.team_2_id)
        ]
        self.assertEqual(sorted(teams), sorted(swiss.initial_seeding.values()))

    def test_a_pool_with_every_game_deleted_takes_games_while_live(self) -> None:
        utils.start_tournament(self.tournament)
        Match.objects.filter(pool=self.pool).delete()
        self.tournament.refresh_from_db()

        response = self._post()

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(Match.objects.get(id=response.json()["id"]).status, Match.Status.SCHEDULED)

    def test_a_bracket_final_can_be_added_back_after_its_round_is_deleted(self) -> None:
        bracket = utils.build_bracket(self.tournament, name="1-4", sequence_number=2)
        Match.objects.filter(bracket=bracket, sequence_number=2).delete()

        response = self._post(stage="bracket", stage_id=bracket.id, seq_num=2, seed_1=1, seed_2=2)

        self.assertEqual(response.status_code, 200, response.content)

    def test_the_round_stops_at_the_stages_last_round(self) -> None:
        swiss = utils.build_swiss_round(
            self.tournament, name="S", sequence_number=2, seeding=[5, 6, 7, 8], num_rounds=1
        )
        bracket = utils.build_bracket(self.tournament, name="1-4", sequence_number=3)
        empty = utils.build_bracket(self.tournament, name="3-8", sequence_number=3)
        Match.objects.filter(bracket=empty).delete()
        cases = [
            ("swiss_round", swiss.id, 2, 5, 6, "The round can be 1 to 1 in Swiss group S."),
            ("bracket", bracket.id, 3, 1, 2, "The round can be 1 to 2 in bracket 1-4."),
            # Six seeds take three rounds to play out.
            ("bracket", empty.id, 4, 3, 4, "The round can be 1 to 3 in bracket 3-8."),
        ]
        for stage, stage_id, seq_num, seed_1, seed_2, message in cases:
            with self.subTest(stage=stage, seq_num=seq_num):
                response = self._post(
                    stage=stage,
                    stage_id=stage_id,
                    seq_num=seq_num,
                    seed_1=seed_1,
                    seed_2=seed_2,
                    time=f"2027-01-08T1{seq_num}:00",
                )

                self.assertEqual(response.status_code, 400, response.content)
                self.assertEqual(response.json()["message"], message)
        response = self._post(stage="bracket", stage_id=empty.id, seq_num=3, seed_1=3, seed_2=4)
        self.assertEqual(response.status_code, 200, response.content)

    def _finish(self, **where: Any) -> None:
        for match in Match.objects.filter(tournament=self.tournament, **where):
            utils.update_match_score_and_results(match, 13, 5)
        utils.populate_fixtures(self.tournament.id)

    def test_a_bracket_game_added_live_waits_until_the_round_before_is_done(self) -> None:
        bracket = utils.build_bracket(self.tournament, name="1-4", sequence_number=2)
        Match.objects.filter(bracket=bracket, sequence_number=2, placeholder_seed_1=1).delete()
        utils.start_tournament(self.tournament)
        self._finish(pool=self.pool)
        self._finish(bracket=bracket, sequence_number=1, placeholder_seed_1=1)
        self.tournament.refresh_from_db()

        response = self._post(stage="bracket", stage_id=bracket.id, seq_num=2, seed_1=1, seed_2=2)

        match = Match.objects.get(id=response.json()["id"])
        self.assertEqual(match.status, Match.Status.YET_TO_FIX)
        self.assertEqual((match.team_1_id, match.team_2_id), (None, None))
        self._finish(bracket=bracket, sequence_number=1, placeholder_seed_1=2)
        match.refresh_from_db()
        self.tournament.refresh_from_db()
        seeding = self.tournament.current_seeding
        self.assertEqual(match.status, Match.Status.SCHEDULED)
        self.assertEqual((match.team_1_id, match.team_2_id), (seeding["1"], seeding["2"]))

    def test_a_finished_pool_takes_no_more_games_while_live(self) -> None:
        utils.build_bracket(self.tournament, name="1-4", sequence_number=2)
        utils.start_tournament(self.tournament)
        self._finish(pool=self.pool)
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.status, Tournament.Status.LIVE)
        message = (
            "Every game in pool A is finished, and later stages may already be filled "
            "from its ranking, so no game can be added to it."
        )

        response = self._post()

        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(response.json()["message"], message)
        result = self._agent(stage="pool", stage_id=self.pool.id, seed_1=2, seed_2=4)
        self.assertEqual(result["error"], message)

    def test_a_cross_pool_seed_can_play_twice_in_a_round(self) -> None:
        # As the bulk cross pool generator allows.
        cross = CrossPool.objects.create(tournament=self.tournament)
        first = self._post(stage="cross_pool", stage_id=cross.id, seq_num=1, seed_1=1, seed_2=5)
        self.assertEqual(first.status_code, 200, first.content)

        response = self._post(
            stage="cross_pool",
            stage_id=cross.id,
            seq_num=1,
            seed_1=1,
            seed_2=6,
            time="2027-01-08T11:00",
        )

        self.assertEqual(response.status_code, 200, response.content)
