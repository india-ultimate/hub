"""A tournament page follows the user's teams, and any starred ones, at a glance."""

import datetime
import json
from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.tests import test_ui
from server.tests.base import create_player
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tests.test_schedule_ux_integration import (
    FROZEN_CLOCK,
    IST,
    NOON,
    at,
    preload,
    team_of,
)
from server.tournament import utils
from server.tournament.models import (
    Match,
    MatchStats,
    Registration,
    Tournament,
    TournamentField,
)
from server.utils import today

CARDS = "div.rounded-lg.border.bg-white"
FOLLOWING = "section[aria-label=Following]"
BLOCK_STORAGE = """
Object.defineProperty(window, 'localStorage', {
  get() { throw new Error('storage is blocked'); }
});
"""


@pytest.mark.django_db(transaction=True)
class TestFollowingIntegration(BaseCase):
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

    def make_tournament(self, title: str = "Follow") -> "tuple[Tournament, list[Match]]":
        day = today()
        event = open_event(
            title=title,
            type="OPN",
            start_date=day - datetime.timedelta(days=1),
            end_date=day + datetime.timedelta(days=1),
        )
        tournament = Tournament.objects.create(event=event, status=Tournament.Status.SCHEDULING)
        teams = [Team.objects.create(name=f"{title} {chr(65 + i)}") for i in range(4)]
        tournament.teams.set(teams)
        tournament.initial_seeding = {str(i + 1): t.id for i, t in enumerate(teams)}
        tournament.save()
        utils.build_pool(tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4])
        utils.start_tournament(tournament)
        field = TournamentField.objects.create(name="Field 1", tournament=tournament)
        matches = list(Match.objects.filter(tournament=tournament).order_by("id"))
        for i, match in enumerate(matches):
            match.time = at(NOON + 1 + i)
            match.field = field
            match.save()
        return tournament, matches

    def go_live(self, tournament: Tournament, match: Match) -> None:
        match.time = at(NOON - 1, 50)
        match.save()
        MatchStats.objects.create(
            match=match,
            tournament=tournament,
            initial_possession_id=match.team_1_id or 0,
            current_possession_id=match.team_1_id or 0,
            score_team_1=5,
            score_team_2=3,
        )

    def roster(self, tournament: Tournament, team: Team, name: str) -> User:
        user = User.objects.create(username=name, first_name=name, last_name="Player")
        Registration.objects.create(event=tournament.event, team=team, player=create_player(user))
        return user

    def freeze_clock(self) -> None:
        instant = at(NOON) - IST
        source = FROZEN_CLOCK.format(ms=int(instant.timestamp() * 1000))
        preload(self, source)

    def overview(self, tournament: Tournament) -> str:
        return f"{APP_URL}/tournament/{tournament.event.slug}"

    def star(self, team: Team) -> str:
        return f'button[aria-label="Follow {team.name}"]'

    def test_a_rostered_player_sees_the_live_and_next_game_of_their_team(self) -> None:
        tournament, matches = self.make_tournament()
        live = matches[0]
        self.go_live(tournament, live)
        team = team_of(live, 1)
        opponent = team_of(live, 2)
        others = [t for t in tournament.teams.all() if t.id not in (team.id, opponent.id)]
        other = others[0]
        against_team = next(m for m in matches if {m.team_1_id, m.team_2_id} == {team.id, other.id})
        against_team.time = at(NOON + 1)
        against_team.save()

        self.freeze_clock()
        self.sign_in_as(self.roster(tournament, team, "Live"))
        self.open(self.overview(tournament))
        self.wait_for_element(FOLLOWING, timeout=30)
        self.wait_for_text("LIVE", FOLLOWING, timeout=30)
        card = self.get_text(FOLLOWING)
        self.assertIn(team.name, card)
        self.assertIn("5\N{EN DASH}3", card)
        self.assertIn(f"vs {opponent.name}", card)
        self.assertIn("Field 1", card)
        self.assertIn("your team", card.lower())
        self.assertIn("Matches and roster", card)
        self.assert_element(
            f'{FOLLOWING} a[href$="/team/{team.slug}"]:contains("Matches and roster")'
        )
        self.assertEqual(self.find_elements(f"table {self.star(team)}"), [])
        self.assertEqual(len(self.find_elements("table tbody tr")), 4)
        self.assertEqual(len(self.find_elements("table tbody tr td")), 4 * 3)
        self.assert_element(f'{FOLLOWING} a[href$="/team/{team.slug}"]')
        self.assertEqual(self.find_elements(f"{FOLLOWING} button"), [])
        self.assertEqual(self.find_elements(f'[id="{live.id}"]'), [])

        self.sign_in_as(self.roster(tournament, other, "Next"))
        self.open(self.overview(tournament))
        self.wait_for_text("in ", FOLLOWING, timeout=30)
        card = self.get_text(FOLLOWING)
        self.assertIn(other.name, card)
        self.assertNotIn("LIVE", card)
        self.assertIn(f"vs {team_of(against_team, 1).name}", card)
        self.assertIn("1:00 pm", card)
        self.assertIn("in 1h", card)
        self.assertNotIn("0m", card)
        lines = card.splitlines()
        self.assertIn("1:00 pm · in 1h", lines)
        self.assertFalse([x for x in lines if x[:1] in ",·" or x[-1:] in ",·"])
        self.assertLess(
            lines.index("1:00 pm · in 1h"),
            lines.index(f"vs {team_of(against_team, 1).name}, Field 1"),
        )

    def test_a_signed_out_user_stars_a_team_and_the_card_shows_it_after_reload(self) -> None:
        tournament, matches = self.make_tournament()
        team = team_of(matches[0], 1)
        self.open(self.overview(tournament))
        self.wait_for_text("Follow a team to see its next game here", timeout=30)
        self.assertGreaterEqual(self.get_element("#follow-team").size["height"], 44)

        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/team/{team.slug}")
        self.wait_for_element(self.star(team), timeout=30)
        self.assertEqual(self.get_attribute(self.star(team), "aria-pressed"), "false")
        size = self.get_element(self.star(team)).size
        self.assertGreaterEqual(min(size["width"], size["height"]), 44)
        self.click(self.star(team))
        self.assertEqual(self.get_attribute(self.star(team), "aria-pressed"), "true")

        self.open(self.overview(tournament))
        self.wait_for_element(FOLLOWING, timeout=30)
        self.assertIn(team.name, self.get_text(FOLLOWING))
        self.assert_element(f'{FOLLOWING} a[href$="/team/{team.slug}"]')
        self.assertEqual(self.get_attribute(f"{FOLLOWING} button", "aria-pressed"), "true")
        self.click(f"{FOLLOWING} button")
        self.wait_for_text("Follow a team to see its next game here", timeout=10)

    def test_the_standings_star_works_and_the_table_columns_are_unchanged(self) -> None:
        tournament, _ = self.make_tournament()
        team = Team.objects.get(id=tournament.initial_seeding["2"])
        rows = "table tbody tr"
        self.open(self.overview(tournament))
        self.wait_for_element(rows, timeout=30)
        ranks = [e.text for e in self.find_elements("table tbody tr th")]
        names = [e.text for e in self.find_elements("table tbody tr td:nth-child(2)")]
        self.assertEqual(len(names), 4)
        self.assertEqual(sorted(names), sorted(t.name for t in tournament.teams.all()))
        self.assertEqual(len(self.find_elements("table")), 1)

        self.click(f"table {self.star(team)}")
        self.assertEqual(self.get_attribute(f"table {self.star(team)}", "aria-pressed"), "true")
        self.wait_for_element(FOLLOWING, timeout=10)
        self.assertEqual([e.text for e in self.find_elements("table tbody tr th")], ranks)
        self.assertEqual(
            [e.text for e in self.find_elements("table tbody tr td:nth-child(2)")], names
        )
        self.assertEqual(len(self.find_elements("table")), 1)

    def test_the_schedule_filters_to_the_followed_teams(self) -> None:
        tournament, matches = self.make_tournament()
        team = team_of(matches[0], 1)
        involved = [m for m in matches if team.id in (m.team_1_id, m.team_2_id)]
        schedule = f"{APP_URL}/tournament/{tournament.event.slug}/schedule"

        self.open(schedule)
        self.wait_for_element(CARDS, timeout=30)
        self.assertEqual(len(self.find_elements(CARDS)), len(matches))
        self.assertNotIn("Following", self.get_text("#team-filter"))

        self.open(self.overview(tournament))
        self.wait_for_element(self.star(team), timeout=30)
        self.click(self.star(team))
        self.open(schedule)
        self.wait_for_element(CARDS, timeout=30)
        self.select_option_by_text("#team-filter", "☆ Following")
        for _ in range(40):
            if len(self.find_elements(CARDS)) == len(involved):
                break
            self.sleep(0.25)
        self.assertEqual(len(self.find_elements(CARDS)), len(involved))
        self.assertIn("team=following", self.get_current_url())

        self.open(f"{schedule}?team=following")
        self.wait_for_element(CARDS, timeout=30)
        self.assertEqual(self.get_value("#team-filter"), "following")
        self.assertEqual(len(self.find_elements(CARDS)), len(involved))

    def test_blocked_storage_leaves_the_pages_working(self) -> None:
        tournament, matches = self.make_tournament()
        team = team_of(matches[0], 1)
        preload(self, BLOCK_STORAGE)
        self.open(self.overview(tournament))
        self.wait_for_text("Overall Standings", timeout=30)
        self.wait_for_text("Follow a team to see its next game here")
        self.click(self.star(team))
        self.assertEqual(self.get_attribute(self.star(team), "aria-pressed"), "false")
        self.assert_text("Following needs browser storage, which is turned off in this browser.")
        self.assertEqual(len(self.find_elements("table tbody tr")), 4)

        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/team/{team.slug}")
        self.wait_for_element(self.star(team), timeout=30)
        self.click(self.star(team))
        self.assertEqual(self.get_attribute(self.star(team), "aria-pressed"), "false")
        self.wait_for_text(team.name)

    def test_a_fourth_star_is_disabled_with_its_reason(self) -> None:
        tournament, _ = self.make_tournament()
        teams = list(tournament.teams.order_by("id"))
        reason = "You can follow up to 3 teams. Unfollow one first."
        self.open(self.overview(tournament))
        self.wait_for_element("table tbody tr", timeout=30)
        for team in teams[:3]:
            self.click(f"table {self.star(team)}")
        last = f"table {self.star(teams[3])}"
        self.assertEqual(self.get_attribute(last, "aria-disabled"), "true")
        self.assert_text(reason)
        self.click(last)
        self.assertEqual(self.get_attribute(last, "aria-pressed"), "false")
        self.assertEqual(len(self.find_elements(f"{FOLLOWING} li")), 3)

        self.click(f"table {self.star(teams[0])}")
        self.assert_element_absent(f'{last}[aria-disabled="true"]')
        self.assert_text_not_visible(reason)

    def test_stars_saved_beyond_the_cap_never_show_as_followed(self) -> None:
        tournament, _ = self.make_tournament()
        teams = list(tournament.teams.order_by("id"))
        self.open(self.overview(tournament))
        self.wait_for_element("table tbody tr", timeout=30)
        ids = json.dumps([t.id for t in teams])
        self.execute_script(f"localStorage.setItem('follow:{tournament.event.slug}', '{ids}')")
        self.open(self.overview(tournament))
        self.wait_for_element(FOLLOWING, timeout=30)
        self.assertEqual(len(self.find_elements(f"{FOLLOWING} li")), 3)
        pressed = self.find_elements('table button[aria-pressed="true"]')
        self.assertEqual(len(pressed), 3)
        extra = f"table {self.star(teams[3])}"
        self.assertEqual(self.get_attribute(extra, "aria-pressed"), "false")
        self.assertEqual(self.get_attribute(extra, "aria-disabled"), "true")
