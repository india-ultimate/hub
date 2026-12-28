"""A live tournament's public pages catch up with the server (#696)."""

import datetime
import time
from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.core.models import Team
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament.models import Tournament
from server.utils import today

# Every standings table, each refetched on its own.
TABLES = ("pools", "cross-pool", "brackets", "position-pools", "swiss-rounds")

# Ages every cached query past the 10 s a live tournament's data stays fresh.
AGE = "__queryClient.getQueryCache().getAll().forEach(q => { q.state.dataUpdatedAt -= 11000; })"

# Fakes the network in the page, as CDP's is Chrome only: navigator.onLine
# follows `offline`, and fetches of the scores fail (`block`) or wait (`held`).
NET = """
if (!window.__net) {
  const real = window.fetch;
  window.__net = { offline: false, block: false, held: null };
  Object.defineProperty(Navigator.prototype, "onLine", {
    get: () => !__net.offline, configurable: true
  });
  window.fetch = (input, init) => {
    const scores = /\\/matches(\\?|$)/.test(input.url || input);
    if (__net.offline || (scores && __net.block))
      return Promise.reject(new TypeError("Failed to fetch"));
    if (scores && __net.held) return __net.held.then(() => real(input, init));
    return real(input, init);
  };
}
"""


@pytest.mark.django_db(transaction=True)
class TestLiveRefetchIntegration(BaseCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def tournament(self, status: str) -> Tournament:
        event = open_event(
            title="Nationals",
            start_date=today(),
            end_date=today() + datetime.timedelta(days=2),
        )
        tournament = Tournament.objects.create(event=event, status=status)
        teams = [Team.objects.create(name=name) for name in ("Alpha", "Bravo")]
        tournament.teams.set(teams)
        tournament.initial_seeding = {str(i + 1): t.id for i, t in enumerate(teams)}
        tournament.current_seeding = tournament.initial_seeding
        tournament.save()
        return tournament

    def retitle(self, tournament: Tournament) -> None:
        tournament.event.title = "Nationals Finals"
        tournament.event.save()

    def focus(self) -> list[str]:
        """Age the cache, focus the tab: the API paths fetched because of it."""
        start = self.execute_script(
            f"{AGE}; const t = performance.now();window.dispatchEvent(new Event('focus')); return t"
        )
        time.sleep(2)
        return sorted(
            self.execute_script(
                "return performance.getEntriesByType('resource')"
                f".filter(e => e.name.includes('/api/') && e.startTime >= {start})"
                ".map(e => new URL(e.name).pathname)"
            )
        )

    def test_live_tournament_refetches_on_focus(self) -> None:
        tournament = self.tournament(Tournament.Status.LIVE)
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}")
        self.wait_for_text("Nationals", "h1")
        self.retitle(tournament)
        # Not a burst: only the tournament's own query refetches.
        self.assertEqual(self.focus(), ["/api/tournament"])
        self.wait_for_text("Nationals Finals", "h1", timeout=5)

    def test_other_tournament_keeps_its_data_on_focus(self) -> None:
        tournament = self.tournament(Tournament.Status.SCHEDULING)
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}")
        self.wait_for_text("Nationals", "h1")
        self.retitle(tournament)
        self.assertEqual(self.focus(), [])
        self.assert_text_not_visible("Nationals Finals", "h1")

    def test_coming_back_to_a_live_page_refetches(self) -> None:
        tournament = self.tournament(Tournament.Status.LIVE)
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}")
        self.wait_for_text("Nationals", "h1")
        self.execute_script("window.sameApp = true")
        self.retitle(tournament)
        self.click('a[href$="/schedule"]')
        self.wait_for_element("h1")
        self.execute_script(AGE)
        self.execute_script("history.back()")
        self.wait_for_text("Nationals Finals", "h1", timeout=5)
        self.assertTrue(self.execute_script("return window.sameApp"))

    def test_live_pages_refetch_their_scores_on_focus(self) -> None:
        tournament = self.tournament(Tournament.Status.LIVE)
        slug = tournament.event.slug
        team = tournament.teams.get(name="Alpha").slug
        pages = {
            "standings": [
                "/api/tournament",
                f"/api/tournament/slug/{slug}/matches",
                # The pool tables, so their wins and ranks agree with the games.
                *(f"/api/tournament/{name}" for name in TABLES),
            ],
            "leaderboard": ["/api/tournament", f"/api/tournament/{slug}/leaderboard"],
            f"team/{team}": [f"/api/tournament/{slug}/team/{team}/matches"],
        }
        seen = {}
        for page in pages:
            self.open(f"{APP_URL}/tournament/{slug}/{page}")
            self.wait_for_element("h1")
            time.sleep(1)
            seen[page] = self.focus()
        self.assertEqual(seen, {page: sorted(paths) for page, paths in pages.items()})

    def test_a_focused_star_keeps_focus_through_a_refetch(self) -> None:
        tournament = self.tournament(Tournament.Status.LIVE)
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}")
        star = 'button[aria-label="Follow Alpha"]'
        self.wait_for_element(star)
        self.execute_script(f"document.querySelector('{star}').focus()")
        self.assertEqual(self.focus(), ["/api/tournament"])
        self.assertTrue(self.execute_script(f"return document.activeElement.matches('{star}')"))

    def test_schedule_says_when_scores_stop_updating(self) -> None:
        tournament = self.tournament(Tournament.Status.LIVE)
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/schedule")
        self.wait_for_element("#team-filter")
        status = '[role="status"]'
        self.assertEqual(self.get_text(status), "")
        self.block_scores(True)
        self.focus()
        self.wait_for_text("Can't refresh · updated just now", timeout=5)
        self.assertIn("Can't refresh. Scores last updated at", self.get_text(status))
        # The next good refetch clears it.
        self.block_scores(False)
        self.focus()
        self.assert_text_not_visible("Can't refresh")
        self.assertEqual(self.get_text(status), "")

    def test_standings_say_when_the_browser_is_offline(self) -> None:
        tournament = self.tournament(Tournament.Status.LIVE)
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/standings")
        self.wait_for_element("h1")
        self.go_offline(True)
        self.wait_for_text("Offline · updated just now", timeout=5)
        self.go_offline(False)
        self.assert_text_not_visible("Offline · updated")

    def test_coming_back_online_keeps_the_chip_until_scores_arrive(self) -> None:
        tournament = self.tournament(Tournament.Status.LIVE)
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/schedule")
        self.wait_for_element("#team-filter")
        self.go_offline(True)
        self.wait_for_text("Offline · updated just now", timeout=5)
        # Back online, the reconnect refetch of the scores hangs: still offline.
        self.hold_scores(True)
        self.execute_script(AGE)
        self.go_offline(False)
        time.sleep(2)
        self.assert_text("Offline · updated just now")
        # Once the scores arrive, it clears.
        self.hold_scores(False)
        self.assert_text_not_visible("Offline · updated")
        # A reconnect refetch that fails turns it into "Can't refresh".
        self.go_offline(True)
        self.wait_for_text("Offline · updated", timeout=5)
        self.block_scores(True)
        self.execute_script(AGE)
        self.go_offline(False)
        self.wait_for_text("Can't refresh · updated", timeout=5)

    def test_a_chip_that_mounts_offline_holds_until_scores_arrive(self) -> None:
        tournament = self.tournament(Tournament.Status.LIVE)
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}")
        self.wait_for_text("Nationals", "h1")
        # Load the schedule's code once, so it can open again offline.
        self.click('a[href$="/schedule"]')
        self.wait_for_element("#team-filter")
        self.execute_script("history.back()")
        self.wait_for_element('a[href$="/schedule"]')
        self.go_offline(True)
        self.click('a[href$="/schedule"]')
        self.wait_for_text("Offline · updated", timeout=5)
        # Back online, the refetch of the scores hangs: still offline.
        self.hold_scores(True)
        self.execute_script(AGE)
        self.go_offline(False)
        time.sleep(2)
        self.assert_text("Offline · updated")
        self.hold_scores(False)
        self.assert_text_not_visible("Offline · updated")

    def test_a_finished_tournament_never_says_so(self) -> None:
        tournament = self.tournament(Tournament.Status.COMPLETED)
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/schedule")
        self.wait_for_element("#team-filter")
        self.go_offline(True)
        self.assertFalse(self.execute_script("return navigator.onLine"))
        time.sleep(1)
        self.assert_text_not_visible("Offline · updated")

    def go_offline(self, offline: bool) -> None:
        event = "offline" if offline else "online"
        self.execute_script(
            f"{NET}; __net.offline = {str(offline).lower()}; window.dispatchEvent(new Event('{event}'))"
        )

    def block_scores(self, block: bool) -> None:
        self.execute_script(f"{NET}; __net.block = {str(block).lower()}")

    def hold_scores(self, hold: bool) -> None:
        if hold:
            self.execute_script(f"{NET}; __net.held = new Promise(r => {{ __net.release = r; }})")
        else:
            self.execute_script(f"{NET}; __net.release(); __net.held = null")
