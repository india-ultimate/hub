"""The site-wide Watch page: filters in the URL, Show more, the empty state, phones."""

import datetime
from contextlib import ExitStack

import pytest
from django.utils import timezone
from selenium.webdriver.common.keys import Keys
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

    def test_typing_in_the_team_box_is_one_step_back(self) -> None:
        self.open_watch()
        self.select_option_by_value("#watch-division", "MXD")
        self.assert_text("26 videos", "[role=status]")
        before = self.execute_script("return history.length")
        self.type("#watch-team", "Watch Storm")
        self.assert_text("0 videos", "[role=status]")
        self.add_text("#watch-team", "zz")
        self.assert_text("26 videos", "[role=status]")
        self.add_text("#watch-team", Keys.BACKSPACE * 3)
        self.assert_text("0 videos", "[role=status]")
        self.assertEqual("Watch Stor", self.get_value("#watch-team"))
        self.assertEqual(before + 1, self.execute_script("return history.length"))

        self.go_back()
        self.assert_text("26 videos", "[role=status]")
        self.assertEqual("?division=MXD", self.query())
        self.assertEqual("", self.get_value("#watch-team"))

    def test_typing_off_the_linked_team_keeps_the_text(self) -> None:
        self.open_watch(f"?team={self.storm.slug}")
        self.assert_text("1 video", "[role=status]")
        self.add_text("#watch-team", Keys.BACKSPACE * 6)
        self.assert_text("28 videos", "[role=status]")
        self.assertEqual("Watch", self.get_value("#watch-team"))

    def test_forward_after_typing_off_a_team_keeps_box_and_list_together(self) -> None:
        self.open_watch(f"?team={self.storm.slug}")
        self.add_text("#watch-team", Keys.BACKSPACE * 6)
        self.assert_text("28 videos", "[role=status]")
        self.go_back()
        self.assert_text("1 video", "[role=status]")
        self.assertEqual("Watch Storm", self.get_value("#watch-team"))
        self.go_forward()
        self.assert_text("28 videos", "[role=status]")
        self.assertEqual("", self.get_value("#watch-team"))

    def test_typing_after_back_keeps_the_earlier_step(self) -> None:
        self.open_watch()
        self.type("#watch-team", "Watch Storm")
        self.assert_text("1 video", "[role=status]")
        self.select_option_by_value("#watch-division", "MXD")
        self.go_back()
        self.assertEqual(f"?team={self.storm.slug}", self.query())
        # Retyped the way a person does: type() would clear, and so blur, the box.
        self.add_text("#watch-team", Keys.BACKSPACE * 11 + "Watch Monsoon")
        self.assertNotEqual(f"?team={self.storm.slug}", self.query())
        # The new search is a new step: Back returns to Storm, not before it.
        self.go_back()
        self.assertEqual(f"?team={self.storm.slug}", self.query())

    def open_watch_slowly(self, query: str = "") -> None:
        """Open Watch with the team list held back, as on a slow phone."""
        self.open(f"{APP_URL}/")
        self.execute_script("""const real = window.fetch;
            window.release = null;
            const held = new Promise(r => { window.release = r; });
            window.fetch = (input, init) => String(input.url || input).includes("/videos/filters")
                ? held.then(() => real(input, init)) : real(input, init);""")
        # Into the page without a reload, so the held fetch stays held.
        self.execute_script(
            f"history.pushState(null, '', '/watch{query}');"
            "window.dispatchEvent(new PopStateEvent('popstate'))"
        )
        self.wait_for_element("#watch-team")

    def test_text_typed_before_the_teams_load_stays(self) -> None:
        self.open_watch_slowly(f"?team={self.storm.slug}")
        self.type("#watch-team", "Mon")
        self.execute_script("window.release()")
        self.assert_element_present('#watch-teams option[value="Watch Monsoon"]')
        self.assertEqual("Mon", self.get_value("#watch-team"))
        # "Mon" names no one team, so the list isn't Storm's any more.
        self.assert_text("28 videos", "[role=status]")
        self.assertEqual("", self.query())

    def test_search_on_an_untouched_box_keeps_the_linked_team(self) -> None:
        self.open_watch_slowly(f"?team={self.storm.slug}")
        self.add_text("#watch-team", Keys.ENTER)
        self.execute_script("window.release()")
        self.assert_text("1 video", "[role=status]")
        self.assertEqual(f"?team={self.storm.slug}", self.query())

    def test_a_team_typed_before_the_teams_load_filters_once_they_do(self) -> None:
        self.open_watch_slowly()
        self.add_text("#watch-team", "Watch Storm")
        self.execute_script("window.release()")
        self.assert_text("1 video", "[role=status]")
        self.assertEqual(f"?team={self.storm.slug}", self.query())

    def test_a_new_search_after_leaving_the_box_is_a_new_step(self) -> None:
        self.open_watch()
        self.type("#watch-team", "Watch Storm")
        self.assert_text("1 video", "[role=status]")
        self.click("h1")
        self.add_text("#watch-team", Keys.BACKSPACE * 11 + "Watch Monsoon")
        self.assertNotEqual(f"?team={self.storm.slug}", self.query())
        self.go_back()
        self.assertEqual(f"?team={self.storm.slug}", self.query())

    def test_team_text_matching_no_team_drops_the_team_filter(self) -> None:
        self.open_watch(f"?team={self.storm.slug}")
        self.assert_text("1 video", "[role=status]")
        self.assert_element_absent('#watch-team-hint:contains("No team matches")')
        form_bottom = (
            "return document.querySelector('[role=search]').getBoundingClientRect().bottom"
        )
        bottom = self.execute_script(form_bottom)
        self.add_text("#watch-team", "zzz")
        self.assert_text("28 videos", "[role=status]")
        self.assertEqual(bottom, self.execute_script(form_bottom))
        self.assertEqual("", self.query())
        self.assertEqual("Watch Stormzzz", self.get_value("#watch-team"))
        self.assert_text("No team matches", "#watch-team-hint")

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

    def test_talks_have_their_own_type(self) -> None:
        Video.objects.create(
            youtube_id="talk0000001",
            title="Nutrition and Ultimate",
            kind=Video.Kind.TALK,
            event_name="UPAI National Conference 2019",
            published_at=timezone.now() - datetime.timedelta(days=2),
        )
        Video.objects.create(
            youtube_id="india000001",
            title="Team India Mixed vs Philippines",
            opponent="Philippines",
            event_name="WFDF WBUC 2025",
            published_at=timezone.now() - datetime.timedelta(days=3),
        )
        self.open_watch()
        self.assert_text("29 videos", "[role=status]")
        self.assert_text("India v Philippines", RESULTS)
        self.assert_text("WFDF WBUC 2025", RESULTS)
        self.assert_text_not_visible("Nutrition and Ultimate", RESULTS)
        labels = self.execute_script(
            "return [...document.querySelectorAll('#watch-type option')].map(o => o.text)"
        )
        self.assertEqual(["Matches & streams", "Talks & more", "Everything"], labels)
        self.select_option_by_value("#watch-type", "talks")
        self.assert_text("1 video", "[role=status]")
        self.assertEqual("?type=talks", self.query())
        self.assert_text("Nutrition and Ultimate", RESULTS)
        self.assert_text("UPAI National Conference 2019", RESULTS)
        # Counts follow the type: no tournament has a talk.
        self.wait_for_element_absent(f'#watch-tournament option[value="{self.womens.event.slug}"]')

    def india_text(self) -> str:
        """What a screen reader says for the toggle, sr-only text included."""
        return str(
            self.execute_script(
                "return [...document.querySelectorAll('form button')]"
                ".find(b => b.textContent.includes('Team India'))"
                ".textContent.replace(/\\s+/g, ' ').trim()"
            )
        )

    def india_icon(self) -> str:
        """The toggle's check icon: visible or hidden, and whether it's aria-hidden."""
        return str(
            self.execute_script(
                "const svg = [...document.querySelectorAll('form button')]"
                ".find(b => b.textContent.includes('Team India')).querySelector('svg');"
                "const shown = getComputedStyle(svg).visibility === 'visible'"
                " && svg.getBoundingClientRect().width > 0;"
                "return shown ? `visible ${svg.getAttribute('aria-hidden')}` : 'hidden'"
            )
        )

    def test_team_india_toggle(self) -> None:
        india = 'form button:contains("Team India")'
        self.open_watch()
        self.assert_text("28 videos", "[role=status]")
        self.wait_for_element_present('#watch-type option[value="all"]')  # Filters came.
        self.assert_element_absent(india)  # No Team India videos yet.
        Video.objects.create(
            youtube_id="india000001",
            title="Team India Mixed vs Philippines",
            opponent="Philippines",
            event_name="WBUC 2025",
            published_at=timezone.now() - datetime.timedelta(days=3),
        )
        self.set_window_size(320, 800)
        self.open_watch(f"?team={self.storm.slug}")
        self.assert_text("1 video", "[role=status]")
        self.assertEqual("Watch Storm", self.get_value("#watch-team"))
        self.assert_attribute(india, "aria-pressed", "false")
        self.assertEqual("Team India 1 video", self.india_text())
        self.assertGreaterEqual(self.get_element(india).size["height"], 44)
        wide = self.execute_script(
            "return document.documentElement.scrollWidth > document.documentElement.clientWidth"
        )
        self.assertFalse(wide)
        # No Team India video has a Hub team or tournament: turning it on drops them.
        self.click(india)
        self.assert_attribute(india, "aria-pressed", "true")
        self.assertEqual("?india=1", self.query())
        self.assertEqual("", self.get_value("#watch-team"))
        self.assert_text("1 video", "[role=status]")
        self.assert_text("India v Philippines", RESULTS)
        self.assert_text("WBUC 2025", RESULTS)
        self.go_back()
        self.assert_attribute(india, "aria-pressed", "false")
        self.assertEqual("Watch Storm", self.get_value("#watch-team"))
        self.assert_text_not_visible("India v Philippines", RESULTS)
        self.go_forward()
        self.assert_attribute(india, "aria-pressed", "true")
        self.assert_text("India v Philippines", RESULTS)
        self.click(india)
        self.assert_attribute(india, "aria-pressed", "false")
        self.assertEqual("", self.query())
        self.assert_text("29 videos", "[role=status]")

    def test_team_india_toggle_on_a_desktop(self) -> None:
        india = 'form button:contains("Team India")'
        Video.objects.create(youtube_id="india000001", opponent="USA", published_at=timezone.now())
        self.set_window_size(1280, 800)
        self.open_watch()
        self.assert_text("1", f"{india} .tabular-nums")
        self.assertEqual("hidden", self.india_icon())
        x = self.get_element("#watch-type").rect["x"]
        self.click(india)
        self.assert_attribute(india, "aria-pressed", "true")
        self.assertEqual("visible true", self.india_icon())  # A check, so it reads as on.
        self.assertEqual(x, self.get_element("#watch-type").rect["x"])  # Same box, no shift.
        # Team and tournament can't narrow Team India videos: off while it's on.
        for field in ("#watch-team", "#watch-tournament"):
            self.assertFalse(self.is_element_enabled(field), field)
        self.click('button:contains("Clear filters")')
        self.assert_attribute(india, "aria-pressed", "false")
        for field in ("#watch-team", "#watch-tournament"):
            self.assertTrue(self.is_element_enabled(field), field)
        # Focus lands in the team box once it is enabled again, not on the page.
        self.wait_for_ready_state_complete()
        self.assertEqual("watch-team", self.execute_script("return document.activeElement.id"))
        self.click(india)
        self.assertFalse(self.is_element_enabled("#watch-team"))
        self.click(india)
        self.assertTrue(self.is_element_enabled("#watch-team"))
        self.assertEqual(x, self.get_element("#watch-type").rect["x"])

    def test_a_shared_india_link_ignores_team_and_tournament(self) -> None:
        Video.objects.create(
            youtube_id="india000001",
            title="Team India Mixed vs Philippines",
            opponent="Philippines",
            published_at=timezone.now(),
        )
        self.open_watch(f"?india=1&team={self.storm.slug}&tournament={self.womens.event.slug}")
        self.assert_text("1 video", "[role=status]")  # The disabled fields don't narrow it.
        self.assert_text("India v Philippines", RESULTS)
        self.assertFalse(self.is_element_enabled("#watch-team"))

    def test_india_other_than_1_is_off(self) -> None:
        for value in ("0", "abc", "true"):
            self.open_watch(f"?india={value}")
            self.assert_text("28 videos", "[role=status]")
            self.assert_element_absent('button:contains("Clear filters")')
            self.assert_element_absent("[role=alert]")

    def test_filters_fill_the_row_and_hold_still(self) -> None:
        self.set_window_size(1280, 800)
        self.open_watch()
        self.wait_for_element_present('#watch-type option[value="all"]')
        self.assert_element_absent('form button:contains("Team India")')
        gap = self.execute_script(
            "return document.querySelector('form[role=search]').getBoundingClientRect().right"
            " - document.querySelector('#watch-type').getBoundingClientRect().right"
        )
        self.assertEqual(0, round(gap))  # No empty track for a hidden toggle.
        Video.objects.create(youtube_id="india000001", opponent="USA", published_at=timezone.now())
        for width in (375, 1280):
            self.set_window_size(width, 800)
            self.open(f"{APP_URL}/watch")
            self.wait_for_element("#watch-type")
            before = self.get_element("#watch-type").rect
            self.assert_text("1", 'form button:contains("Team India") .tabular-nums')
            self.assertEqual(before, self.get_element("#watch-type").rect, width)

    def test_every_filter_shows_its_whole_choice(self) -> None:
        Video.objects.create(youtube_id="india000001", opponent="USA", published_at=timezone.now())
        for width in (320, 1024, 1280):  # 320: a 288px form, the toggle on its own row.
            self.set_window_size(width, 800)
            self.open_watch()
            self.assert_text("29 videos", "[role=status]")
            self.assert_element('form button:contains("Team India")')
            cut = self.execute_script("""
                const ctx = document.createElement('canvas').getContext('2d');
                return [...document.querySelectorAll('#watch-results select, form select')]
                  .filter(s => {
                    const css = getComputedStyle(s);
                    ctx.font = `${css.fontWeight} ${css.fontSize} ${css.fontFamily}`;
                    const text = ctx.measureText(s.selectedOptions[0].text).width;
                    const room = s.clientWidth - parseFloat(css.paddingLeft)
                      - parseFloat(css.paddingRight);
                    return text > room;
                  })
                  .map(s => s.id);
                """)
            self.assertEqual([], cut, width)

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
