"""Ready to play: the registration step, the team roster and the directors' page."""

import datetime
import os
from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.accreditation.models import Accreditation
from server.core.models import Player, Team, User
from server.tests import test_ui
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament.models import Registration, Tournament

SHOTS = os.environ.get("ELIGIBILITY_SHOTS", "")


def accredit(user: User) -> None:
    Accreditation.objects.create(
        player=Player.objects.get(user=user),
        level="STD",
        date=datetime.date(2026, 1, 1),
        expiry_date=datetime.date(2030, 1, 1),
        certificate="c.pdf",
    )


@pytest.mark.django_db(transaction=True)
class TestReadyToPlay(BaseCase):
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

    def setUp(self, masterqa_mode: bool = False) -> None:
        super().setUp()
        self.set_window_size(390, 844)
        self.event = open_event(title="Nationals")
        self.tournament = Tournament.objects.create(event=self.event)
        self.director = test_ui.make_player("dir@example.com", first="Dee", last="Rector")
        self.tournament.directors.add(self.director)
        self.admin = test_ui.make_player("admin@example.com", first="Ada", last="Min")
        self.team = self.team_of("Goosebumps", self.admin)
        self.asha = test_ui.make_player("asha@example.com", first="Asha", last="Rao")
        self.meera = test_ui.make_player("meera@example.com", first="Meera", last="Shah")
        accredit(self.meera)
        for user in (self.asha, self.meera):
            self.roster(user, self.team)

    def team_of(self, name: str, admin: User | None = None) -> Team:
        team = Team.objects.create(name=name)
        if admin is not None:
            team.admins.add(admin)
        self.tournament.teams.add(team)
        return team

    def roster(self, user: User, team: Team) -> None:
        Registration.objects.create(
            event=self.event, team=team, player=Player.objects.get(user=user)
        )

    def shot(self, name: str) -> None:
        if SHOTS:
            self.driver.save_screenshot(f"{SHOTS}/{name}.png")

    # The registration page ##########

    def test_ready_to_play_lists_only_people_with_gaps(self) -> None:
        self.sign_in_as(self.admin)
        self.open(f"{APP_URL}/tournament/{self.event.slug}/team/{self.team.slug}/registration")
        step = '//section[@aria-labelledby="step-ready"]'
        self.assert_element(step)
        # Paying isn't the end of it while someone still can't play.
        self.assert_text("1 still needs something to play")
        self.assert_element_absent('//*[contains(., "You\'re all set")]')
        self.assert_text("Ready to play", step)
        self.assert_text("1 of 2 ready", step)
        # Only Asha or her guardian can add it, so her admin gets no button.
        self.assert_element_absent(f'{step}//a[contains(., "Add accreditation")]')
        self.assert_text("Only Asha Rao or a guardian can add this", step)
        self.assert_text("Asha Rao", step)
        self.assert_element_not_visible(f'{step}//*[contains(text(), "Meera Shah")]')
        self.scroll_to(step)
        self.shot("ready-to-play-390-collapsed")
        self.click(f'{step}//summary[contains(., "1 other is ready")]')
        self.assert_text("Meera Shah", step)
        self.scroll_to(step)
        self.shot("ready-to-play-390-step")
        self.set_window_size(1280, 900)
        self.scroll_to(step)
        self.shot("ready-to-play-1280")

    # The team page ##########

    def roster_tab(self) -> None:
        self.open(f"{APP_URL}/tournament/{self.event.slug}/team/{self.team.slug}")
        self.click('//button[normalize-space()="Roster"]')
        self.assert_text("Asha Rao")

    def test_team_admin_sees_bar_and_chips(self) -> None:
        self.sign_in_as(self.admin)
        self.roster_tab()
        bar = '//button[contains(., "ready to play")]'
        self.assert_text("1 of 2 ready to play", bar)
        self.assert_element('//span[contains(., "Accreditation")]')
        self.assert_element('//span[normalize-space()="Ready"]')
        self.shot("roster-ready-390")
        self.assert_text("No non-players yet")
        self.click(bar)
        self.assert_element_not_visible('//*[contains(text(), "Meera Shah")]')
        self.assert_text("Asha Rao")
        self.assert_element_absent('//*[contains(text(), "No non-players yet")]')
        self.shot("roster-ready-390-filtered")

    def test_player_sees_only_own_chip(self) -> None:
        self.sign_in_as(self.meera)
        self.roster_tab()
        self.assert_element('//span[normalize-space()="Ready"]')
        self.assertEqual(len(self.find_elements('//span[normalize-space()="Ready"]')), 1)
        self.assert_element_absent('//button[contains(., "ready to play")]')
        self.assert_element_absent('//span[contains(., "Accreditation")]')
        self.shot("roster-player-390")

    def test_public_sees_no_readiness(self) -> None:
        self.roster_tab()
        self.assert_element_absent('//button[contains(., "ready to play")]')
        self.assert_element_absent('//span[normalize-space()="Ready"]')

    def test_a_mixed_roster_can_be_narrowed_to_one_side(self) -> None:
        Player.objects.filter(user__in=[self.asha, self.meera]).update(match_up="F")
        self.roster(test_ui.make_player("ravi@example.com", first="Ravi", last="Kumar"), self.team)
        self.roster_tab()
        players = '//section[h2[starts-with(normalize-space(), "Players")]]'
        self.assert_element('//h2[normalize-space()="Players (3)"]')
        self.click("button#fmp-tab")
        self.assert_element('//h2[normalize-space()="Players (2)"]')
        # Screen readers hear which side is picked, not just see it.
        self.assertEqual("true", self.get_attribute("button#fmp-tab", "aria-pressed"))
        self.assertEqual("false", self.get_attribute("button#all-players-tab", "aria-pressed"))
        self.assert_text("Asha Rao", players)
        self.assert_text("Meera Shah", players)
        self.assert_element_not_visible('//*[contains(text(), "Ravi Kumar")]')
        self.click("button#mmp-tab")
        self.assert_element('//h2[normalize-space()="Players (1)"]')
        self.assert_text("Ravi Kumar", players)
        self.click("button#all-players-tab")
        self.assert_element('//h2[normalize-space()="Players (3)"]')

    def test_the_gaps_filter_works_with_a_side(self) -> None:
        Player.objects.filter(user__in=[self.asha, self.meera]).update(match_up="F")
        ravi = test_ui.make_player("ravi@example.com", first="Ravi", last="Kumar")
        accredit(ravi)
        self.roster(ravi, self.team)
        self.sign_in_as(self.admin)
        self.roster_tab()
        self.click('//button[contains(., "ready to play")]')
        # Only Asha has a gap: her side shows her alone, the other side nobody.
        self.click("button#fmp-tab")
        self.assert_text("Asha Rao", '//section[h2[starts-with(., "Players")]]')
        self.assert_element_not_visible('//*[contains(text(), "Meera Shah")]')
        self.click("button#mmp-tab")
        self.assert_element_absent('//h2[starts-with(., "Players")]')

    def test_a_roster_of_one_side_has_no_side_filter(self) -> None:
        # Everyone here matches up male, as at a school event's boys' team.
        self.roster_tab()
        self.assert_element('//h2[normalize-space()="Players (2)"]')
        self.assert_element_absent("button#fmp-tab")

    def test_a_player_with_no_match_up_turns_the_side_filter_off(self) -> None:
        # The filter would hide Meera under both sides, so it isn't offered.
        Player.objects.filter(user=self.asha).update(match_up="F")
        Player.objects.filter(user=self.meera).update(match_up="")
        self.roster(test_ui.make_player("ravi@example.com", first="Ravi", last="Kumar"), self.team)
        self.roster_tab()
        self.assert_element('//h2[normalize-space()="Players (3)"]')
        self.assert_element_absent("button#fmp-tab")

    def test_an_opens_roster_has_no_side_filter(self) -> None:
        type(self.event).objects.filter(pk=self.event.pk).update(type="OPN")
        Player.objects.filter(user=self.asha).update(match_up="F")
        self.roster_tab()
        self.assert_element('//h2[normalize-space()="Players (2)"]')
        self.assert_element_absent("button#fmp-tab")

    # The directors' page ##########

    def test_director_sees_not_ready_first(self) -> None:
        for name in ("Bees", "Chakra"):
            team = self.team_of(name)
            user = test_ui.make_player(f"{name}@example.com", first=name, last="Player")
            accredit(user)
            self.roster(user, team)
        self.sign_in_as(self.director)
        self.open(f"{APP_URL}/tournament/{self.event.slug}/eligibility")
        self.assert_text("Ready to play", "h1")
        self.assert_text("2 of 3")
        self.assert_attribute('//button[contains(., "Not ready (1)")]', "aria-pressed", "true")
        self.assert_text("Goosebumps")
        self.assert_element_absent('//*[contains(text(), "Chakra")]')
        self.assert_text("Accreditation 1")
        self.shot("eligibility-390-not-ready")
        asha = Player.objects.get(user=self.asha)
        self.assertTrue(
            self.get_attribute('//a[contains(., "Asha Rao")]', "href").endswith(
                f"/player/{asha.slug}"
            )
        )
        self.shot("eligibility-390")
        self.click('//button[normalize-space()="All"]')
        self.assert_text("Chakra")
        self.shot("eligibility-390-all")
        self.set_window_size(1280, 900)
        self.shot("eligibility-1280")
        self.type('input[type="search"]', "Bee")
        self.assert_text("Bees")
        self.assert_element_absent('//*[contains(text(), "Chakra")]')

    TILE = '//a[contains(., "Ready to play")]'

    def tournament_page(self, signed_in: bool = True) -> None:
        self.open(f"{APP_URL}/tournament/{self.event.slug}")
        self.assert_text("Schedule")
        if signed_in:
            # Who's signed in arrives after the page; the tile waits on it too.
            self.wait_for_element_present('[aria-label="My account"]')

    def test_tournament_page_shows_directors_the_way_in(self) -> None:
        self.tournament_page(signed_in=False)
        self.assert_element_absent(self.TILE)
        self.sign_in_as(self.admin)
        self.tournament_page()
        self.assert_element_absent(self.TILE)
        self.sign_in_as(self.director)
        self.tournament_page()
        self.assert_text("1 of 2 players ready", self.TILE)
        self.assert_text("Directors only", self.TILE)
        self.shot("tournament-tile-390")
        self.set_window_size(1280, 900)
        self.shot("tournament-tile-1280")
        accredit(self.asha)
        self.tournament_page()
        self.assert_text("All 2 players ready", self.TILE)
        self.shot("tournament-tile-1280-all-ready")
        self.click(self.TILE)
        self.assert_text("Ready to play", "h1")

    def test_tournament_tile_follows_who_may_manage(self) -> None:
        elsewhere = Tournament.objects.create(event=open_event(title="Regionals"))
        other = test_ui.make_player("other@example.com", first="Oth", last="Er")
        elsewhere.directors.add(other)
        self.sign_in_as(other)
        self.tournament_page()
        self.assert_element_absent(self.TILE)
        staff = test_ui.make_player("staff@example.com", first="Sta", last="Ff")
        User.objects.filter(pk=staff.pk).update(is_staff=True)
        self.sign_in_as(staff)
        self.tournament_page()
        self.assert_text("1 of 2 players ready", self.TILE)
        Tournament.objects.filter(pk=self.tournament.pk).update(use_uc_registrations=True)
        self.sign_in_as(self.director)
        self.tournament_page()
        self.assert_element_absent(self.TILE)

    def test_team_admin_gets_no_access(self) -> None:
        self.sign_in_as(self.admin)
        self.open(f"{APP_URL}/tournament/{self.event.slug}/eligibility")
        self.assert_text("Only this tournament's directors and staff can see this.")
        self.shot("eligibility-403-390")

    def test_manager_links_to_page(self) -> None:
        self.set_window_size(1280, 900)
        self.sign_in_as(self.director)
        self.open(f"{APP_URL}/tournament-manager")
        self.select_option_by_text("select", "Nationals")
        link = '//a[contains(., "Ready to play")]'
        self.assertTrue(
            self.get_attribute(link, "href").endswith(f"/tournament/{self.event.slug}/eligibility")
        )
        self.scroll_to(link)
        self.shot("manager-link-1280")

    def test_no_teams_yet(self) -> None:
        empty = Tournament.objects.create(event=open_event(title="Empty Open"))
        empty.directors.add(self.director)
        self.sign_in_as(self.director)
        self.open(f"{APP_URL}/tournament/{empty.event.slug}/eligibility")
        self.assert_text("No teams registered yet.")
        self.assert_element_absent('input[type="search"]')
        self.assert_element_absent('//button[contains(., "Not ready")]')
        self.shot("eligibility-empty-390")

    def test_filter_lets_go_when_the_last_gap_is_fixed(self) -> None:
        self.sign_in_as(self.admin)
        self.roster_tab()
        self.click('//button[contains(., "ready to play")]')
        self.assert_element_not_visible('//*[contains(text(), "Meera Shah")]')
        accredit(self.asha)
        # Coming back to the tab refreshes who is ready.
        self.execute_script("window.dispatchEvent(new Event('focus'))")
        self.assert_text("2 of 2 ready to play")
        self.assert_text("Meera Shah")
        self.assert_text("Asha Rao")
        self.shot("roster-all-ready-390")
