import datetime
from contextlib import ExitStack

import pytest
from django.utils.timezone import now
from selenium.webdriver.common.keys import Keys
from seleniumbase import BaseCase

from server.core.models import Player, Team, User
from server.season.models import Season
from server.tests import test_ui
from server.tests.base import create_event, create_player
from server.tests.localserver import APP_URL, running_test_server
from server.tournament.models import (
    Match,
    MatchEvent,
    MatchStats,
    Registration,
    SpiritScore,
    Tournament,
)
from server.utils import today
from server.videos.models import Video, VideoLink

HISTORY_CARDS = 'section[aria-labelledby="history-heading"] article'

# (days from today, opponent key, [(score for, score against)], placement)
HISTORY = [
    (-10, "bb", [(15, 9), (12, 13)], 3),
    (-150, "bb", [(15, 11)], 1),
    (-300, "dd", [(15, 14)], 2),
    (-450, "bb", [(10, 15)], 5),
    (-600, "dd", [(15, 5)], 4),
    (-750, "bb", [(15, 12)], 6),
    (-900, "dd", [(9, 15)], 7),
    (-1050, "bb", [(15, 8)], 8),
]


@pytest.mark.django_db(transaction=True)
class TestTeamProfileIntegration(BaseCase):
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
        day = today()
        Season.objects.create(
            name="Now",
            start_date=day - datetime.timedelta(days=100),
            end_date=day + datetime.timedelta(days=200),
        )
        self.admin = User.objects.create(username="asha", first_name="Asha", last_name="Verma")
        self.team = Team.objects.create(
            name="Learning to Fly", city="Pune", state_ut="MH", category="Club"
        )
        self.team.admins.add(self.admin)
        self.opponents = {
            "bb": Team.objects.create(name="Bangalore Breakers"),
            "dd": Team.objects.create(name="Delhi Dynamos"),
        }
        self.captain = self.person("Ananya", "Rao")
        self.mvp = self.person("Meera", "Iyer")
        self.coach = self.person("Vikram", "Singh")
        self.tournaments: list[Tournament] = []
        for days, key, scores, place in HISTORY:
            self.tournaments.append(self.play(days, key, scores, place))
        newest = self.tournaments[0]
        self.bench = self.person("Rahul", "Bench")
        for player, role, playing in (
            (self.captain, "CAP", True),
            (self.mvp, "DFLT", True),
            (self.coach, "COACH", False),
            (self.bench, "DFLT", False),
        ):
            Registration.objects.create(
                event=newest.event, team=self.team, player=player, role=role, is_playing=playing
            )
        stats = MatchStats.objects.create(
            match=Match.objects.get(tournament=newest, sequence_number=1),
            tournament=newest,
            initial_possession=self.team,
            current_possession=self.team,
        )
        for scorer, assister in ((self.captain, self.mvp), (self.captain, self.mvp)):
            MatchEvent.objects.create(
                stats=stats, team=self.team, type="SC", scored_by=scorer, assisted_by=assister
            )
        MatchEvent.objects.create(stats=stats, team=self.team, type="BL", block_by=self.mvp)
        self.url = f"{APP_URL}/team/{self.team.slug}"

    def person(self, first: str, last: str) -> Player:
        user = User.objects.create(username=first.lower(), first_name=first, last_name=last)
        return create_player(user)

    def spirit(self, mvp: Player | None = None) -> SpiritScore:
        return SpiritScore.objects.create(
            rules=2, fouls=2, fair=2, positive=2, communication=2, total=10, mvp_v2=mvp
        )

    def play(
        self,
        days: int,
        key: str,
        scores: list[tuple[int, int]],
        place: int | None,
        status: str = "COM",
    ) -> Tournament:
        event = create_event(f"Open {days}")
        event.start_date = today() + datetime.timedelta(days=days)
        event.end_date = event.start_date + datetime.timedelta(days=2)
        event.location = "Bengaluru"
        event.save()
        tournament = Tournament.objects.create(event=event, status=status)
        opponent = self.opponents[key]
        tournament.teams.add(self.team, opponent)
        if place:
            tournament.current_seeding = {str(place): self.team.id}
            tournament.save()
        for i, (mine, theirs) in enumerate(scores, 1):
            Match.objects.create(
                tournament=tournament,
                sequence_number=i,
                status="COM",
                time=now() + datetime.timedelta(days=days, minutes=i),
                team_1=self.team,
                team_2=opponent,
                score_team_1=mine,
                score_team_2=theirs,
                placeholder_seed_1=1,
                placeholder_seed_2=2,
                spirit_score_team_1=self.spirit(self.mvp),
                spirit_score_team_2=self.spirit(),
            )
        return tournament

    def matches(self, key: str | None = None) -> list[tuple[int, int]]:
        return [s for _, k, scores, _ in HISTORY for s in scores if key is None or k == key]

    def wins(self, scores: list[tuple[int, int]]) -> int:
        return sum(1 for mine, theirs in scores if mine > theirs)

    def test_hero_and_summary(self) -> None:
        self.open(self.url)
        self.assert_text("Learning to Fly", "h1")
        self.assert_text("Club")
        self.assert_text("Pune, Maharashtra")
        self.assert_text(f"{len(HISTORY)} tournaments · {len(self.matches())} games")
        self.assertNotIn("since", self.get_text("body").lower())

    def test_stat_tiles(self) -> None:
        self.open(self.url)
        played = self.matches()
        wins = self.wins(played)
        losses = len(played) - wins
        self.assert_text(f"{wins}\u2013{losses}", '[data-tile="record"]')
        self.assert_text("WON\u2013LOST", '[data-tile="record"]')
        self.assert_text(f"{round(wins / len(played) * 100)}%", '[data-tile="win-rate"]')
        self.assertEqual(self.get_text('[data-tile="titles"] dd'), "1")
        self.assertEqual(self.get_text('[data-tile="titles"] dt').lower(), "tournament won")
        self.assertEqual(self.get_text('[data-tile="podiums"] dd'), "3")
        self.assertIn("bg-green-50", self.get_attribute('[data-tile="titles"]', "class"))
        self.assertIn("bg-yellow-50", self.get_attribute('[data-tile="spirit"]', "class"))
        self.assert_text("10.0", '[data-tile="spirit"]')

    def test_no_title_or_podium_tiles_without_podiums(self) -> None:
        for tournament, place in zip(self.tournaments, range(4, 12), strict=False):
            tournament.current_seeding = {str(place): self.team.id}
            tournament.save()
        self.open(self.url)
        self.assert_element('[data-tile="record"]')
        self.assert_element_absent('[data-tile="titles"]')
        self.assert_element_absent('[data-tile="podiums"]')

    def test_recent_form_rows_and_opponent_link(self) -> None:
        self.open(self.url)
        rows = 'section[aria-labelledby="form-heading"] li'
        self.assertEqual(len(self.find_elements(rows)), 5)
        self.assert_text("Recent matches", "#form-heading")
        self.assertNotIn("Latest first", self.get_text("body"))
        letters = self.get_text('section[aria-labelledby="form-heading"] ol')
        self.assertIn("15\u20139", letters)
        self.assertIn("12\u201313", letters)
        self.assertIn("W", letters)
        self.assertIn("L", letters)
        self.click(f'{rows} a:contains("Bangalore Breakers")')
        self.assert_text("Bangalore Breakers", "h1")
        self.assertTrue(self.get_current_url().endswith(f"/team/{self.opponents['bb'].slug}"))

    def test_season_roster_and_player_link(self) -> None:
        self.open(self.url)
        roster = 'section[aria-labelledby="roster-heading"]'
        self.assert_text("This season", roster)
        self.assert_text("Captain", roster)
        self.assert_text("Coach", roster)
        self.assert_text("Meera Iyer", roster)
        groups = self.find_elements(f"{roster} ul")
        self.assertEqual(len(groups), 2)
        self.assertIn("Ananya Rao", groups[0].text)
        self.assertNotIn("Vikram Singh", groups[0].text)
        self.assertNotIn("Rahul Bench", groups[0].text)
        self.assertIn("Vikram Singh", groups[1].text)
        self.assertIn("Rahul Bench", groups[1].text)
        self.assertIn("non-players", self.get_text(roster).lower())
        self.assertNotIn("staff", self.get_text(roster).lower())
        self.click(f'{roster} a:contains("Ananya Rao")')
        self.assert_text("Ananya Rao", "h1")
        self.assertTrue(self.get_current_url().endswith(f"/player/{self.captain.slug}"))
        self.assert_text("Learning to Fly", "[data-back-pill]")

    def test_leaders(self) -> None:
        self.open(self.url)
        goals = '[data-leaders="goals"]'
        self.assert_text("Ananya Rao", goals)
        self.assertEqual(self.get_text(f"{goals} li:first-child b"), "2")
        self.assert_text("Meera Iyer", '[data-leaders="assists"]')
        self.assert_text("Meera Iyer", '[data-leaders="blocks"]')
        self.assertEqual(
            self.get_text('[data-leaders="mvp"] li:first-child b'), str(len(self.matches()))
        )
        self.assert_element_absent('[data-leaders="msp"]')

    def test_history_groups_and_folds(self) -> None:
        self.open(self.url)
        history = 'section[aria-labelledby="history-heading"]'
        self.assertEqual(len(self.find_elements(f"{history} article")), 6)
        years = {t.event.start_date.year for t in self.tournaments[:6]}
        headings = [e.text for e in self.find_elements(f"{history} h3")]
        self.assertEqual(headings, [str(y) for y in sorted(years, reverse=True)])
        self.assert_text("Show 2 earlier tournaments", history)
        self.assert_text("1st", history)
        self.assert_text("W\u2013L 1\u20131", history)
        self.click('button:contains("Show 2 earlier tournaments")')
        self.assertEqual(len(self.find_elements(f"{history} article")), 8)
        self.assert_element_absent('button:contains("earlier tournament")')

    def test_focus_lands_on_first_new_card(self) -> None:
        self.open(self.url)
        self.click('button:contains("Show 2 earlier tournaments")')
        self.wait_for_element("[data-first-new]")
        title = self.get_text("[data-first-new] a")
        focused = self.execute_script(
            "return document.activeElement.closest('[data-first-new]') !== null"
        )
        self.assertTrue(focused, title)
        self.assertIn(self.tournaments[6].event.title, title)

    def test_matches_and_roster_link(self) -> None:
        self.open(self.url)
        slug = self.tournaments[0].event.slug
        card = f'article:has(a[href="/tournament/{slug}"])'
        self.click(f'{card} a:contains("Matches & roster")')
        self.assertTrue(
            self.get_current_url().endswith(f"/tournament/{slug}/team/{self.team.slug}")
        )

    def test_head_to_head(self) -> None:
        self.open(self.url)
        h2h = 'section[aria-labelledby="h2h-heading"]'
        bb = self.matches("bb")
        self.assert_text("Bangalore Breakers", h2h)
        self.assert_text(f"{len(bb)} games", h2h)
        self.assert_text(f"{self.wins(bb)}\u2013{len(bb) - self.wins(bb)}", h2h)
        self.click(f'{h2h} a:contains("Delhi Dynamos")')
        self.assert_text("Delhi Dynamos", "h1")

    def test_empty_team(self) -> None:
        empty = Team.objects.create(name="Fresh Team")
        self.open(f"{APP_URL}/team/{empty.slug}")
        self.assert_text("Fresh Team", "h1")
        self.assert_text("No tournaments yet")
        self.assert_element_absent('[data-tile="record"]')
        self.assert_element_absent('button:contains("Watch")')

    def test_unknown_team_not_found(self) -> None:
        self.open(f"{APP_URL}/team/nobody-here")
        self.assert_text("We couldn't find that team", "h1")
        self.assert_element('a:contains("Browse teams")')

    def test_admin_sees_edit_buttons(self) -> None:
        self.sign_in_as(self.admin)
        self.open(self.url)
        self.assert_text("Edit name")
        self.assert_element('a:contains("Edit details")')
        self.assertTrue(
            self.get_attribute('a:contains("Edit details")', "href").endswith(
                f"/team/{self.team.slug}/edit"
            )
        )

    def test_anonymous_sees_no_edit_buttons(self) -> None:
        self.open(self.url)
        self.assert_text("Learning to Fly", "h1")
        self.assert_element_absent('button:contains("Edit name")')
        self.assert_element_absent('a:contains("Edit details")')

    def test_tournament_team_header_links_here(self) -> None:
        slug = self.tournaments[0].event.slug
        self.open(f"{APP_URL}/tournament/{slug}/team/{self.team.slug}")
        self.assert_element_absent("h1 a")
        self.assert_element_absent("div.my-2 a")
        self.assert_element("h1 + div a")
        self.assert_text("View team profile", "h1 + div a")
        self.click('h1 + div a:contains("View team profile")')
        self.assert_text("This season")
        self.assertTrue(self.get_current_url().endswith(f"/team/{self.team.slug}"))

    def test_tournament_team_opens_the_opponents_page(self) -> None:
        newest, rival, other = self.tournaments[0], self.opponents["bb"], self.opponents["dd"]
        # A match only the rival plays, so its list can't pass for this team's.
        newest.teams.add(other)
        Match.objects.create(
            tournament=newest,
            sequence_number=3,
            status="COM",
            time=now() + datetime.timedelta(days=-10, minutes=3),
            team_1=rival,
            team_2=other,
            score_team_1=15,
            score_team_2=10,
            placeholder_seed_1=2,
            placeholder_seed_2=3,
        )
        self.set_window_size(390, 844)
        slug = newest.event.slug
        self.open(f"{APP_URL}/tournament/{slug}/team/{self.team.slug}")
        self.assert_text("Learning to Fly", "h1")
        days = '[data-testid="day-matches"]'
        self.click(f'{days} a:contains("Bangalore Breakers")')
        self.assert_text("Bangalore Breakers", "h1")
        self.assertTrue(self.get_current_url().endswith(f"/tournament/{slug}/team/{rival.slug}"))
        self.assert_element(f'{days} a:contains("Delhi Dynamos")')
        # Back to the first team, whose matches are cached now.
        self.go_back()
        self.assert_text("Learning to Fly", "h1")
        self.assert_element(f'{days} a:contains("Bangalore Breakers")')
        self.assert_element_absent(f'{days} a:contains("Delhi Dynamos")')

    def test_opponents_matches_that_fail_to_load_say_so(self) -> None:
        slug, rival = self.tournaments[0].event.slug, self.opponents["bb"].slug
        self.open(f"{APP_URL}/tournament/{slug}/team/{self.team.slug}")
        self.assert_text("Learning to Fly", "h1")
        self.execute_script(
            """const failing = arguments[0];
            const original = window.fetch.bind(window);
            window.fetch = (input, init) =>
              String(input).endsWith(failing)
                ? Promise.resolve(new Response(null, {status: 500}))
                : original(input, init);""",
            f"/team/{rival}/matches",
        )
        self.click('[data-testid="day-matches"] a:contains("Bangalore Breakers")')
        self.assert_text("Bangalore Breakers", "h1")
        self.assert_text("Couldn't load the matches.", '[role="alert"]')

    def test_no_horizontal_scroll_at_narrowest_width(self) -> None:
        self.set_window_size(375, 900)
        self.open(self.url)
        self.assert_text("Recent matches")
        self.click('button:contains("Show 2 earlier tournaments")')
        overflow = self.execute_script(
            "const d = document.documentElement; return d.scrollWidth - d.clientWidth"
        )
        self.assertLessEqual(overflow, 0)

    def nationals(
        self, title: str, rank: int, typ: str, skill: str | None, **tags: str
    ) -> Tournament:
        event = create_event(title)
        event.start_date = today() - datetime.timedelta(days=20)
        event.end_date = event.start_date + datetime.timedelta(days=2)
        event.stage, event.type, event.skill_division, event.level = "Nationals", typ, skill, "Club"
        for field, value in tags.items():
            setattr(event, field, value)
        event.save()
        return Tournament.objects.create(
            event=event, status="COM", current_seeding={str(rank): self.team.id}
        )

    def seed_rankings(self) -> list[Tournament]:
        made = [
            self.nationals("Nationals 2026 Elite", 1, "MXD", "Elite"),
            self.nationals("Nationals 2026 Challenger", 4, "MXD", "Challenger"),
            self.nationals("Opens Nationals (Challenger)", 1, "OPN", "Challenger"),
            self.nationals("Opens Nationals (Elite)", 1, "OPN", "Elite"),
            self.nationals("Womens Nationals", 3, "WMN", None),
            self.nationals("Masters Nationals", 5, "MXD", None, age="Masters"),
        ]
        return made

    def test_rankings_badges(self) -> None:
        made = self.seed_rankings()
        Tournament.objects.filter(pk__in=[made[1].pk, made[3].pk]).update(current_seeding={})
        self.open(self.url)
        self.assert_element('ul[aria-label="National rankings"]')
        badges = self.find_elements("a[data-ranking]")
        self.assertEqual(len(badges), 4)
        texts = [b.text for b in badges]
        self.assertIn("#1", texts[0])
        self.assertIn("Mixed \u00b7 Elite", texts[0])
        self.assertIn("Nationals 2026", texts[0])
        self.assertEqual(texts[0].count("Elite"), 1)
        self.assertIn("Opens \u00b7 Challenger", texts[1])
        self.assertIn("#3", texts[2])
        self.assertIn("Womens", texts[2])
        self.assertIn("#5", texts[3])
        self.assertIn("Masters Mixed", texts[3])
        classes = [b.get_attribute("class") for b in badges]
        self.assertIn("border-l-amber-400", classes[0])
        self.assertNotIn("amber", classes[1])
        self.assertIn("border-l-gray-200", classes[1])
        self.assertIn("border-l-orange-500", classes[2])
        self.assertIn("border-l-gray-200", classes[3])
        self.assertEqual(
            self.execute_script(
                "return document.querySelector('a[data-ranking]').textContent.includes('Ranked 1st, ')"
            ),
            True,
        )
        href = self.get_attribute("a[data-ranking]", "href")
        self.assertTrue(href.endswith(f"/tournament/{made[0].event.slug}/team/{self.team.slug}"))
        self.click("a[data-ranking]")
        self.assert_text("Learning to Fly", "h1")
        self.assertIn(f"/tournament/{made[0].event.slug}/team/", self.get_current_url())

    def test_no_rankings_list_when_unranked(self) -> None:
        self.open(self.url)
        self.assert_text("Learning to Fly", "h1")
        self.assert_element_absent('ul[aria-label="National rankings"]')

    def test_team_links_are_not_underlined(self) -> None:
        self.open(self.url)
        self.assert_text("Recent matches")
        classes = self.execute_script(
            "return [...document.querySelectorAll('a[href^=\"/team/\"], section a')]"
            ".map(a => a.className).join(' ')"
        )
        self.assertNotIn("underline", classes)

    def add_roster(
        self, days: int, typ: str, first: str, last: str, team: Team | None = None
    ) -> None:
        team = team or self.team
        event = create_event(f"{typ} Cup {team.name}")
        event.start_date = today() + datetime.timedelta(days=days)
        event.end_date = event.start_date + datetime.timedelta(days=2)
        event.type = typ
        event.save()
        Tournament.objects.create(event=event, status="COM")
        Registration.objects.create(
            event=event, team=team, player=self.person(first, last), role="DFLT"
        )

    def test_roster_division_tabs(self) -> None:
        self.add_roster(-20, "OPN", "Zara", "Khan")
        self.add_roster(-30, "WMN", "Priya", "Das")
        self.open(self.url)
        self.assert_element('[role="tablist"][aria-label="Roster by division"]')
        tabs = "[role=tablist] [role=tab]"
        self.assertTrue(self.find_elements(tabs)[0].text.startswith("Mixed 2"))
        self.assertEqual(
            [t.text.split()[0] for t in self.find_elements(tabs)], ["Mixed", "Opens", "Womens"]
        )
        selected = lambda i: self.get_attribute(f"#roster-tab-{i}", "aria-selected")  # noqa: E731
        self.assertEqual([selected(i) for i in range(3)], ["true", "false", "false"])
        self.assert_text("Meera Iyer", "#roster-panel")
        self.assertEqual(self.get_attribute("#roster-panel", "role"), "tabpanel")
        self.click("#roster-tab-1")
        self.assert_text("Zara Khan", "#roster-panel")
        self.assertNotIn("Meera Iyer", self.get_text("#roster-panel"))
        self.assertEqual(selected(1), "true")
        self.send_keys("#roster-tab-1", Keys.ARROW_RIGHT)
        self.assert_text("Priya Das", "#roster-panel")
        self.assertEqual(selected(2), "true")
        self.assertEqual(self.execute_script("return document.activeElement.id"), "roster-tab-2")
        self.assertEqual(self.get_attribute("#roster-tab-2", "aria-controls"), "roster-panel")
        self.assertEqual(self.get_attribute("#roster-panel", "aria-labelledby"), "roster-tab-2")
        self.assertEqual(self.get_attribute("#roster-tab-2", "tabindex"), "0")
        self.send_keys("#roster-tab-2", Keys.ARROW_RIGHT)
        self.assertEqual(selected(0), "true")
        self.send_keys("#roster-tab-0", Keys.ARROW_LEFT)
        self.assertEqual(selected(2), "true")
        self.send_keys("#roster-tab-2", Keys.HOME)
        self.assertEqual(selected(0), "true")
        self.send_keys("#roster-tab-0", Keys.END)
        self.assertEqual(selected(2), "true")
        self.assertEqual(self.get_attribute("#roster-tab-0", "tabindex"), "-1")

    def test_single_division_has_no_tablist(self) -> None:
        self.open(self.url)
        self.assert_text("Meera Iyer", "#roster-panel")
        self.assert_element_absent('[role="tablist"]')

    def test_roster_tab_resets_when_navigating_to_another_team(self) -> None:
        self.add_roster(-20, "OPN", "Zara", "Khan")
        rival = self.opponents["bb"]
        self.add_roster(-15, "MXD", "Nina", "Paul", rival)
        self.add_roster(-25, "OPN", "Omar", "Ali", rival)
        self.open(f"{APP_URL}/team/{rival.slug}")
        self.assert_text("Nina Paul", "#roster-panel")
        self.click('section[aria-labelledby="h2h-heading"] a:contains("Learning to Fly")')
        self.assert_text("Learning to Fly", "h1")
        self.click("#roster-tab-1")
        self.assertEqual(self.get_attribute("#roster-tab-1", "aria-selected"), "true")
        self.click('section[aria-labelledby="form-heading"] li a:contains("Bangalore Breakers")')
        self.assert_text("Bangalore Breakers", "h1")
        self.assert_text("Nina Paul", "#roster-panel")
        self.assertEqual(self.get_attribute("#roster-tab-0", "aria-selected"), "true")
        self.assertEqual(self.get_attribute("#roster-tab-0", "tabindex"), "0")
        self.assertEqual(self.get_attribute("#roster-tab-1", "tabindex"), "-1")

    def film_every_match(self) -> None:
        for n, match in enumerate(Match.objects.filter(team_1=self.team), 1):
            video = Video.objects.create(youtube_id=f"v{n:010d}", title=f"Stream {n}")
            VideoLink.objects.create(video=video, match=match, source="auto")

    def watch_latest(self) -> None:
        self.click(f"{HISTORY_CARDS} button:contains('Watch')")

    def test_each_tournament_card_holds_its_videos(self) -> None:
        self.film_every_match()
        self.open(self.url)
        latest = f"{HISTORY_CARDS}:contains('{self.tournaments[0].event.title}')"
        watch = f"{latest} button:contains('Watch 2 videos')"
        self.assertEqual(self.get_attribute(watch, "aria-expanded"), "false")
        self.assert_element_not_visible(f"{latest} [data-video-card]")
        panel = "#" + self.get_attribute(watch, "aria-controls")
        display = "return getComputedStyle(document.querySelector(arguments[0])).display"
        self.assertEqual(self.execute_script(display, panel), "none")
        self.assert_text(
            "Watch 1 video", f"{HISTORY_CARDS}:contains('{self.tournaments[1].event.title}')"
        )

        self.click(watch)
        self.assertEqual(self.get_attribute(watch, "aria-expanded"), "true")
        cards = self.find_elements(f"{latest} [data-video-card] a[target=_blank]")
        self.assertEqual(len(cards), 2)
        newest = Match.objects.get(tournament=self.tournaments[0], sequence_number=2)
        self.assertEqual(cards[0].get_attribute("href"), newest.video_links.get().video.watch_url)
        self.assertIn("v Bangalore Breakers", cards[0].text)
        self.assertIn("Lost 12\u201313", cards[0].text)
        self.assertIn("Won 15\u20139", cards[1].text)
        # The card names the tournament: the videos don't repeat it.
        self.assertNotIn(self.tournaments[0].event.title, cards[0].text)

        self.click(watch)
        self.assertEqual(self.get_attribute(watch, "aria-expanded"), "false")
        self.assert_element_not_visible(f"{latest} [data-video-card]")

    def test_opening_videos_leaves_the_next_card_its_height(self) -> None:
        latest, beside = self.tournaments[0], self.tournaments[1]
        # The same start date puts both in one year's grid, side by side.
        beside.event.start_date = latest.event.start_date
        beside.event.save()
        self.film_every_match()
        self.set_window_size(1280, 900)
        self.open(self.url)
        card = f"{HISTORY_CARDS}:contains('{beside.event.title}')"
        before = self.find_element(card).rect
        self.click(f"{HISTORY_CARDS}:contains('{latest.event.title}') button:contains('Watch')")
        self.wait_for_element(f"{HISTORY_CARDS} [data-video-card]")
        after = self.find_element(card).rect
        self.assertEqual(after["y"], before["y"], "not side by side")
        self.assertEqual(after["height"], before["height"])

    def test_a_tournament_without_videos_has_no_watch_button(self) -> None:
        match = Match.objects.get(tournament=self.tournaments[1])
        video = Video.objects.create(youtube_id="only0000001", title="Only")
        VideoLink.objects.create(video=video, match=match, source="auto")
        self.open(self.url)
        self.assertEqual(len(self.find_elements(f"{HISTORY_CARDS} button:contains('Watch')")), 1)
        self.assert_text(
            "Watch 1 video", f"{HISTORY_CARDS}:contains('{self.tournaments[1].event.title}')"
        )

    def test_a_match_in_parts_has_a_button_per_part(self) -> None:
        match = Match.objects.filter(team_1=self.team).latest("time")
        for n in (1, 2):
            video = Video.objects.create(
                youtube_id=f"part{n:07d}", status="completed", duration_s=3000
            )
            VideoLink.objects.create(video=video, match=match, source="auto")
        self.open(self.url)
        self.watch_latest()
        videos = 'section[aria-labelledby="history-heading"]'
        for n in (1, 2):
            part = f'{videos} a:contains("Part {n}")'
            self.assertEqual(
                self.get_attribute(part, "href"),
                f"https://www.youtube.com/watch?v=part{n:07d}",
            )
        self.assert_element_absent(f'{videos} a:contains("Part 3")')

    def test_on_a_phone_part_buttons_sit_beside_the_thumbnail(self) -> None:
        match = Match.objects.filter(team_1=self.team).latest("time")
        for n in (1, 2):
            video = Video.objects.create(
                youtube_id=f"part{n:07d}", status="completed", duration_s=3000
            )
            VideoLink.objects.create(video=video, match=match, source="auto")
        self.set_window_size(390, 900)
        self.open(self.url)
        self.watch_latest()
        card = 'section[aria-labelledby="history-heading"] [data-video-card]'
        self.wait_for_element(card)
        box = self.execute_script(
            """const card = document.querySelector(arguments[0]);
            const r = el => el.getBoundingClientRect();
            const thumb = r(card.querySelector("[data-thumbnail]"));
            const part = r([...card.querySelectorAll("a")].find(a => a.textContent.includes("Part 1")));
            return {thumbRight: thumb.right, thumbHeight: thumb.height,
                    cardHeight: r(card).height, partLeft: part.left};""",
            card,
        )
        self.assertGreaterEqual(box["partLeft"], box["thumbRight"], box)
        # The picture fills the card's height: no empty strip under it.
        self.assertGreaterEqual(box["thumbHeight"], box["cardHeight"] - 2, box)

    def test_part_labels_stay_on_one_line_on_a_small_phone(self) -> None:
        match = Match.objects.filter(team_1=self.team).latest("time")
        for n in (1, 2):
            video = Video.objects.create(
                youtube_id=f"part{n:07d}", status="completed", duration_s=3000
            )
            VideoLink.objects.create(video=video, match=match, source="auto")
        self.set_window_size(500, 900)
        self.open(self.url)
        self.watch_latest()
        card = 'section[aria-labelledby="history-heading"] [data-video-card]'
        self.wait_for_element(card)
        # A history card's width on a 320px phone; browsers won't open a window that narrow.
        lines = self.execute_script(
            """const card = document.querySelector(arguments[0]);
            card.closest("article").style.width = "288px";
            return [...card.querySelectorAll("a")].filter(a => a.textContent.includes("Part")).map(a => {
                const walk = document.createTreeWalker(a, NodeFilter.SHOW_TEXT);
                const tops = new Set();
                for (let t = walk.nextNode(); t; t = walk.nextNode()) {
                    if (t.parentElement.closest(".sr-only") || !t.textContent.trim()) continue;
                    const range = document.createRange();
                    range.selectNodeContents(t);
                    for (const r of range.getClientRects()) tops.add(Math.round(r.top));
                }
                return tops.size;
            });""",
            card,
        )
        self.assertEqual(lines, [1, 1])

    def test_the_whole_card_opens_the_video(self) -> None:
        self.film_every_match()
        self.open(self.url)
        self.watch_latest()
        card = 'section[aria-labelledby="history-heading"] [data-video-card]'
        self.wait_for_element(card)
        href = self.execute_script(
            """const thumb = document.querySelector(arguments[0] + " [data-thumbnail]");
            thumb.scrollIntoView({block: "center", behavior: "instant"});
            const r = thumb.getBoundingClientRect();
            const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
            return hit.closest("a")?.href ?? null;""",
            card,
        )
        self.assertTrue(href and href.startswith("https://www.youtube.com/watch?v="), href)

    def test_taps_around_part_buttons_open_the_video(self) -> None:
        match = Match.objects.filter(team_1=self.team).latest("time")
        for n in (1, 2):
            video = Video.objects.create(
                youtube_id=f"part{n:07d}", status="completed", duration_s=3000
            )
            VideoLink.objects.create(video=video, match=match, source="auto")
        card = 'section[aria-labelledby="history-heading"] [data-video-card]'
        # Firefox scrolls smoothly: an instant scroll measures a page at rest.
        hits = """const card = document.querySelector(arguments[0]);
            card.scrollIntoView({block: "center", behavior: "instant"});
            const r = el => el.getBoundingClientRect();
            const at = (x, y) => document.elementFromPoint(x, y)?.closest("a")?.href ?? null;
            const links = [...card.querySelectorAll("a")];
            const p1 = r(links.find(a => a.textContent.includes("Part 1")));
            const p2 = r(links.find(a => a.textContent.includes("Part 2")));
            return {gap: at((p1.right + p2.left) / 2, p1.top + p1.height / 2),
                    under: at(p1.left + 4, p1.bottom + 4),
                    part2: at(p2.left + p2.width / 2, p2.top + p2.height / 2),
                    thumb: r(card.querySelector("[data-thumbnail]")).height};"""
        for width in (390, 1280):
            self.set_window_size(width, 900)
            self.open(self.url)
            self.watch_latest()
            self.wait_for_element(card)
            box = self.execute_script(hits, card)
            first = "https://www.youtube.com/watch?v=part0000001"
            self.assertEqual(box["gap"], first, (width, box))
            self.assertEqual(box["under"], first, (width, box))
            self.assertEqual(box["part2"], "https://www.youtube.com/watch?v=part0000002", box)
            self.assertGreater(box["thumb"], 60, (width, box))

    def test_a_tagged_video_shows_its_title_and_event(self) -> None:
        video = Video.objects.create(
            youtube_id="kupa0000001",
            title="KUPA Wild Five | Finals",
            event_name="KUPA Wild Five 2023",
        )
        video.teams.add(self.team)
        self.open(self.url)
        # No Hub tournament holds it, so it gets its own section after the history.
        section = 'section[aria-labelledby="other-videos-heading"]'
        self.assert_text("Videos from other events", f"{section} h2")
        card = f"{section} a[target=_blank]"
        self.assert_text("KUPA Wild Five | Finals", card)
        self.assert_text("KUPA Wild Five 2023", card)
        self.assert_element_absent(f"{HISTORY_CARDS} button:contains('Watch')")
        below = "return document.querySelector(arguments[0]).compareDocumentPosition(document.querySelector(arguments[1]))"
        # 4: the section follows the history in the page.
        self.assertTrue(self.execute_script(below, "#history-heading", section) & 4)

    def test_a_team_without_tournaments_just_has_videos(self) -> None:
        fresh = Team.objects.create(name="Fresh Team")
        video = Video.objects.create(youtube_id="kupa0000002", event_name="KUPA 2023")
        video.teams.add(fresh)
        self.open(f"{APP_URL}/team/{fresh.slug}")
        # No history to be "other" than.
        self.assert_exact_text("Videos", "#other-videos-heading")

    def test_a_tagged_video_from_a_played_tournament_sits_in_its_card(self) -> None:
        latest = self.tournaments[0]
        video = Video.objects.create(
            youtube_id="cere0000001", title="Closing ceremony", event=latest.event
        )
        video.teams.add(self.team)
        self.open(self.url)
        card = f"{HISTORY_CARDS}:contains('{latest.event.title}')"
        self.click(f"{card} button:contains('Watch 1 video')")
        self.assert_text("Closing ceremony", f"{card} [data-video-card]")
        self.assert_element_absent("#other-videos-heading")

    def test_other_videos_fold_again_on_another_team(self) -> None:
        rival = self.opponents["bb"]
        for team in (self.team, rival):
            for n in range(7):
                video = Video.objects.create(
                    youtube_id=f"o{team.id:03d}{n:07d}", title=f"Old {n}", event_name="Old Cup"
                )
                video.teams.add(team)
        more = 'button:contains("Show 1 more video")'
        self.open(f"{APP_URL}/team/{rival.slug}")
        self.assert_element(more)
        self.click('section[aria-labelledby="h2h-heading"] a:contains("Learning to Fly")')
        self.assert_text("Learning to Fly", "h1")
        self.click(more)
        self.assert_element_absent(more)
        # The rival's page is cached, so the page doesn't remount on the way back.
        self.click('section[aria-labelledby="h2h-heading"] a:contains("Bangalore Breakers")')
        self.assert_text("Bangalore Breakers", "h1")
        self.assert_element(more)
