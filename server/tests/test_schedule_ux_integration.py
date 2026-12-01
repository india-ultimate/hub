"""The schedule opens on now, filters by team and names the teams in the grid."""

import datetime
import re
from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.tests import test_ui
from server.tests.base import create_player
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament import utils
from server.tournament.models import Match, Registration, Tournament, TournamentField
from server.utils import today

IST = datetime.timedelta(hours=5, minutes=30)
CARDS = "div.rounded-lg.border.bg-white"
ANCHOR = "[data-slot-anchor]"
ANCHOR_SLACK = 120
NOON = 12
UNSCHEDULED = "Time to be announced"


def at(hour: int, minute: int = 0) -> datetime.datetime:
    return datetime.datetime.combine(today(), datetime.time(hour, minute), tzinfo=datetime.UTC)


def team_of(match: Match, number: int) -> Team:
    team = match.team_1 if number == 1 else match.team_2
    if team is None:
        raise ValueError(f"match {match.id} has no team {number}")
    return team


FROZEN_CLOCK = """
(() => {{
  const fixed = {ms};
  const Real = Date;
  function Frozen(...args) {{
    if (!new.target) return new Real(fixed).toString();
    return args.length ? new Real(...args) : new Real(fixed);
  }}
  Frozen.now = () => fixed;
  Frozen.parse = Real.parse;
  Frozen.UTC = Real.UTC;
  Frozen.prototype = Real.prototype;
  window.Date = Frozen;
}})();
"""


def preload(case: BaseCase, source: str) -> None:
    """Run `source` before every page script, on Chrome (CDP) and Firefox (BiDi)."""
    if case.browser == "firefox":
        case.driver.script.add_preload_script(f"() => {{ {source} }}")
    else:
        case.driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": source})


@pytest.mark.django_db(transaction=True)
class TestScheduleUxIntegration(BaseCase):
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

    def make(self, title: str, count: int) -> Tournament:
        day = today()
        event = open_event(
            title=title,
            type="OPN",
            start_date=day - datetime.timedelta(days=1),
            end_date=day + datetime.timedelta(days=1),
        )
        tournament = Tournament.objects.create(event=event, status=Tournament.Status.SCHEDULING)
        teams = [Team.objects.create(name=f"{title} {chr(65 + i)}") for i in range(count)]
        tournament.teams.set(teams)
        tournament.initial_seeding = {str(i + 1): t.id for i, t in enumerate(teams)}
        tournament.save()
        return tournament

    def make_pool_day(self) -> "tuple[Tournament, list[Match]]":
        tournament = self.make("Pool", 4)
        utils.build_pool(tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4])
        utils.start_tournament(tournament)
        field = TournamentField.objects.create(name="Field 1", tournament=tournament)
        earlier, live, nxt, no_team, unscheduled, later = list(
            Match.objects.filter(tournament=tournament).order_by("id")
        )
        earlier.time = at(10)
        live.time = at(NOON - 1, 50)
        nxt.time = at(NOON + 1)
        no_team.time = at(NOON + 2)
        no_team.team_2 = None
        unscheduled.time = None
        later.time = at(NOON + 3)
        matches = [earlier, live, nxt, no_team, unscheduled, later]
        for match in matches:
            match.field = field
            match.save()
        return tournament, matches

    def freeze_clock(self) -> None:
        instant = at(NOON) - IST
        source = FROZEN_CLOCK.format(ms=int(instant.timestamp() * 1000))
        preload(self, source)

    def schedule_url(self, tournament: Tournament, query: str = "") -> str:
        return f"{APP_URL}/tournament/{tournament.event.slug}/schedule{query}"

    def wait_for_cards(self, count: int) -> None:
        for _ in range(40):
            if len(self.find_elements(CARDS)) == count:
                return
            self.sleep(0.25)
        self.assertEqual(len(self.find_elements(CARDS)), count)

    def anchor_top(self) -> float:
        return self.execute_script(
            f"return document.querySelector('{ANCHOR}').getBoundingClientRect().top"
        )

    def test_the_team_filter_narrows_cards_and_grid_and_deep_links(self) -> None:
        tournament, matches = self.make_pool_day()
        team = team_of(matches[1], 1)
        involved = [m for m in matches if team.id in (m.team_1_id, m.team_2_id)]
        slots = {m.time for m in involved if m.time}

        self.open(self.schedule_url(tournament, f"?team={team.slug}"))
        self.wait_for_element(CARDS, timeout=30)
        self.assertEqual(len(self.find_elements(CARDS)), len(involved))
        self.assertEqual(len(self.find_elements("table tbody tr")), len(slots))
        self.assertEqual(self.get_value("#team-filter"), team.slug)

        self.select_option_by_text("#team-filter", "All teams")
        self.wait_for_cards(len(matches))
        self.assertNotIn("team=", self.get_current_url())
        self.assertEqual(
            len(self.find_elements("table tbody tr")), len({m.time for m in matches if m.time})
        )

        self.select_option_by_text("#team-filter", team.name)
        self.wait_for_cards(len(involved))
        self.assertIn(f"team={team.slug}", self.get_current_url())

    def test_an_unknown_team_in_the_link_shows_everything(self) -> None:
        tournament, matches = self.make_pool_day()
        self.open(self.schedule_url(tournament, "?team=nobody"))
        self.wait_for_element(CARDS, timeout=30)
        self.assertEqual(len(self.find_elements(CARDS)), len(matches))

    def test_it_opens_on_the_live_slot_and_the_now_chip_returns_to_it(self) -> None:
        tournament, _ = self.make_pool_day()
        self.freeze_clock()
        self.set_window_size(1280, 400)
        self.open(self.schedule_url(tournament))
        self.wait_for_element(ANCHOR, timeout=30)
        self.assertTrue(self.get_text(ANCHOR).startswith("Now"), self.get_text(ANCHOR))
        for _ in range(20):
            if 0 <= self.anchor_top() < ANCHOR_SLACK:
                break
            self.sleep(0.25)
        self.assertTrue(0 <= self.anchor_top() < ANCHOR_SLACK, self.anchor_top())
        headers = [e.text.split(" ·")[0] for e in self.find_elements("h3.font-display")]
        self.assertEqual(headers, ["Earlier today", "Now", "Next", "Later", "Later", UNSCHEDULED])

        self.execute_script("window.scrollTo(0, 0)")
        self.click('button:contains("Now")')
        for _ in range(20):
            if 0 <= self.anchor_top() < ANCHOR_SLACK:
                break
            self.sleep(0.25)
        self.assertTrue(0 <= self.anchor_top() < ANCHOR_SLACK, self.anchor_top())

        first = Match.objects.filter(tournament=tournament, time__isnull=False).order_by("time")[0]
        team = team_of(first, 1)
        self.open(self.schedule_url(tournament, f"?team={team.slug}"))
        self.wait_for_element("div.rounded-lg.border.bg-white", timeout=30)
        self.sleep(1)
        self.assertLess(self.execute_script("return window.scrollY"), ANCHOR_SLACK)

    def test_unscheduled_and_null_team_matches_render_for_a_team_admin(self) -> None:
        tournament, matches = self.make_pool_day()
        unscheduled = matches[4]
        user = User.objects.create(username="cap", first_name="Cap", last_name="Tain")
        player = create_player(user)
        Registration.objects.create(
            event=tournament.event,
            team=team_of(matches[1], 1),
            player=player,
            role=Registration.Role.CAPTAIN,
        )
        self.sign_in_as(user)
        self.open(self.schedule_url(tournament))
        self.wait_for_text(UNSCHEDULED, timeout=30)
        self.assertEqual(len(self.find_elements(CARDS)), len(matches))
        self.assert_element(f'[id="{unscheduled.id}"]')
        self.assert_text("Time to be announced", f'[id="{unscheduled.id}"]')
        self.assert_element(f'[id="{matches[3].id}"]')

    def test_the_grid_names_the_teams_and_swiss_later_rounds_say_tbd(self) -> None:
        tournament = self.make("Swiss", 4)
        utils.build_swiss_round(
            tournament, name="B", sequence_number=1, seeding=[1, 2, 3, 4], num_rounds=2
        )
        field = TournamentField.objects.create(name="Field 1", tournament=tournament)
        for i, match in enumerate(Match.objects.filter(tournament=tournament).order_by("id")):
            match.time = at(9 + i)
            match.field = field
            match.save()
        utils.start_tournament(tournament)
        first = Match.objects.filter(tournament=tournament, swiss_round__isnull=False).order_by(
            "id"
        )[0]
        self.open(self.schedule_url(tournament))
        self.wait_for_element("table tbody tr", timeout=30)
        grid = self.get_text("table")
        self.assertIn(f"{team_of(first, 1).name} v {team_of(first, 2).name}", grid)
        self.assertRegex(grid, r"SW B - 2\n[1-4] v [1-4]\nTBD v TBD")
        self.assertNotRegex(grid, re.compile(r"SW B - 2\n[1-4] v [1-4]\n(?!TBD)"))
        title = self.get_attribute("table tbody td p[title]", "title")
        self.assertIn(" v ", title)

    def test_the_grid_marks_an_awaiting_score_and_unscheduled_shows_once(self) -> None:
        tournament, matches = self.make_pool_day()
        awaiting = matches[0]
        self.freeze_clock()
        self.open(self.schedule_url(tournament))
        self.wait_for_element("table tbody tr", timeout=30)
        grid = self.get_text("table")
        self.assertIn("Awaiting score", grid)
        self.assertIn(f"{team_of(awaiting, 1).name} v {team_of(awaiting, 2).name}", grid)
        counts = []
        for day in (1, 2, 3):
            self.click(f'button:contains("Day {day}")')
            self.sleep(0.5)
            counts.append(self.get_page_source().count(f">{UNSCHEDULED}<"))
        self.assertEqual(counts, [0, 1, 0])
