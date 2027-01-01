"""A director chooses seeded or unseeded in the manager, and redraws."""

import datetime
from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.tests import test_ui
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament import utils
from server.tournament.models import Match, Tournament, TournamentField

NAMES = ["Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot"]
ORDER = "#seeding-order .sortable"


@pytest.mark.django_db(transaction=True)
class TestTournamentSeedingIntegration(BaseCase):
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

    def open_manager(self, status: str = Tournament.Status.SCHEDULING) -> Tournament:
        tournament = Tournament.objects.create(
            event=open_event(title="Nationals", type="OPN"), status=status
        )
        teams = [Team.objects.create(name=name) for name in NAMES]
        tournament.teams.set(teams)
        tournament.initial_seeding = {str(i + 1): team.id for i, team in enumerate(teams)}
        tournament.save()
        staff = User.objects.create_user(
            "staff@example.com", "staff@example.com", "pw", is_staff=True
        )
        self.sign_in_as(staff)
        self.open(f"{APP_URL}/tournament-manager")
        self.select_option_by_text("select#tournaments", "Nationals")
        self.wait_for_text("Seeding")
        return tournament

    def drawn_names(self, tournament: Tournament) -> list[str]:
        tournament.refresh_from_db()
        by_id = {team.id: team.name for team in tournament.teams.all()}
        seeding = tournament.initial_seeding
        return [by_id[seeding[str(i + 1)]] for i in range(len(seeding))]

    def shown_names(self) -> list[str]:
        self.wait_for_element(ORDER)
        return self.execute_script(
            f"return [...document.querySelectorAll('{ORDER}')]"
            ".map(row => row.firstElementChild.children[1].textContent)"
        )

    def test_switch_to_unseeded_shows_draw_and_redraw(self) -> None:
        tournament = self.open_manager()
        self.assert_element("#seeding-seeded[aria-pressed='true']")
        self.assert_element('button:contains("Update Seeding")')
        self.assert_element_not_visible("#seeding-redraw")

        self.click("#seeding-unseeded")
        self.click("#seeding-confirm")
        self.wait_for_element("#seeding-unseeded[aria-pressed='true']")
        self.wait_for_element("#seeding-redraw")
        self.assert_element('button:contains("Save draw order")')
        self.assert_text("Draw order", "#seeding-order-heading")
        self.assert_text(
            "Only staff see this order. The public sees teams A\u2013Z until the first score is in."
        )

        tournament.refresh_from_db()
        self.assertFalse(tournament.seeded)
        self.assertEqual(self.drawn_names(tournament), self.shown_names())

    def test_confirm_required_before_draw(self) -> None:
        tournament = self.open_manager()
        self.click("#seeding-unseeded")
        self.assert_text("Replaces the current order with a random draw")
        self.assert_element('[role="group"][aria-label="Confirm draw"]')
        self.assert_element("#seeding-unseeded.ring-yellow-400")
        self.assert_text("Switch and draw", "#seeding-confirm")
        tournament.refresh_from_db()
        self.assertTrue(tournament.seeded)

        self.click("#seeding-cancel")
        self.assert_text_not_visible("Replaces the current order with a random draw")
        self.assert_element("#seeding-seeded[aria-pressed='true']")
        tournament.refresh_from_db()
        self.assertTrue(tournament.seeded)
        self.assertEqual(NAMES, self.drawn_names(tournament))

    def test_redraw_updates_list(self) -> None:
        tournament = self.open_manager()
        self.click("#seeding-unseeded")
        self.click("#seeding-confirm")
        self.wait_for_element("#seeding-redraw")

        self.click("#seeding-redraw")
        self.click("#seeding-confirm")
        self.wait_for_element_not_visible("#seeding-confirm")
        after = self.drawn_names(tournament)
        self.assertEqual(sorted(NAMES), sorted(after))
        self.assertEqual(after, self.shown_names())

    def test_unseeded_order_can_be_sorted_and_saved(self) -> None:
        tournament = self.open_manager()
        self.click("#seeding-unseeded")
        self.click("#seeding-confirm")
        self.wait_for_element("#seeding-unseeded[aria-pressed='true']")

        self.click("#seeding-sort")
        self.assertEqual(sorted(NAMES), self.shown_names())
        self.assert_text("Use Save draw order to keep it.", "#seeding-unsaved")
        self.click('button:contains("Save draw order")')
        self.wait_for_text_not_visible("Not saved yet.")

        self.wait_for_ready_state_complete()
        for _ in range(20):
            if self.drawn_names(tournament) == sorted(NAMES):
                break
            self.sleep(0.25)
        self.assertEqual(sorted(NAMES), self.drawn_names(tournament))
        self.assertFalse(tournament.seeded)

    def test_a_team_moves_with_the_up_and_down_buttons(self) -> None:
        tournament = self.open_manager()
        self.assert_element_present('button[aria-label="Move Alpha up"]:disabled.invisible')
        self.click('button[aria-label="Move Alpha down"]')
        self.click('button[aria-label="Move Foxtrot up"]')
        moved = ["Bravo", "Alpha", "Charlie", "Delta", "Foxtrot", "Echo"]
        self.assertEqual(moved, self.shown_names())
        self.assert_text("Use Update Seeding to keep it.", "#seeding-unsaved")
        self.click('button:contains("Update Seeding")')
        self.wait_for_text_not_visible("Not saved yet.")
        for _ in range(20):
            if self.drawn_names(tournament) == moved:
                break
            self.sleep(0.25)
        self.assertEqual(moved, self.drawn_names(tournament))

    def focused_label(self) -> str:
        script = "return document.activeElement.getAttribute('aria-label')"
        for _ in range(20):  # focus comes back after the row has moved
            if label := self.execute_script(script):
                return label
            self.sleep(0.1)
        return self.execute_script(script)

    def test_keyboard_focus_stays_with_the_moved_team(self) -> None:
        self.open_manager()
        self.click('button[aria-label="Move Bravo up"]')
        self.assertEqual(["Bravo", "Alpha"], self.shown_names()[:2])
        # Bravo is first now, so its up button is gone: focus moves to its down button.
        self.assertEqual("Move Bravo down", self.focused_label())
        self.wait_for_text("Bravo moved to 1 of 6", "#seeding-moved")
        self.click('button[aria-label="Move Alpha down"]')
        self.assertEqual("Move Alpha down", self.focused_label())

    def test_a_failed_save_keeps_the_unsaved_note(self) -> None:
        tournament = self.open_manager()
        self.click('button[aria-label="Move Alpha down"]')
        self.execute_script(
            "const real = window.fetch;"
            "window.fetch = (url, opts) => String(url).includes('/api/tournament/update/')"
            ' ? Promise.resolve(new Response(\'{"message": "Offline"}\', {status: 503}))'
            " : real(url, opts);"
        )
        self.click('button:contains("Update Seeding")')
        self.wait_for_text("Offline")
        self.assert_text("Not saved yet.")
        self.assertEqual(NAMES, self.drawn_names(tournament))

    def test_discard_changes_puts_the_saved_order_back(self) -> None:
        self.open_manager()
        self.click("#seeding-sort")
        self.click('button[aria-label="Move Alpha down"]')
        self.click("#seeding-discard")
        self.assertEqual(NAMES, self.shown_names())
        self.assert_text_not_visible("Not saved yet.")
        self.assertEqual("seeding-sort", self.execute_script("return document.activeElement.id"))
        self.assertEqual("Changes discarded.", self.status_text())

    def test_sorting_a_list_already_a_to_z_changes_nothing(self) -> None:
        self.open_manager()
        self.click("#seeding-sort")
        self.assert_text_not_visible("Not saved yet.")

    def test_switching_to_unseeded_forgets_the_last_save(self) -> None:
        self.open_manager()
        self.click('button[aria-label="Move Alpha down"]')
        self.click('button:contains("Update Seeding")')
        for _ in range(20):
            if self.status_text() == "Seeding saved.":
                break
            self.sleep(0.25)
        self.click("#seeding-unseeded")
        self.click("#seeding-confirm")
        self.wait_for_element("#seeding-unseeded[aria-pressed='true']")
        self.assertEqual("", self.status_text())

    def test_switching_tournament_drops_the_unsaved_note(self) -> None:
        other = Tournament.objects.create(
            event=open_event(title="Regionals", type="OPN"), status=Tournament.Status.SCHEDULING
        )
        teams = [Team.objects.create(name=f"Other {name}") for name in NAMES]
        other.teams.set(teams)
        other.initial_seeding = {str(i + 1): team.id for i, team in enumerate(teams)}
        other.save()
        self.open_manager()
        self.click('button[aria-label="Move Alpha down"]')
        self.wait_for_element("#seeding-unsaved")

        self.select_option_by_text("select#tournaments", "Regionals")
        self.wait_for_text("Other Alpha")

        self.assert_element_not_present("#seeding-unsaved")
        self.assertEqual("", self.status_text())

    def test_switching_tournament_closes_an_open_confirm(self) -> None:
        other = Tournament.objects.create(
            event=open_event(title="Regionals", type="OPN"), status=Tournament.Status.SCHEDULING
        )
        other.teams.set([Team.objects.create(name="Lone")])
        self.open_manager()
        self.click("#seeding-unseeded")
        self.wait_for_element("#seeding-confirm")

        self.select_option_by_text("select#tournaments", "Regionals")
        self.wait_for_text("Lone")

        self.assert_element_not_present("#seeding-confirm")

    def status_text(self) -> str:
        return self.execute_script("return document.getElementById('seeding-status').textContent")

    def test_a_screen_reader_hears_unsaved_and_saved(self) -> None:
        self.open_manager()
        # Mounted empty, so the note is announced when it fills in.
        self.assertEqual("", self.status_text())
        self.click('button[aria-label="Move Alpha down"]')
        self.assertIn("Not saved yet.", self.status_text())
        self.assert_element_not_present("[role='status'] #seeding-discard")
        self.click('button:contains("Update Seeding")')
        for _ in range(20):
            if self.status_text() == "Seeding saved.":
                break
            self.sleep(0.25)
        self.assertEqual("Seeding saved.", self.status_text())

    def test_redraw_warns_that_unsaved_changes_go(self) -> None:
        self.open_manager()
        self.click("#seeding-unseeded")
        self.assert_text_not_visible("Your unsaved changes will be lost.")
        self.click("#seeding-cancel")
        self.click('button[aria-label="Move Alpha down"]')
        self.click("#seeding-unseeded")
        self.assert_text("Your unsaved changes will be lost.")

    def test_controls_disabled_when_live(self) -> None:
        self.open_manager(Tournament.Status.LIVE)
        self.assert_element("#seeding-seeded[disabled][aria-describedby='seeding-locked']")
        self.assert_element("#seeding-unseeded[disabled]")
        self.assert_text("Seeding is locked once the tournament is live.")

    def test_manager_fits_a_phone(self) -> None:
        if self.browser == "chrome":
            # Headless Chrome won't size a window below 500px.
            self.driver.execute_cdp_cmd(
                "Emulation.setDeviceMetricsOverride",
                {"width": 390, "height": 844, "deviceScaleFactor": 2, "mobile": True},
            )
        else:
            self.set_window_size(390, 844)
        self.open_manager()
        self.wait_for_text("Add New Pool")

        overflow = self.execute_script(
            "return document.documentElement.scrollWidth - document.documentElement.clientWidth"
        )
        self.assertLessEqual(overflow, 0)
        pool_form = self.execute_script(
            "return document.getElementById('pool-name').getBoundingClientRect().width"
        )
        self.assertGreater(pool_form, 250)

    def test_manager_with_pools_swiss_and_bracket_fits_375px(self) -> None:
        if self.browser == "chrome":
            self.driver.execute_cdp_cmd(
                "Emulation.setDeviceMetricsOverride",
                {"width": 375, "height": 800, "deviceScaleFactor": 2, "mobile": True},
            )
        else:
            self.set_window_size(375, 800)
        tournament = self.open_manager()
        utils.build_pool(tournament, name="A", sequence_number=1, seeding=[1, 2, 3])
        utils.build_swiss_round(
            tournament, name="B", sequence_number=1, seeding=[4, 5, 6], num_rounds=2
        )
        utils.build_bracket(tournament, name="1-4", sequence_number=2)
        Team.objects.filter(name="Alpha").update(name="Bangalore Ultimate Frisbee Association")
        field = TournamentField.objects.create(name="Field 1", tournament=tournament)
        start = datetime.datetime.combine(
            tournament.event.start_date, datetime.time(9), tzinfo=datetime.UTC
        )
        for i, match in enumerate(Match.objects.filter(tournament=tournament).order_by("id")):
            match.time = start + datetime.timedelta(hours=i)
            match.field = field
            match.save()
        tournament.directors.add(
            User.objects.create_user(
                "a-very-long-director-address-that-keeps-going@example.com",
                "a-very-long-director-address-that-keeps-going@example.com",
                "pw",
                first_name="Venkatasubramanian",
                last_name="Ramachandran-Iyer",
            )
        )
        utils.start_tournament(tournament)
        self.refresh_page()
        self.select_option_by_text("select#tournaments", "Nationals")
        self.wait_for_text("Swiss - B")
        self.wait_for_text("Pool - A")
        self.wait_for_text("Bracket - 1-4")
        self.assert_text("Venkatasubramanian")

        widths = self.execute_script(
            "return [document.documentElement.scrollWidth, window.innerWidth]"
        )
        # Chrome's mobile emulation zooms out to fit wide content, growing innerWidth
        # with it, so check 375 itself. Firefox won't size a window below 500px, and
        # doesn't zoom, so there the page must fit the window it has.
        limit = 375 if self.browser == "chrome" else widths[1]
        self.assertLessEqual(widths[0], limit, widths)
