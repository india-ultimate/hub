"""The agent can switch a tournament between seeded and unseeded and draw its order."""

from __future__ import annotations

from typing import Any

from django.test import TestCase

from server.core.models import Team, User
from server.tests.base import create_event
from server.tournament.models import Tournament, TournamentField
from server.tournament_agent.catalog import default_model_id
from server.tournament_agent.domain.phase import Phase
from server.tournament_agent.models import AgentProposal, TournamentAgentSession
from server.tournament_agent.policy import tools_for
from server.tournament_agent.services.proposals import ProposalApplyError, apply_proposal
from server.tournament_agent.tools import HANDLERS, get_tournament_overview, list_teams_seeding
from server.tournament_agent.tools.context import ToolContext
from server.tournament_agent.tools.definitions import TOOL_DEFINITIONS

NEW_TOOLS = ("propose_set_seeded", "propose_draw_order")


class AgentSeedingTests(TestCase):
    def setUp(self) -> None:
        user = User.objects.create(username="staff-seed", is_staff=True)
        self.tournament = Tournament.objects.create(
            event=create_event(title="Seed Open"), status=Tournament.Status.SCHEDULING
        )
        # Lower-case "delta" checks the sort ignores case, as Classic's Sort A-Z does.
        names = ["Gamma", "alpha", "Beta", "delta"]
        self.teams = [Team.objects.create(name=n, slug=f"{n.lower()}-seed") for n in names]
        seeding = {str(i): team.id for i, team in enumerate(self.teams, start=1)}
        self.tournament.initial_seeding = seeding
        self.tournament.current_seeding = seeding
        self.tournament.save()
        self.tournament.teams.set(self.teams)
        TournamentField.objects.create(tournament=self.tournament, name="Field 1")
        session = TournamentAgentSession.objects.create(
            user=user, tournament=self.tournament, model_id=default_model_id()
        )
        self.ctx = ToolContext(session=session, tournament=self.tournament)

    def _unseed(self) -> None:
        self.tournament.seeded = False
        self.tournament.save(update_fields=["seeded"])

    def _apply(self, result: dict[str, Any]) -> dict[str, Any]:
        self.assertIn("proposal_id", result, result)
        return apply_proposal(AgentProposal.objects.get(id=result["proposal_id"]))

    def _order(self) -> list[str]:
        self.tournament.refresh_from_db()
        by_id = {team.id: team.name for team in self.teams}
        seeding = self.tournament.initial_seeding
        return [by_id[int(seeding[str(i)])] for i in range(1, len(seeding) + 1)]

    def _call(self, name: str, **kwargs: object) -> dict[str, Any]:
        return HANDLERS[name](self.ctx, **kwargs)

    def test_the_agent_sees_whether_the_tournament_is_seeded(self) -> None:
        self.assertTrue(get_tournament_overview(self.ctx)["seeded"])
        self.assertTrue(list_teams_seeding(self.ctx)["seeded"])
        self.assertNotIn("hidden_order", list_teams_seeding(self.ctx))

        self._unseed()

        self.assertFalse(get_tournament_overview(self.ctx)["seeded"])
        seeding = list_teams_seeding(self.ctx)
        self.assertFalse(seeding["seeded"])
        self.assertIn("public sees teams A-Z", seeding["hidden_order"])

    def test_switching_to_unseeded_draws_a_fresh_order(self) -> None:
        result = self._call("propose_set_seeded", seeded=False)
        self.assertIn("unseeded", result["summary"])

        self._apply(result)

        self.tournament.refresh_from_db()
        self.assertFalse(self.tournament.seeded)
        self.assertCountEqual(self._order(), ["Gamma", "alpha", "Beta", "delta"])

    def test_switching_to_seeded_keeps_the_order(self) -> None:
        self._unseed()
        before = self._order()

        self._apply(self._call("propose_set_seeded", seeded=True))

        self.tournament.refresh_from_db()
        self.assertTrue(self.tournament.seeded)
        self.assertEqual(self._order(), before)

    def test_no_card_when_nothing_would_change(self) -> None:
        result = self._call("propose_set_seeded", seeded=True)

        self.assertIn("already seeded", result["error"])
        self.assertFalse(AgentProposal.objects.exists())

    def test_alphabetical_order_ignores_case(self) -> None:
        self._unseed()

        self._apply(self._call("propose_draw_order", method="alphabetical"))

        self.assertEqual(self._order(), ["alpha", "Beta", "delta", "Gamma"])
        self.tournament.refresh_from_db()
        self.assertFalse(self.tournament.seeded)

    def test_random_draw_keeps_every_team(self) -> None:
        self._unseed()

        self._apply(self._call("propose_draw_order", method="random"))

        self.assertCountEqual(self._order(), ["Gamma", "alpha", "Beta", "delta"])

    def test_draw_order_is_refused_for_a_seeded_tournament(self) -> None:
        result = self._call("propose_draw_order", method="random")

        self.assertIn("propose_set_seeded", result["error"])
        self.assertFalse(AgentProposal.objects.exists())

    def test_an_unknown_method_is_refused(self) -> None:
        self._unseed()

        result = self._call("propose_draw_order", method="by rating")

        self.assertIn("random", result["error"])
        self.assertFalse(AgentProposal.objects.exists())

    def test_neither_tool_works_once_live(self) -> None:
        self._unseed()
        self.tournament.status = Tournament.Status.LIVE
        self.tournament.save(update_fields=["status"])

        for name, kwargs in (
            ("propose_set_seeded", {"seeded": True}),
            ("propose_draw_order", {"method": "random"}),
        ):
            with self.subTest(name):
                self.assertIn("started", self._call(name, **kwargs)["error"])
        self.assertFalse(AgentProposal.objects.exists())

    def test_a_draw_confirmed_after_switching_to_seeded_is_refused(self) -> None:
        self._unseed()
        result = self._call("propose_draw_order", method="alphabetical")
        before = self._order()
        self.tournament.seeded = True
        self.tournament.save(update_fields=["seeded"])

        with self.assertRaises(ProposalApplyError):
            self._apply(result)

        self.assertEqual(self._order(), before)

    def test_tools_are_offered_during_setup_only(self) -> None:
        definitions = {d["function"]["name"] for d in TOOL_DEFINITIONS}
        for name in NEW_TOOLS:
            with self.subTest(name):
                self.assertIn(name, definitions)
                self.assertIn(name, tools_for(Phase.NO_STAGES))
                self.assertNotIn(name, tools_for(Phase.LIVE))

    def _rename(self, names: list[str]) -> None:
        for team, name in zip(self.teams, names, strict=True):
            team.name = name
            team.save(update_fields=["name"])

    def test_alphabetical_order_matches_the_manager_for_accents_and_case(self) -> None:
        # What the tournament manager's localeCompare gives for these names.
        self._rename(["Zebra", "\u00c9clair", "Mumbai", "mumbai"])
        self._unseed()

        self._apply(self._call("propose_draw_order", method="alphabetical"))

        self.assertEqual(self._order(), ["\u00c9clair", "mumbai", "Mumbai", "Zebra"])

    def test_no_card_when_the_order_is_already_a_to_z(self) -> None:
        self._rename(["Alpha", "Beta", "Delta", "Gamma"])
        self._unseed()

        result = self._call("propose_draw_order", method="alphabetical")

        self.assertIn("already", result["error"])
        self.assertFalse(AgentProposal.objects.exists())

    def test_seeded_must_be_true_or_false(self) -> None:
        self._unseed()

        result = self._call("propose_set_seeded", seeded="false")

        self.assertIn("true or false", result["error"])
        self.assertFalse(AgentProposal.objects.exists())
