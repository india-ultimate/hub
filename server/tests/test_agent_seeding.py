"""The agent can switch a tournament between seeded and unseeded and draw its order."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any
from unittest.mock import patch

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


def reversed_ids(ids: Iterable[int]) -> list[int]:
    return sorted(ids, reverse=True)


class SeedingFixture(TestCase):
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


class AgentSeedingTests(SeedingFixture):
    def test_the_agent_sees_whether_the_tournament_is_seeded(self) -> None:
        self.assertTrue(get_tournament_overview(self.ctx)["seeded"])
        self.assertTrue(list_teams_seeding(self.ctx)["seeded"])
        self.assertNotIn("hidden_order", list_teams_seeding(self.ctx))

        self._unseed()

        self.assertFalse(get_tournament_overview(self.ctx)["seeded"])
        seeding = list_teams_seeding(self.ctx)
        self.assertFalse(seeding["seeded"])
        self.assertIn("public sees teams A-Z", seeding["hidden_order"])

    def test_switching_to_unseeded_keeps_the_order(self) -> None:
        result = self._call("propose_set_seeded", seeded=False)
        self.assertIn("unseeded", result["summary"])
        self.assertIn("keeping the current order", result["summary"])

        # A draw would reverse it, so a reverted fix cannot pass by luck.
        with patch("server.tournament.utils.draw_order", reversed_ids):
            self._apply(result)

        self.tournament.refresh_from_db()
        self.assertFalse(self.tournament.seeded)
        self.assertEqual(self._order(), ["Gamma", "alpha", "Beta", "delta"])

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


class AgentSeedingByNameTests(SeedingFixture):
    """A sheet lists teams by name; the agent seeds from those names, never asking for ids."""

    def _rename(self, index: int, name: str) -> None:
        self.teams[index].name = name
        self.teams[index].save(update_fields=["name"])

    def _by_names(self, names: list[object]) -> dict[str, Any]:
        return self._call("propose_update_seeding", team_names=names)

    def test_names_ignore_case_spaces_and_punctuation(self) -> None:
        result = self._by_names([" beta ", "ALPHA", "delta!", "gamma"])

        self.assertIn("1 Beta, 2 alpha, 3 delta, 4 Gamma", result["summary"])
        self._apply(result)
        self.assertEqual(self._order(), ["Beta", "alpha", "delta", "Gamma"])

    def test_a_name_can_leave_off_a_bracketed_suffix(self) -> None:
        self._rename(0, "Gamma (UDJ)")

        self._apply(self._by_names(["Gamma", "alpha", "Beta", "delta"]))

        self.assertEqual(self._order(), ["Gamma (UDJ)", "alpha", "Beta", "delta"])

    def test_a_name_never_matches_a_longer_name_it_starts(self) -> None:
        self._rename(1, "Alpha Ninjas")

        result = self._by_names(["Gamma", "Alpha", "Beta", "delta"])

        self.assertIn("no team is called 'Alpha'", result["error"])
        self.assertFalse(AgentProposal.objects.exists())

    def test_the_sheet_side_can_carry_the_bracketed_suffix(self) -> None:
        self._apply(self._by_names(["Gamma (UDJ)", "alpha", "Beta", "delta"]))

        self.assertEqual(self._order(), ["Gamma", "alpha", "Beta", "delta"])

    def test_accents_fold_rather_than_vanish(self) -> None:
        self._rename(0, "Café Ultimate")

        self._apply(self._by_names(["cafe ultimate", "alpha", "Beta", "delta"]))

        self.assertEqual(self._order(), ["Café Ultimate", "alpha", "Beta", "delta"])

    def test_non_latin_names_match_and_blank_names_never_do(self) -> None:
        self._rename(0, "தமிழ் அணி")
        self._rename(2, "(UDJ)")

        for blank in ("", "-", "???"):
            result = self._by_names([blank, "alpha", "(UDJ)", "delta"])
            self.assertIn("no team is called", result["error"], blank)
        self._apply(self._by_names(["தமிழ் அணி", "alpha", "(UDJ)", "delta"]))

        self.assertEqual(self._order(), ["தமிழ் அணி", "alpha", "(UDJ)", "delta"])

    def test_indic_vowel_signs_tell_names_apart(self) -> None:
        self._rename(0, "कमल")

        result = self._by_names(["कमाल", "alpha", "Beta", "delta"])

        self.assertIn("no team is called 'कमाल'", result["error"])

    def test_punctuation_is_ignored_in_any_script(self) -> None:
        self._rename(0, "தமிழ் அணி")

        self._apply(self._by_names(["தமிழ்-அணி", "alpha", "Beta", "delta"]))

        self.assertEqual(self._order(), ["தமிழ் அணி", "alpha", "Beta", "delta"])

    def test_a_different_bracketed_suffix_is_a_different_team(self) -> None:
        self._rename(0, "Storm (Delhi)")

        result = self._by_names(["Storm (Pune)", "alpha", "Beta", "delta"])

        self.assertIn("no team is called 'Storm (Pune)'", result["error"])

    def test_names_on_an_unseeded_event_set_the_draw_order(self) -> None:
        self._unseed()

        result = self._by_names(["Gamma", "alpha", "Beta", "delta"])

        self.assertIn("Set the draw order: 1 Gamma", result["summary"])

    def test_emoji_names_match_with_or_without_the_emoji_style_mark(self) -> None:
        self._rename(0, "Hearts \u2764\ufe0f")
        self._rename(2, "\u2b50\ufe0f")

        result = self._by_names(["\u2764\ufe0f", "alpha", "\u2b50\ufe0f", "delta"])
        self.assertIn("no team is called", result["error"])
        self._apply(self._by_names(["Hearts \u2764", "alpha", "\u2b50", "delta"]))

        self.assertEqual(self._order(), ["Hearts \u2764\ufe0f", "alpha", "\u2b50\ufe0f", "delta"])

    def test_a_fullwidth_bracketed_suffix_can_be_left_off(self) -> None:
        self._apply(self._by_names(["Gamma\uff08UDJ\uff09", "alpha", "Beta", "delta"]))

        self.assertEqual(self._order(), ["Gamma", "alpha", "Beta", "delta"])

    def test_a_raw_name_wins_over_a_looser_look_alike(self) -> None:
        self._rename(0, "Airborne")
        self._rename(2, "Airborne!")

        self._apply(self._by_names(["airborne", "alpha", "AIRBORNE!", "delta"]))

        self.assertEqual(self._order(), ["Airborne", "alpha", "Airborne!", "delta"])

    def test_two_teams_with_one_name_are_told_apart_by_id(self) -> None:
        self._rename(0, "Twin")
        self._rename(2, "Twin")

        result = self._by_names(["Twin", "alpha", "Twin", "delta"])

        self.assertIn(f"id {self.teams[0].id}", result["error"])
        self.assertIn(f"id {self.teams[2].id}", result["error"])
        self.assertIn("seeding", result["error"])

    def test_team_names_must_be_a_list_of_strings(self) -> None:
        for bad in ("Gamma, alpha, Beta, delta", ["Gamma", None, "Beta", "delta"], [7]):
            result = self._call("propose_update_seeding", team_names=bad)
            self.assertIn("list of team names", result["error"], bad)
        self.assertFalse(AgentProposal.objects.exists())

    def test_more_names_than_teams_is_refused_early(self) -> None:
        result = self._by_names(["Gamma", "alpha", "Beta", "delta"] * 50)

        self.assertIn("200 names but the tournament has 4 teams", result["error"])
        self.assertFalse(AgentProposal.objects.exists())

    def test_an_empty_seeding_beside_names_counts_as_not_given(self) -> None:
        self._apply(
            self._call(
                "propose_update_seeding", seeding={}, team_names=["delta", "Gamma", "Beta", "alpha"]
            )
        )

        self.assertEqual(self._order(), ["delta", "Gamma", "Beta", "alpha"])

    def test_a_name_that_starts_another_picks_the_exact_team(self) -> None:
        self._rename(3, "Alpha Ninjas")

        self._apply(self._by_names(["alpha ninjas", "Alpha", "Beta", "Gamma"]))

        self.assertEqual(self._order(), ["Alpha Ninjas", "alpha", "Beta", "Gamma"])

    def test_an_unknown_name_is_refused_with_the_teams_left(self) -> None:
        result = self._by_names(["Gamma", "alph", "Beta", "delta"])

        self.assertIn("alph", result["error"])
        self.assertIn("alpha", result["error"])
        self.assertFalse(AgentProposal.objects.exists())

    def test_a_name_two_teams_share_once_brackets_go_is_refused(self) -> None:
        self._rename(0, "Krya (UDJ)")
        self._rename(2, "Krya (B)")

        result = self._by_names(["Krya", "alpha", "Krya (B)", "delta"])

        self.assertIn("Krya", result["error"])
        self.assertFalse(AgentProposal.objects.exists())

    def test_a_team_named_twice_is_refused(self) -> None:
        result = self._by_names(["Gamma", "gamma", "Beta", "delta"])

        self.assertIn("Gamma", result["error"])
        self.assertIn("alpha", result["error"])
        self.assertFalse(AgentProposal.objects.exists())

    def test_every_team_must_be_named(self) -> None:
        result = self._by_names(["Gamma", "alpha", "Beta"])

        self.assertIn("delta", result["error"])
        self.assertFalse(AgentProposal.objects.exists())

    def test_give_names_or_a_seeding_map_not_both(self) -> None:
        both = self._call(
            "propose_update_seeding",
            seeding={"1": self.teams[0].id},
            team_names=["Gamma", "alpha", "Beta", "delta"],
        )
        neither = self._call("propose_update_seeding")

        self.assertIn("not both", both["error"])
        self.assertIn("Give team_names", neither["error"])
        self.assertFalse(AgentProposal.objects.exists())

    def test_names_set_an_unseeded_draw_order_and_keep_it_unseeded(self) -> None:
        self._unseed()

        self._apply(self._by_names(["delta", "Gamma", "Beta", "alpha"]))

        self.assertEqual(self._order(), ["delta", "Gamma", "Beta", "alpha"])
        self.tournament.refresh_from_db()
        self.assertFalse(self.tournament.seeded)

    def test_the_tool_offers_team_names(self) -> None:
        tool = next(
            d["function"]
            for d in TOOL_DEFINITIONS
            if d["function"]["name"] == "propose_update_seeding"
        )
        self.assertIn("team_names", tool["parameters"]["properties"])
        self.assertNotIn("required", tool["parameters"])
