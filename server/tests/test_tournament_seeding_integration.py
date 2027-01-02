"""A director chooses seeded or unseeded in the manager, and redraws."""

import datetime
from contextlib import ExitStack

import pytest
from selenium.webdriver.common.action_chains import ActionChains
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.tests import test_ui
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament import utils
from server.tournament.models import Match, Tournament, TournamentField

# Holds seeding saves and seeded/unseeded switches for 3s, from when it runs.
HOLD_SEEDING_SAVES = """const before = window.fetch;
window.fetch = (...args) => {
  const input = args[0];
  const path = new URL(input instanceof Request ? input.url : String(input), location.href).pathname;
  if (!/\\/(update\\/\\d+|seeded)$/.test(path)) return before(...args);
  return new Promise(done => setTimeout(done, 3000)).then(() => before(...args));
};"""
# Holds the tournaments list for 3s, from when it runs.
HOLD_TOURNAMENTS = """const before = window.fetch;
window.fetch = (...args) => {
  const input = args[0];
  const path = new URL(input instanceof Request ? input.url : String(input), location.href).pathname;
  if (path !== "/api/tournaments") return before(...args);
  return new Promise(done => setTimeout(done, 3000)).then(() => before(...args));
};"""
# A draw that lands on the order already saved: the server answers, nothing changes.
SAME_DRAW = """const before = window.fetch;
window.fetch = (...args) => {
  const input = args[0];
  const path = new URL(input instanceof Request ? input.url : String(input), location.href).pathname;
  if (!path.endsWith("/draw")) return before(...args);
  return Promise.resolve(new Response("{}", {status: 200, headers: {"Content-Type": "application/json"}}));
};"""
# The tournaments list fails to load from when it runs.
FAIL_TOURNAMENTS = """const before = window.fetch;
window.fetch = (...args) => {
  const input = args[0];
  const path = new URL(input instanceof Request ? input.url : String(input), location.href).pathname;
  if (path !== "/api/tournaments") return before(...args);
  return Promise.resolve(new Response("{}", {status: 500}));
};"""
NAMES = ["Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot"]
ORDER = "#seeding-order .sortable"


@pytest.mark.django_db(transaction=True)
class TestTournamentSeedingIntegration(BaseCase):
    sign_in_as = test_ui.TestIntegration.sign_in_as
    slow_requests = test_ui.TestIntegration.slow_requests

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def open_manager(
        self, status: str = Tournament.Status.SCHEDULING, order: list[str] = NAMES
    ) -> Tournament:
        tournament = Tournament.objects.create(
            event=open_event(title="Nationals", type="OPN"), status=status
        )
        teams = [Team.objects.create(name=name) for name in order]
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
        self.assert_text(
            "Switching between seeded and unseeded keeps the saved order.",
            "#seeding-mode-hint",
        )
        self.assert_element('#seeding-unseeded[aria-describedby="seeding-mode-hint"]')

        self.click("#seeding-unseeded")
        self.wait_for_element("#seeding-unseeded[aria-pressed='true']")
        self.assert_element_not_present("#seeding-confirm")
        self.wait_for_element("#seeding-redraw")
        self.assert_element('button:contains("Save draw order")')
        self.assert_text("Draw order", "#seeding-order-heading")
        self.assert_text(
            "Only staff see this order. The public sees teams A\u2013Z until the first score is in."
        )

        tournament.refresh_from_db()
        self.assertFalse(tournament.seeded)
        # The director's order stays: switching never draws over it.
        self.assertEqual(NAMES, self.drawn_names(tournament))
        self.assertEqual(NAMES, self.shown_names())
        self.wait_for_status("Unseeded. The order stays as the draw order.")

    def test_switching_back_to_seeded_keeps_the_order_too(self) -> None:
        tournament = self.open_manager()
        self.click("#seeding-unseeded")
        self.wait_for_element("#seeding-unseeded[aria-pressed='true']")
        self.click("#seeding-seeded")
        self.wait_for_element("#seeding-seeded[aria-pressed='true']")
        tournament.refresh_from_db()
        self.assertTrue(tournament.seeded)
        self.assertEqual(NAMES, self.drawn_names(tournament))
        self.wait_for_status("Seeded. The order stays as the seeding.")

    def test_confirm_required_before_redraw(self) -> None:
        tournament = self.open_manager()
        self.click("#seeding-unseeded")
        self.wait_for_element("#seeding-redraw")
        self.click("#seeding-redraw")
        self.assert_text("Replaces the current order with a random draw")
        self.assert_element('[role="group"][aria-label="Confirm redraw"]')
        self.assert_text("Redraw", "#seeding-confirm")

        self.click("#seeding-cancel")
        self.assert_text_not_visible("Replaces the current order with a random draw")
        self.assertEqual(NAMES, self.drawn_names(tournament))

    def test_redraw_updates_list(self) -> None:
        tournament = self.open_manager()
        self.click("#seeding-unseeded")
        self.wait_for_element("#seeding-redraw")

        self.click("#seeding-redraw")
        self.click("#seeding-confirm")
        self.wait_for_element_not_visible("#seeding-confirm")
        after = self.drawn_names(tournament)
        self.assertEqual(sorted(NAMES), sorted(after))
        self.assertEqual(after, self.shown_names())

    def test_unseeded_order_can_be_sorted_and_saved(self) -> None:
        tournament = self.open_manager(order=NAMES[::-1])
        self.click("#seeding-unseeded")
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
        self.wait_for_status("Changes discarded.")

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
        self.wait_for_element("#seeding-unseeded[aria-pressed='true']")
        self.wait_for_status("Unseeded. The order stays as the draw order.")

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
        self.click('button[aria-label="Move Alpha down"]')
        self.click("#seeding-unseeded")
        self.wait_for_element("#seeding-confirm")

        self.select_option_by_text("select#tournaments", "Regionals")
        self.wait_for_text("Lone")

        self.assert_element_not_present("#seeding-confirm")

    def status_text(self) -> str:
        return self.execute_script("return document.getElementById('seeding-status').textContent")

    def wait_for_status(self, text: str) -> None:
        for _ in range(40):
            if self.status_text() == text:
                return
            self.sleep(0.1)
        self.assertEqual(text, self.status_text())

    def focused_id(self) -> str:
        return self.execute_script("return document.activeElement.id")

    def test_focus_stays_on_the_mode_just_chosen(self) -> None:
        # Focus on the other button would let one more key press switch straight back.
        self.open_manager()
        self.focus("#seeding-unseeded")
        self.send_keys("#seeding-unseeded", " ")
        self.wait_for_element("#seeding-unseeded[aria-pressed='true']")
        self.wait_for_status("Unseeded. The order stays as the draw order.")
        self.assertEqual("seeding-unseeded", self.focused_id())

        self.click("#seeding-redraw")
        self.click("#seeding-confirm")
        self.wait_for_status("Order redrawn.")
        self.assertEqual("seeding-redraw", self.focused_id())

    def test_a_second_redraw_is_announced_again(self) -> None:
        self.open_manager()
        self.click("#seeding-unseeded")
        self.wait_for_element("#seeding-redraw")
        self.execute_script(
            "window.statusLog = [];"
            "new MutationObserver(() => window.statusLog.push("
            "document.getElementById('seeding-status').textContent))"
            ".observe(document.getElementById('seeding-status'),"
            " {childList: true, characterData: true, subtree: true});"
        )
        for _ in range(2):
            self.click("#seeding-redraw")
            self.click("#seeding-confirm")
            self.wait_for_element_not_visible("#seeding-confirm")
            self.wait_for_status("Order redrawn.")
        log = self.execute_script("return window.statusLog")
        self.assertEqual(2, log.count("Order redrawn."), log)

    def test_a_draft_event_announces_the_switch(self) -> None:
        tournament = self.open_manager(Tournament.Status.DRAFT)
        self.assert_text("keeps the saved order", "#seeding-mode-hint")
        self.click("#seeding-unseeded")
        self.wait_for_element("#seeding-unseeded[aria-pressed='true']")
        self.wait_for_status("Unseeded. The order stays as the draw order.")
        self.assertEqual(NAMES, self.drawn_names(tournament))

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

    def test_switching_with_unsaved_changes_asks_first(self) -> None:
        tournament = self.open_manager()
        self.click('button[aria-label="Move Alpha down"]')
        self.click("#seeding-unseeded")
        self.assert_text(
            "Your unsaved changes will be lost. Switching keeps the last saved order.",
            '[role="group"][aria-label="Confirm switch"]',
        )
        # Focus lands on the button, so a screen reader needs the warning tied to it.
        self.assert_text(
            "Your unsaved changes will be lost.",
            "#" + self.get_attribute("#seeding-confirm", "aria-describedby"),
        )
        self.assert_element("#seeding-unseeded.ring-yellow-400")
        self.assert_text("Switch anyway", "#seeding-confirm")

        self.click("#seeding-cancel")
        self.assert_element("#seeding-seeded[aria-pressed='true']")
        self.assert_element("#seeding-unsaved")
        tournament.refresh_from_db()
        self.assertTrue(tournament.seeded)

        self.click("#seeding-unseeded")
        self.click("#seeding-confirm")
        self.wait_for_element("#seeding-unseeded[aria-pressed='true']")
        self.assert_element_not_present("#seeding-unsaved")
        self.assertEqual(NAMES, self.shown_names())
        self.assertEqual(NAMES, self.drawn_names(tournament))

    def test_choosing_another_event_mid_switch_leaves_it_alone(self) -> None:
        other = Tournament.objects.create(
            event=open_event(title="Regionals", type="OPN"),
            status=Tournament.Status.SCHEDULING,
        )
        other.teams.set([Team.objects.create(name=name) for name in ("Xray", "Yankee")])
        self.slow_requests("/seeded", 3000)
        self.open_manager()
        self.click("#seeding-unseeded")
        self.select_option_by_text("select#tournaments", "Regionals")
        self.wait_for_text("Xray", "#seeding-order")
        self.sleep(4)

        self.assertEqual(self.get_text("#seeding-status"), "")
        self.assert_element("#seeding-seeded[aria-pressed='true']")
        self.assertNotEqual(
            self.execute_script("return document.activeElement.id"), "seeding-unseeded"
        )

    def test_a_failed_switch_is_not_blamed_on_the_next_event(self) -> None:
        Tournament.objects.create(
            event=open_event(title="Regionals", type="OPN"),
            status=Tournament.Status.SCHEDULING,
        ).teams.set([Team.objects.create(name=name) for name in ("Xray", "Yankee")])
        self.slow_requests("/seeded", 3000)
        tournament = self.open_manager()
        self.click("#seeding-unseeded")
        # Live before the held request lands, so the server refuses it.
        Tournament.objects.filter(pk=tournament.pk).update(status=Tournament.Status.LIVE)
        self.select_option_by_text("select#tournaments", "Regionals")
        self.wait_for_text("Xray", "#seeding-order")
        self.sleep(4)

        self.assert_text_not_visible("Cannot change seeding")

    def test_the_switch_confirm_closes_once_the_unsaved_changes_go(self) -> None:
        self.open_manager()
        self.click('button[aria-label="Move Alpha down"]')
        self.click("#seeding-unseeded")
        self.wait_for_element("#seeding-confirm")
        self.click('button:contains("Discard changes")')

        self.assert_element_not_present("#seeding-confirm")

    def test_seeding_controls_wait_while_a_save_or_switch_is_in_flight(self) -> None:
        self.open_manager()
        self.execute_script(HOLD_SEEDING_SAVES)
        self.click('button[aria-label="Move Alpha down"]')
        self.click('button:contains("Update Seeding")')
        # Switching now would ask about edits the save is about to keep.
        self.assert_element("#seeding-unseeded[disabled]")
        self.assert_element("#seeding-seeded[disabled]")
        self.wait_for_element_not_present("#seeding-unsaved", timeout=10)

        self.wait_for_element("#seeding-unseeded:not([disabled])", timeout=10)
        self.click("#seeding-unseeded")
        # An edit made now would be wiped when the switch lands, drag included.
        self.assert_element('button[aria-label="Move Alpha down"][disabled]')
        before = self.shown_names()
        rows = self.find_elements(ORDER)
        # Both rows in view: Firefox refuses to move the pointer outside it. Instant,
        # since the page scrolls smoothly and the drag would start mid-scroll.
        self.execute_script(
            "arguments[0].scrollIntoView({block: 'center', behavior: 'instant'})", rows[1]
        )
        self.sleep(0.2)
        ActionChains(self.driver).click_and_hold(rows[0]).move_by_offset(0, 20).move_to_element(
            rows[1]
        ).release().perform()
        self.assertEqual(before, self.shown_names())

    def test_the_order_stays_locked_until_the_saved_order_is_back(self) -> None:
        self.open_manager()
        self.execute_script(HOLD_TOURNAMENTS)
        self.click('button[aria-label="Move Alpha down"]')
        self.click("#seeding-save")
        self.sleep(1)
        # The reloaded order would overwrite a move made now.
        self.assert_element('button[aria-label="Move Charlie down"][disabled]')
        self.wait_for_element('button[aria-label="Move Charlie down"]:not([disabled])', timeout=10)

    def test_focus_moved_away_mid_save_stays_put(self) -> None:
        self.open_manager()
        self.execute_script(HOLD_SEEDING_SAVES)
        self.click('button[aria-label="Move Alpha down"]')
        self.click("#seeding-save")
        self.execute_script("document.getElementById('tournaments').focus()")
        self.wait_for_status("Seeding saved.")
        self.sleep(0.5)

        self.assertEqual(self.focused_id(), "tournaments")

    def test_switching_closes_an_open_redraw_confirm(self) -> None:
        tournament = self.open_manager()
        self.click("#seeding-unseeded")
        self.wait_for_element("#seeding-redraw")
        self.click("#seeding-redraw")
        self.wait_for_element("#seeding-confirm")
        Tournament.objects.filter(pk=tournament.pk).update(status=Tournament.Status.LIVE)
        self.click("#seeding-seeded")
        self.assert_text("Cannot change seeding")

        # Enter again must retry the switch, never fire the redraw.
        self.assert_element_not_present("#seeding-confirm")
        self.assertEqual(self.focused_id(), "seeding-seeded")

    def test_a_redraw_that_lands_on_the_saved_order_still_drops_the_edits(self) -> None:
        self.open_manager()
        self.click("#seeding-unseeded")
        self.wait_for_element("#seeding-redraw")
        self.execute_script(SAME_DRAW)
        self.click('button[aria-label="Move Alpha down"]')
        self.click("#seeding-redraw")
        self.click("#seeding-confirm")
        self.wait_for_status("Order redrawn.")

        self.assertEqual(NAMES, self.shown_names())

    def test_a_confirm_that_changes_kind_takes_focus_again(self) -> None:
        self.open_manager()
        self.click("#seeding-unseeded")
        self.wait_for_element("#seeding-redraw")
        self.click('button[aria-label="Move Alpha down"]')
        self.click("#seeding-redraw")
        self.wait_for_element('[role="group"][aria-label="Confirm redraw"]')
        self.click("#seeding-seeded")

        self.assert_element('[role="group"][aria-label="Confirm switch"]')
        self.sleep(0.3)
        self.assertEqual(self.focused_id(), "seeding-confirm")

    def test_a_switch_whose_new_order_fails_to_load_says_so(self) -> None:
        tournament = self.open_manager()
        self.execute_script(FAIL_TOURNAMENTS)
        self.click("#seeding-unseeded")
        self.assert_text("couldn't load")

        self.assertNotEqual(self.status_text(), "Unseeded. The order stays as the draw order.")
        tournament.refresh_from_db()
        self.assertFalse(tournament.seeded)

    def test_the_confirm_waits_for_a_save_in_flight(self) -> None:
        self.open_manager()
        self.execute_script(HOLD_SEEDING_SAVES)
        self.click('button[aria-label="Move Alpha down"]')
        self.click("#seeding-unseeded")
        self.wait_for_element("#seeding-confirm")
        self.click('button:contains("Update Seeding")')

        self.assert_element("#seeding-confirm[disabled]")

    def test_saving_keeps_keyboard_focus_on_save(self) -> None:
        self.open_manager()
        self.click('button[aria-label="Move Alpha down"]')
        self.click("#seeding-save")
        self.wait_for_status("Seeding saved.")

        self.assertEqual(self.focused_id(), "seeding-save")

    def test_a_failed_switch_gives_focus_back(self) -> None:
        tournament = self.open_manager()
        Tournament.objects.filter(pk=tournament.pk).update(status=Tournament.Status.LIVE)
        self.click("#seeding-unseeded")
        self.assert_text("Cannot change seeding")

        self.assertEqual(self.focused_id(), "seeding-unseeded")

    def test_a_save_is_not_announced_on_the_next_event(self) -> None:
        Tournament.objects.create(
            event=open_event(title="Regionals", type="OPN"),
            status=Tournament.Status.SCHEDULING,
        ).teams.set([Team.objects.create(name=name) for name in ("Xray", "Yankee")])
        self.open_manager()
        self.execute_script(HOLD_SEEDING_SAVES)
        self.click('button[aria-label="Move Alpha down"]')
        self.click("#seeding-save")
        self.select_option_by_text("select#tournaments", "Regionals")
        self.wait_for_text("Xray", "#seeding-order")
        self.sleep(4)

        self.assertEqual(self.get_text("#seeding-status"), "")

    def test_redraw_warns_that_unsaved_changes_go(self) -> None:
        self.open_manager()
        self.click("#seeding-unseeded")
        self.wait_for_element("#seeding-redraw")
        self.click("#seeding-redraw")
        self.assert_text_not_visible("Your unsaved changes will be lost.")
        self.click("#seeding-cancel")
        self.click('button[aria-label="Move Alpha down"]')
        self.click("#seeding-redraw")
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
