"""The site-wide Watch page: filters in the URL, Show more, the empty state, phones."""

import datetime
from contextlib import ExitStack

import pytest
from django.utils import timezone
from selenium.webdriver.common.keys import Keys
from seleniumbase import BaseCase

from server.core.models import Team
from server.national_teams.models import InternationalEvent, Squad
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament.models import Match, Tournament
from server.videos.models import Video, VideoLink

RESULTS = "#watch-results"
CARDS = f"{RESULTS} a[target=_blank]"
CLUB_TAB = 'button:contains("Club & state")'
INDIA_TAB = 'button:contains("Team India")'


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
        self.open_watch()
        self.assert_text("28 videos", "[role=status]")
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

    def india_videos(self) -> None:
        wbuc = InternationalEvent.objects.create(
            name="WBUC 2025", slug="wbuc-2025", start_date=timezone.now().date(), surface="Beach"
        )
        Video.objects.create(
            youtube_id="india000001",
            title="Team India Mixed vs Philippines",
            opponent="Philippines",
            squad=Squad.objects.create(event=wbuc, division="Mixed", age="Open"),
            published_at=timezone.now() - datetime.timedelta(days=3),
        )
        Video.objects.create(
            youtube_id="india000002",
            title="WMUC 2024 India vs USA",
            opponent="USA",
            event_name="WMUC 2024",
            published_at=timezone.now() - datetime.timedelta(days=300),
        )

    def labels(self, select: str) -> list[str]:
        return list(
            self.execute_script(
                f"return [...document.querySelectorAll('{select} option')].map(o => o.text)"
            )
        )

    def test_club_and_team_india_are_two_views(self) -> None:
        self.open_watch()
        self.assert_text("28 videos", "[role=status]")
        self.wait_for_element_present('#watch-type option[value="all"]')  # Filters came.
        self.assert_element_absent(INDIA_TAB)  # No Team India videos yet.
        self.india_videos()
        self.set_window_size(320, 800)
        self.open_watch(f"?team={self.storm.slug}")
        self.assert_text("1 video", "[role=status]")  # Club videos only.
        self.assertEqual("Watch Storm", self.get_value("#watch-team"))
        self.assert_attribute(CLUB_TAB, "aria-pressed", "true")
        self.assert_attribute(INDIA_TAB, "aria-pressed", "false")
        self.assertGreaterEqual(self.get_element(INDIA_TAB).size["height"], 44)
        # On a phone the switch spans the filters, in two equal halves.
        widths = self.execute_script(
            "const form = document.querySelector('form[role=search]').offsetWidth;"
            "const tabs = [...document.querySelectorAll('ul button[aria-pressed]')];"
            "return [form, tabs[0].closest('ul').offsetWidth,"
            " ...tabs.map(t => t.offsetWidth)]"
        )
        self.assertEqual(widths[0], widths[1])
        self.assertLessEqual(abs(widths[2] - widths[3]), 1)
        wide = self.execute_script(
            "return document.documentElement.scrollWidth > document.documentElement.clientWidth"
        )
        self.assertFalse(wide)
        # The view you're on stays as it is, filters and all.
        self.click(CLUB_TAB)
        self.assertEqual(f"?team={self.storm.slug}", self.query())
        self.assertEqual("Watch Storm", self.get_value("#watch-team"))

        # Team India has its own filters: no Hub team or tournament, an event
        # and an age group instead.
        self.click(INDIA_TAB)
        self.assert_attribute(INDIA_TAB, "aria-pressed", "true")
        self.assertEqual("?india=1", self.query())
        self.assert_text("2 videos", "[role=status]")
        self.assert_text("India Mixed v Philippines", RESULTS)
        self.assert_text_not_visible("Watch Storm", RESULTS)
        for gone in ("#watch-team", "#watch-tournament"):
            self.assert_element_absent(gone)
        self.wait_for_element_present('#watch-event option[value="WBUC 2025"]')
        self.assertEqual(["All events", "WBUC 2025", "WMUC 2024"], self.labels("#watch-event"))
        self.assertEqual(["All age groups", "Open"], self.labels("#watch-age"))
        self.select_option_by_value("#watch-event", "WMUC 2024")
        self.assert_text("1 video", "[role=status]")
        self.assert_text("India v USA", RESULTS)
        self.assertEqual("?india=1&event=WMUC+2024", self.query())

        # Clear filters keeps the view and lands in its first field.
        self.click('button:contains("Clear filters")')
        self.assertEqual("?india=1", self.query())
        self.assert_text("2 videos", "[role=status]")
        self.wait_for_ready_state_complete()
        self.assertEqual("watch-event", self.execute_script("return document.activeElement.id"))

        for _ in range(3):  # Clear, the event, then the switch.
            self.go_back()
        self.assert_attribute(CLUB_TAB, "aria-pressed", "true")
        self.assertEqual("Watch Storm", self.get_value("#watch-team"))
        self.go_forward()
        self.assert_attribute(INDIA_TAB, "aria-pressed", "true")
        self.click(CLUB_TAB)
        self.assertEqual("", self.query())
        self.assert_text("28 videos", "[role=status]")

    def test_switching_views_keeps_the_shared_filters(self) -> None:
        self.india_videos()
        Video.objects.create(
            youtube_id="club2019old",
            title="Old club final",
            published_at=datetime.datetime(2019, 6, 1, tzinfo=datetime.UTC),
        )
        self.open_watch(f"?team={self.storm.slug}&type=all&year=2019")
        self.wait_for_element_present('#watch-year option[value="2019"]')
        self.click(INDIA_TAB)
        self.assertEqual("?type=all&year=2019&india=1", self.query())
        # Team India has no 2019 videos: the year still shows as picked once
        # that view's choices come, so the empty list is explained.
        self.wait_for_element_present('#watch-event option[value="WBUC 2025"]')
        self.assertEqual("2019", self.get_value("#watch-year"))
        self.assert_text("No videos match these filters")

    def test_a_shared_india_link_ignores_team_and_tournament(self) -> None:
        self.india_videos()
        self.open_watch(f"?india=1&team={self.storm.slug}&tournament={self.womens.event.slug}")
        self.assert_text("2 videos", "[role=status]")  # The club filters don't narrow it.
        self.assert_element_absent("#watch-team")
        self.assert_element_absent('button:contains("Clear filters")')

    def test_india_other_than_1_is_off(self) -> None:
        for value in ("0", "abc", "true"):
            self.open_watch(f"?india={value}")
            self.assert_text("28 videos", "[role=status]")
            self.assert_element_absent('button:contains("Clear filters")')
            self.assert_element_absent("[role=alert]")

    def test_filters_fill_the_row_in_both_views(self) -> None:
        self.set_window_size(1280, 800)
        self.open_watch()
        self.wait_for_element_present('#watch-type option[value="all"]')
        self.assert_element_absent(INDIA_TAB)
        gap = """return document.querySelector('form[role=search]').getBoundingClientRect().right
            - document.querySelector('#watch-type').getBoundingClientRect().right"""
        self.assertEqual(0, round(self.execute_script(gap)))  # No empty track.
        self.india_videos()
        for query in ("", "?india=1"):
            self.open_watch(query)
            self.wait_for_element(INDIA_TAB)
            self.assertEqual(0, round(self.execute_script(gap)), query)

    def test_every_filter_shows_its_whole_choice(self) -> None:
        self.india_videos()
        for width, query in [(w, q) for w in (320, 1024, 1280) for q in ("", "?india=1")]:
            self.set_window_size(width, 800)
            self.open_watch(query)
            self.assert_text("2 videos" if query else "28 videos", "[role=status]")
            self.wait_for_element_present("#watch-type option[value='all']")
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
            self.assertEqual([], cut, (width, query))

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
