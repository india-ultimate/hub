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
