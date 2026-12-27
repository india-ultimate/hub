"""The site-wide Watch page: filters in the URL, Show more, the empty state, phones."""

import datetime
from contextlib import ExitStack

import pytest
from django.utils import timezone
from seleniumbase import BaseCase

from server.core.models import Team
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament.models import Match, Tournament
from server.videos.models import Video, VideoLink

RESULTS = "#watch-results"
CARDS = f"{RESULTS} a[target=_blank]"


@pytest.mark.django_db(transaction=True)
class TestWatchIntegration(BaseCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def setUp(self) -> None:
        super().setUp()
        start = timezone.now() - datetime.timedelta(days=60)
        self.thunder = Team.objects.create(name="Watch Thunder")
        self.monsoon = Team.objects.create(name="Watch Monsoon")
        self.storm = Team.objects.create(name="Watch Storm")
        mixed = open_event(title="Watch Mixed Nationals", type="MXD")
        womens = open_event(title="Watch Womens Open", type="WMN")
        self.mixed, self.womens = (
            Tournament.objects.create(event=e, status=Tournament.Status.COMPLETED)
            for e in (mixed, womens)
        )
        n = 0

        def film(tournament: Tournament, a: Team, b: Team, **video: object) -> None:
            nonlocal n
            n += 1
            when = start + datetime.timedelta(hours=n)
            match = Match.objects.create(
                tournament=tournament,
                sequence_number=n,
                time=when,
                team_1=a,
                team_2=b,
                placeholder_seed_1=1,
                placeholder_seed_2=2,
                status=Match.Status.COMPLETED,
                score_team_1=15,
                score_team_2=n % 15,
            )
            v = Video.objects.create(
                youtube_id=f"w{n:010d}",
                title=f"Stream {n}",
                actual_start=when,
                **{"status": Video.Status.COMPLETED, "duration_s": 3600, **video},
            )
            VideoLink.objects.create(video=v, match=match, source=VideoLink.Source.AUTO)

        for _ in range(26):
            film(self.mixed, self.thunder, self.monsoon)
        film(self.womens, self.storm, self.monsoon)
        film(self.womens, self.storm, self.thunder, status=Video.Status.LIVE)
        Video.objects.create(
            youtube_id="highlight01",
            title="Team India highlights",
            status=Video.Status.VIDEO,
            published_at=timezone.now() - datetime.timedelta(days=1),
        )

    def open_watch(self, query: str = "") -> None:
        self.open(f"{APP_URL}/watch{query}")
        self.wait_for_element(RESULTS, timeout=30)

    def query(self) -> str:
        return str(self.execute_script("return location.search"))

    def test_team_link_filters_and_clear_filters(self) -> None:
        self.open_watch(f"?team={self.storm.slug}")
        self.assert_text("1 video", "[role=status]")
        self.assertEqual(1, len(self.find_elements(CARDS)))
        self.assert_text("Watch Storm v Watch Monsoon", RESULTS)
        self.assert_text("Watch Storm v Watch Thunder", 'section:contains("Live now")')
        self.assertEqual("Watch Storm", self.get_value("#watch-team"))

        self.click('button:contains("Clear filters")')
        self.assert_text("28 videos", "[role=status]")
        self.assertEqual("", self.query())
        self.assert_element_absent('button:contains("Clear filters")')
        self.assertEqual("watch-team", self.execute_script("return document.activeElement.id"))

    def test_filters_go_in_the_url_and_back_undoes_them(self) -> None:
        self.open_watch()
        self.assert_text("Team India highlights", RESULTS)
        self.select_option_by_value("#watch-division", "WMN")
        self.assert_text("1 video", "[role=status]")
        self.assertEqual("?division=WMN", self.query())
        self.assert_text_not_visible("Team India highlights", RESULTS)
        self.type("#watch-team", "watch thunder\n")
        self.assert_text("0 videos", "[role=status]")
        self.assertIn(f"team={self.thunder.slug}", self.query())
        self.go_back()
        self.assert_text("1 video", "[role=status]")
        self.assertEqual("?division=WMN", self.query())
        self.assertEqual("", self.get_value("#watch-team"))

    def test_tournament_filter(self) -> None:
        self.open_watch()
        self.select_option_by_value("#watch-tournament", self.womens.event.slug)
        self.assert_text("1 video", "[role=status]")
        self.assertEqual(f"?tournament={self.womens.event.slug}", self.query())

    def test_show_more_appends_and_moves_focus(self) -> None:
        self.open_watch()
        self.assertEqual(24, len(self.find_elements(CARDS)))
        self.click('button:contains("Show 4 more")')
        self.wait_for_element("[data-first-new]")
        self.assertEqual(28, len(self.find_elements(CARDS)))
        focused = self.execute_script(
            "return document.activeElement.closest('[data-first-new]') !== null"
        )
        self.assertTrue(focused)
        self.assert_element_absent('button:contains("more")')

    def test_empty_state(self) -> None:
        self.open_watch("?year=1999")
        self.assert_text("No videos match these filters")
        self.assert_text("0 videos", "[role=status]")
        self.click('#watch-results button:contains("Clear filters")')
        self.assert_text("28 videos", "[role=status]")

    def test_no_sideways_scroll_on_a_small_phone(self) -> None:
        self.set_window_size(320, 800)
        self.open_watch(f"?team={self.storm.slug}")
        self.assert_text("1 video", "[role=status]")
        wide = self.execute_script(
            "return document.documentElement.scrollWidth > document.documentElement.clientWidth"
        )
        self.assertFalse(wide)

    def test_header_links_to_watch(self) -> None:
        self.open(f"{APP_URL}/tournaments")
        self.set_window_size(1280, 800)
        self.click('nav a[href="/watch"]')
        self.wait_for_element(RESULTS, timeout=30)

    def test_teams_sharing_a_name_stay_apart(self) -> None:
        pune = Team.objects.create(name="Watch Thunder", city="Pune")
        match = Match.objects.create(
            tournament=self.womens,
            sequence_number=99,
            time=timezone.now() - datetime.timedelta(days=2),
            team_1=pune,
            team_2=self.storm,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
            status=Match.Status.COMPLETED,
        )
        video = Video.objects.create(
            youtube_id="punethunder",
            title="Pune",
            status=Video.Status.COMPLETED,
            duration_s=3600,
            actual_start=match.time,
        )
        VideoLink.objects.create(video=video, match=match, source=VideoLink.Source.AUTO)
        self.open_watch()
        names = self.execute_script(
            "return [...document.querySelectorAll('#watch-teams option')].map(o => o.value)"
        )
        self.assertIn("Watch Thunder (Pune)", names)
        self.assertIn(f"Watch Thunder ({self.thunder.slug})", names)
        self.assertNotIn("Watch Thunder", names)
        self.type("#watch-team", "Watch Thunder (Pune)\n")
        self.assert_text("1 video", "[role=status]")
        self.assertEqual(f"?team={pune.slug}", self.query())
        self.assertEqual("Watch Thunder (Pune)", self.get_value("#watch-team"))
