"""The bracket tab shows rounds and places, and its tiles lead to the cards."""

import datetime
import json
from contextlib import ExitStack
from http import HTTPStatus

import pytest
from django.test import Client
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.tests import test_ui
from server.tests.base import create_player
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament import utils
from server.tournament.models import (
    Bracket,
    Match,
    Registration,
    Tournament,
    TournamentField,
)
from server.utils import today

NAMES = ["Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf", "Hotel"]
IST = datetime.timedelta(hours=5, minutes=30)
TREE = "[data-testid=bracket-tree]"
TABS = "[data-testid=bracket-tabs]"
PLACES = "[data-testid=bracket-places]"
CARDS = "div.rounded-lg.border.bg-white"
DESKTOP = (1280, 1200)
PHONE = (500, 1200)


@pytest.mark.django_db(transaction=True)
class TestBracketViewIntegration(BaseCase):
    sign_in_as = test_ui.TestIntegration.sign_in_as

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def build(self, name: str, count: int) -> Bracket:
        day = today()
        event = open_event(
            title=f"Bracket {count}",
            type="OPN",
            start_date=day - datetime.timedelta(days=1),
            end_date=day + datetime.timedelta(days=1),
        )
        self.tournament = Tournament.objects.create(event=event, status=Tournament.Status.LIVE)
        teams = [Team.objects.create(name=NAMES[i]) for i in range(count)]
        self.tournament.teams.set(teams)
        self.tournament.initial_seeding = {str(i + 1): t.id for i, t in enumerate(teams)}
        self.tournament.current_seeding = self.tournament.initial_seeding
        self.tournament.save()
        bracket = utils.build_bracket(self.tournament, name=name, sequence_number=1)
        seeding = {str(i + 1): t.id for i, t in enumerate(teams)}
        bracket.initial_seeding = seeding
        bracket.current_seeding = dict(seeding)
        bracket.save()
        for match in Match.objects.filter(bracket=bracket, sequence_number=1):
            match.team_1 = teams[match.placeholder_seed_1 - 1]
            match.team_2 = teams[match.placeholder_seed_2 - 1]
            match.status = Match.Status.SCHEDULED
            match.save()
        field = TournamentField.objects.create(name="Field 1", tournament=self.tournament)
        start = datetime.datetime.combine(today(), datetime.time(9), tzinfo=datetime.UTC)
        for i, match in enumerate(Match.objects.filter(bracket=bracket).order_by("id")):
            match.time = start + datetime.timedelta(minutes=10 * i)
            match.field = field
            match.save()
        self.api = Client()
        self.api.force_login(
            User.objects.create_user("s@example.com", "s@example.com", "pw", is_staff=True)
        )
        return bracket

    def play_round(self, number: int) -> None:
        for match in Match.objects.filter(bracket__isnull=False, sequence_number=number).order_by(
            "id"
        ):
            response = self.api.post(
                f"/api/match/{match.id}/score",
                json.dumps({"team_1_score": 15, "team_2_score": 9}),
                content_type="application/json",
            )
            self.assertEqual(response.status_code, HTTPStatus.OK, response.content)

    def go_live(self, match: Match) -> None:
        match.refresh_from_db()
        match.time = datetime.datetime.now(datetime.UTC) + IST - datetime.timedelta(minutes=10)
        match.status = Match.Status.SCHEDULED
        match.save()

    def open_bracket(self, size: "tuple[int, int]") -> None:
        self.set_window_size(*size)
        self.open(f"{APP_URL}/tournament/{self.tournament.event.slug}/standings")
        self.click('button:contains("Brackets")')
        self.wait_for_text("All matches")

    def weight(self, selector: str) -> str:
        return self.execute_script(
            f"return getComputedStyle(document.querySelector('{selector}')).fontWeight"
        )

    def mid_way(self) -> Bracket:
        bracket = self.build("1-8", 8)
        self.play_round(1)
        self.go_live(Match.objects.filter(bracket=bracket, sequence_number=2).order_by("id").first())  # type: ignore[arg-type]
        return bracket

    def test_a_bracket_mid_way_on_desktop_shows_the_tree(self) -> None:
        self.mid_way()
        self.open_bracket(DESKTOP)
        self.assert_element(TREE)
        self.assert_element_not_visible(TABS)
        self.assertEqual(len(self.find_elements(f"{TREE} [data-winner=true]")), 4)
        self.assertGreaterEqual(int(self.weight(f"{TREE} [data-winner=true] span")), 700)
        self.assert_text("LIVE", TREE)
        self.assert_text("→ 5–8", TREE)  # noqa: RUF001
        self.assert_text("In line", PLACES)
        self.assert_text_not_visible("Final", PLACES)
        self.assertEqual(len(self.find_elements(f"{PLACES} li")), 4)
        self.assert_text("1st–2nd", PLACES)  # noqa: RUF001
        self.assert_text("Alpha/Delta v Bravo/Charlie", PLACES)
        self.assert_text("Winner of Alpha v Delta", TREE)

    def test_the_phone_opens_on_the_round_in_progress(self) -> None:
        bracket = self.mid_way()
        self.open_bracket(PHONE)
        self.assert_element_not_visible(TREE)
        self.assert_text("LIVE", TABS)
        active = f"#bracket-{bracket.id}-r2-tab"
        self.assertIn("text-white", self.get_attribute(active, "class"))
        self.assertEqual(len(self.find_elements(f"{TABS} [data-winner=true]")), 0)
        self.click(f"#bracket-{bracket.id}-r1-tab")
        self.assertEqual(len(self.find_elements(f"{TABS} [data-winner=true]")), 4)
        self.click('button:contains("Places")')
        self.assert_text("In line", f"{TABS} {PLACES}")

    def test_places_are_final_after_the_last_round(self) -> None:
        bracket = self.build("1-8", 8)
        for number in (1, 2, 3):
            self.play_round(number)
        self.open_bracket(DESKTOP)
        self.assert_text("Final", PLACES)
        self.assert_text_not_visible("In line", PLACES)
        self.open_bracket(PHONE)
        self.assertIn(
            "text-white", self.get_attribute(f"#bracket-{bracket.id}-rplaces-tab", "class")
        )
        self.assert_text_not_visible("In line", f"{TABS} {PLACES}")

    def test_a_six_team_bracket_uses_tabs_on_desktop(self) -> None:
        bracket = self.build("1-6", 6)
        self.open_bracket(DESKTOP)
        self.assert_element_not_present(TREE)
        self.assert_element(TABS)
        for label in ("Round 1", "Round 2", "Round 3", "Places"):
            self.assert_element(f'{TABS} button:contains("{label}")')
        self.assertIn("text-white", self.get_attribute(f"#bracket-{bracket.id}-r1-tab", "class"))

    def test_a_tile_opens_all_matches_at_its_card(self) -> None:
        bracket = self.build("1-8", 8)
        self.open_bracket(DESKTOP)
        self.assert_element_not_visible(CARDS)
        tile = f"{TREE} [data-testid=bracket-match]"
        match_id = self.get_attribute(tile, "data-match-ref")
        self.click(tile)
        self.assert_element("details[open][data-testid=all-matches]")
        self.assert_element(f'[id="{match_id}"].ring-2')
        self.assert_element(f'[id="{match_id}"]')
        self.assertEqual(
            len(self.find_elements(CARDS)), Match.objects.filter(bracket=bracket).count()
        )
        self.assertEqual(len(self.find_elements(f'[id="{match_id}"]')), 1)

    def test_places_wait_for_the_first_result(self) -> None:
        self.build("1-8", 8)
        self.open_bracket(DESKTOP)
        self.assert_text("Places are decided after the games.", PLACES)
        self.assertEqual(len(self.find_elements(f"{PLACES} li")), 0)

    def test_a_team_admin_gets_all_matches_open_once_and_a_ring_on_their_tile(self) -> None:
        self.mid_way()
        captain = User.objects.create_user("c@example.com", "c@example.com", "pw")
        Registration.objects.create(
            event=self.tournament.event,
            team=Team.objects.get(name="Alpha"),
            player=create_player(captain),
            role=Registration.Role.CAPTAIN,
        )
        self.sign_in_as(captain)
        self.open_bracket(DESKTOP)
        self.assert_element("details[open][data-testid=all-matches]")
        self.assert_element(f"{TREE} [data-followed=true]")
        self.click("[data-testid=all-matches] summary")
        self.assert_element("details[data-testid=all-matches]:not([open])")
        slug = self.tournament.event.slug
        self.execute_script(f"__queryClient.invalidateQueries({{queryKey: ['matches', '{slug}']}})")
        self.sleep(2)
        self.assert_element("details[data-testid=all-matches]:not([open])")

    def test_with_two_brackets_the_admin_still_gets_all_matches_open(self) -> None:
        self.build("1-4", 8)
        utils.build_bracket(self.tournament, name="5-8", sequence_number=1)
        captain = User.objects.create_user("c2@example.com", "c2@example.com", "pw")
        Registration.objects.create(
            event=self.tournament.event,
            team=Team.objects.get(name="Alpha"),
            player=create_player(captain),
            role=Registration.Role.CAPTAIN,
        )
        self.sign_in_as(captain)
        self.open_bracket(DESKTOP)
        self.assert_element("details[open][data-testid=all-matches]")
        self.assert_element(f"{TREE} [data-followed=true]")

    def test_the_team_page_shows_where_each_slot_came_from(self) -> None:
        self.mid_way()
        alpha = Team.objects.get(name="Alpha")
        self.open(f"{APP_URL}/tournament/{self.tournament.event.slug}/team/{alpha.slug}")
        self.wait_for_text("Winner of 1v8", timeout=30)
