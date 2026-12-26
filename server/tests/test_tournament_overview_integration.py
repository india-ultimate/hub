"""Stage status, team tiles, the live spirit table and the breadcrumb title."""

import datetime
import json
from contextlib import ExitStack
from http import HTTPStatus
from unittest.mock import patch

import pytest
from django.test import Client
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament import utils
from server.tournament.models import (
    Bracket,
    CrossPool,
    Match,
    SpiritScore,
    SwissRound,
    Tournament,
    TournamentField,
)
from server.utils import today

NAMES = ["Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf", "Hotel"]
IST = datetime.timedelta(hours=5, minutes=30)
TITLE = "The Very Long Named Ultimate Frisbee National Championship 2026"
DASH = "–"  # noqa: RUF001
SCORES = [(15, 9), (12, 12), (15, 13), (8, 15), (15, 10), (11, 15)]


@pytest.mark.django_db(transaction=True)
class TestTournamentOverviewIntegration(BaseCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def make(self, count: int, title: str = "Overview") -> Tournament:
        day = today()
        event = open_event(
            title=title,
            type="OPN",
            start_date=day - datetime.timedelta(days=1),
            end_date=day + datetime.timedelta(days=1),
        )
        self.tournament = Tournament.objects.create(
            event=event, status=Tournament.Status.SCHEDULING
        )
        self.teams = [Team.objects.create(name=NAMES[i]) for i in range(count)]
        self.tournament.teams.set(self.teams)
        self.tournament.initial_seeding = {str(i + 1): t.id for i, t in enumerate(self.teams)}
        self.tournament.current_seeding = self.tournament.initial_seeding
        self.tournament.save()
        self.api = Client()
        self.api.force_login(
            User.objects.create_user("s@example.com", "s@example.com", "pw", is_staff=True)
        )
        return self.tournament

    def schedule(self) -> None:
        field = TournamentField.objects.create(name="Field 1", tournament=self.tournament)
        start = datetime.datetime.combine(today(), datetime.time(9), tzinfo=datetime.UTC)
        for i, match in enumerate(Match.objects.filter(tournament=self.tournament).order_by("id")):
            match.time = start + datetime.timedelta(minutes=10 * i)
            match.field = field
            match.save()

    def score(self, match: Match, one: int, two: int) -> None:
        response = self.api.post(
            f"/api/match/{match.id}/score",
            json.dumps({"team_1_score": one, "team_2_score": two}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, HTTPStatus.OK, response.content)

    def play_pool(self) -> "list[Match]":
        matches = list(Match.objects.filter(pool__isnull=False).order_by("id"))
        for match, (one, two) in zip(matches, SCORES, strict=True):
            self.score(match, one, two)
        return matches

    def spirit(self, match: Match, given: "tuple[int, int]", selfs: "tuple[int, int]") -> None:
        def block(total: int) -> SpiritScore:
            return SpiritScore.objects.create(
                rules=2, fouls=2, fair=2, positive=2, communication=2, total=total
            )

        match.spirit_score_team_1 = block(given[0])
        match.spirit_score_team_2 = block(given[1])
        match.self_spirit_score_team_1 = block(selfs[0])
        match.self_spirit_score_team_2 = block(selfs[1])
        match.save()

    def pool_of_four(self, title: str = "Overview") -> "list[Match]":
        self.make(4, title)
        utils.build_pool(self.tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4])
        self.schedule()
        utils.start_tournament(self.tournament)
        matches = self.play_pool()
        # Playing every match completes the tournament; these tests want it live.
        self.set_status(Tournament.Status.LIVE)
        return matches

    def set_status(self, status: str) -> None:
        Tournament.objects.filter(pk=self.tournament.pk).update(status=status)

    def open_path(self, path: str) -> None:
        self.open(f"{APP_URL}/tournament/{self.tournament.event.slug}{path}")

    def tab_ids(self) -> "list[str]":
        self.wait_for_element("ul button[id$=-tab]")
        return self.execute_script(
            "return [...document.querySelectorAll('ul button[id$=-tab]')]"
            ".map(b => b.id.replace('-tab', ''))"
        )

    def test_the_stage_strip_is_ordered_and_marks_done_and_live_stages(self) -> None:
        self.make(8)
        utils.build_pool(self.tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4])
        utils.build_swiss_round(
            self.tournament, name="B", sequence_number=1, seeding=[5, 6, 7, 8], num_rounds=2
        )
        self.schedule()
        utils.start_tournament(self.tournament)
        self.play_pool()
        live = Match.objects.filter(swiss_round__isnull=False).order_by("id").first()
        assert live is not None  # noqa: S101
        live.time = datetime.datetime.now(datetime.UTC) + IST - datetime.timedelta(minutes=10)
        live.save()
        self.open_path("/standings")
        self.assertEqual(self.tab_ids(), ["swiss", "pools"])
        self.assert_text("LIVE", "#swiss-tab")
        self.assert_text("complete", "#pools-tab")
        self.assertIn("✓", self.get_text("#pools-tab"))
        self.assertNotIn("✓", self.get_text("#swiss-tab"))
        self.click('button:contains("Pools")')
        self.assert_text("Pool A")

    def test_final_placings_appear_when_the_tournament_is_complete(self) -> None:
        self.pool_of_four()
        self.open_path("/standings")
        self.assert_text("Pool A")
        self.assert_element_absent("#pools-tab")
        self.set_status(Tournament.Status.COMPLETED)
        self.open_path("/standings")
        self.assertEqual(self.tab_ids(), ["pools", "final"])
        self.click('button:contains("Final placings")')
        self.assert_text("Final placings", "h2")
        self.assertEqual(len(self.find_elements("table tbody tr")), 4)

    def test_a_cross_pool_without_matches_has_no_tab(self) -> None:
        self.pool_of_four()
        cross = CrossPool.objects.create(tournament=self.tournament)
        self.set_status(Tournament.Status.COMPLETED)
        self.open_path("/standings")
        self.assertEqual(self.tab_ids(), ["pools", "final"])
        Match.objects.create(
            tournament=self.tournament,
            cross_pool=cross,
            sequence_number=1,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
        )
        self.open_path("/standings")
        self.assertEqual(self.tab_ids(), ["pools", "cross-pool", "final"])

    def test_the_tab_fade_shows_only_when_the_row_overflows(self) -> None:
        fade = "div.bg-gradient-to-l.pointer-events-none"
        self.pool_of_four()
        self.set_status(Tournament.Status.COMPLETED)
        self.set_window_size(375, 800)
        self.open_path("/standings")
        self.assertEqual(self.tab_ids(), ["pools", "final"])
        self.assert_element_absent(fade)
        # Squeeze the row so its tabs no longer fit.
        self.execute_script("document.querySelector('ul:has(#pools-tab)').style.maxWidth = '120px'")
        self.wait_for_element(fade)
        self.execute_script(
            "const l = document.querySelector('ul:has(#pools-tab)'); l.scrollLeft = l.scrollWidth"
        )
        self.wait_for_element_absent(fade)

    def expected(self, team: Team) -> "tuple[str, str]":
        won = lost = drawn = diff = 0
        for match in Match.objects.filter(pool__isnull=False, status=Match.Status.COMPLETED):
            if team.id == match.team_1_id:
                mine, theirs = match.score_team_1, match.score_team_2
            elif team.id == match.team_2_id:
                mine, theirs = match.score_team_2, match.score_team_1
            else:
                continue
            diff += mine - theirs
            won += mine > theirs
            lost += mine < theirs
            drawn += mine == theirs
        return f"{won}-{lost}-{drawn}", f"{diff:+d}" if diff else "0"

    def test_team_tiles_show_the_record_spirit_and_position(self) -> None:
        matches = self.pool_of_four()
        team = matches[0].team_1
        assert team is not None  # noqa: S101
        mine = [m for m in matches if team.id in (m.team_1_id, m.team_2_id)]
        # Two of the team's three games have both spirit scores; the third has none.
        for match in mine[:2]:
            side = 0 if match.team_1_id == team.id else 1
            given = (8, 6) if side == 0 else (6, 8)
            self.spirit(match, given, (9, 9))
        record, diff = self.expected(team)
        self.open_path(f"/team/{team.slug}")
        self.wait_for_element('[data-testid="team-tiles"]')
        self.assertEqual(self.get_text('[data-testid="tile-record"]').split("\n")[1], record)
        self.assertEqual(self.get_text('[data-testid="tile-gd"]').split("\n")[1], diff)
        self.assertEqual(
            self.get_text('[data-testid="tile-spirit"]').split("\n")[1:], ["8.00", "avg of 2 games"]
        )
        self.assert_text("SPIRIT FROM OPPONENTS", '[data-testid="tile-spirit"]')
        self.wait_for_text("Rank", '[data-testid="tile-position"]')
        self.assert_text("in Pool A", '[data-testid="tile-position"]')
        self.assert_element('[data-testid="points"]')

        other = next(
            t
            for t in self.teams
            if t.id not in {m.team_1_id for m in mine[:2]} | {m.team_2_id for m in mine[:2]}
        )
        self.open_path(f"/team/{other.slug}")
        self.wait_for_element('[data-testid="tile-record"]')
        self.assert_text("No spirit scores yet", '[data-testid="tile-spirit"]')
        self.assert_text("–", '[data-testid="tile-spirit"]')  # noqa: RUF001

        self.set_status(Tournament.Status.COMPLETED)
        self.open_path(f"/team/{team.slug}")
        self.wait_for_text("Finished", '[data-testid="tile-position"]')

    def test_live_spirit_counts_games_and_goes_back_to_normal_when_complete(self) -> None:
        matches = self.pool_of_four()
        self.spirit(matches[0], (9, 7), (8, 8))
        utils.update_tournament_spirit_rankings(self.tournament)
        self.set_status(Tournament.Status.LIVE)
        self.open_path("")
        self.click('button:contains("SoTG")')
        self.assert_text("Live · updates after each game")
        self.assert_text("9.00(8.00)")
        self.assert_text("7.00(8.00)")
        self.wait_for_element('[data-testid="spirit-games"]')
        games = [e.text for e in self.find_elements('[data-testid="spirit-games"]')]
        self.assertEqual(sorted(games), ["1", "1", DASH, DASH])
        self.assertEqual(games[:2], ["1", "1"])
        self.assertEqual(games[2:], [DASH, DASH])
        rows = self.find_elements("table tbody tr")
        self.assertEqual(rows[-1].find_elements("css selector", "td")[1].text, DASH)

        self.set_status(Tournament.Status.COMPLETED)
        self.open_path("")
        self.click('button:contains("SoTG")')
        self.wait_for_element("table tbody tr")
        self.assert_element_not_present('[data-testid="spirit-games"]')
        self.assert_text_not_visible("Live · updates")

    def test_the_breadcrumb_uses_the_event_title(self) -> None:
        self.pool_of_four(TITLE)
        self.open_path("/standings")
        self.wait_for_element('nav[aria-label="Breadcrumb"]')
        self.assert_element(f'nav[aria-label="Breadcrumb"] a[title="{TITLE}"]')

    def test_final_placings_match_the_bracket_places_after_a_real_flow(self) -> None:
        self.make(8)
        utils.build_pool(self.tournament, name="A", sequence_number=1, seeding=[1, 4, 5, 8])
        utils.build_pool(self.tournament, name="B", sequence_number=1, seeding=[2, 3, 6, 7])
        utils.build_bracket(self.tournament, name="1-8", sequence_number=1)
        self.schedule()
        utils.start_tournament(self.tournament)
        for number, kind in ((1, "pool"), (1, "bracket"), (2, "bracket"), (3, "bracket")):
            for match in Match.objects.filter(
                tournament=self.tournament, sequence_number=number, **{f"{kind}__isnull": False}
            ).order_by("id"):
                self.score(match, 15 - match.id % 4, 9)
            if kind == "pool":
                self.set_status(Tournament.Status.LIVE)
                self.team_page(self.teams[0])
                self.assertEqual(self.tile("position"), ["In Bracket 1–8"])  # noqa: RUF001
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.status, Tournament.Status.COMPLETED)
        bracket = Bracket.objects.get()
        self.assertEqual(self.tournament.current_seeding, bracket.current_seeding)

        self.open_path("/standings")
        self.click('button:contains("Final placings")')
        self.wait_for_element("table tbody tr")
        placings = self.execute_script(
            "return [...document.querySelectorAll('table tbody tr')].map(r => "
            "[r.querySelector('th').textContent.trim(), r.querySelector('td a').textContent.trim()])"
        )
        self.open_path("/standings")
        self.click('button:contains("Brackets")')
        self.wait_for_element("[data-testid=bracket-places] li")
        places = self.execute_script(
            "return [...document.querySelectorAll('[data-testid=bracket-places] li')]"
            ".filter(li => li.offsetParent).map(li => li.querySelector('a').textContent.trim())"
        )
        self.assertEqual([name for _, name in placings], places)
        self.assertEqual([rank for rank, _ in placings], [str(n) for n in range(1, 9)])

    def team_page(self, team: Team) -> None:
        self.open_path(f"/team/{team.slug}")
        self.wait_for_element('[data-testid="tile-position"]')

    def tile(self, name: str) -> "list[str]":
        return self.get_text(f'[data-testid="tile-{name}"]').split("\n")[1:]

    def test_tiles_before_any_result_show_the_seed_and_no_goal_difference(self) -> None:
        self.make(4)
        utils.build_pool(self.tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4])
        self.schedule()
        utils.start_tournament(self.tournament)
        self.team_page(self.teams[1])
        self.assertEqual(self.tile("position"), ["Seed 2"])
        self.assertEqual(self.tile("gd"), [DASH])
        self.assertEqual(self.tile("spirit"), [DASH, "No spirit scores yet"])

    def test_an_unseeded_event_says_not_ranked_yet(self) -> None:
        self.make(4)
        with patch("server.tournament.utils.draw_order", sorted):
            response = self.api.put(
                f"/api/tournament/{self.tournament.id}/seeded",
                json.dumps({"seeded": False}),
                content_type="application/json",
            )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.tournament.refresh_from_db()
        utils.build_pool(self.tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4])
        self.schedule()
        utils.start_tournament(self.tournament)
        self.team_page(self.teams[0])
        self.assertEqual(self.tile("position"), ["Not ranked yet"])

    def test_a_swiss_bye_is_a_draw_in_the_team_record(self) -> None:
        self.make(5)
        utils.build_swiss_round(
            self.tournament, name="B", sequence_number=1, seeding=[1, 2, 3, 4, 5], num_rounds=2
        )
        self.schedule()
        utils.start_tournament(self.tournament)
        swiss = SwissRound.objects.get()
        bye_team = Team.objects.get(id=swiss.byes["1"])
        self.team_page(bye_team)
        self.assertEqual(self.tile("record"), ["0-0-1"])
        self.assertEqual(self.tile("gd"), [DASH])
