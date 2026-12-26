import datetime
from contextlib import ExitStack

import pytest
from django.utils import timezone
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.tests import test_ui
from server.tests.base import create_player
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament.models import (
    Match,
    MatchStats,
    Registration,
    Tournament,
    TournamentField,
)
from server.utils import today

HERO = "Your home for"
FINISH = "Finish signing up"
COMPLETE_LINK = 'a[href="/registration/me"]'


@pytest.mark.django_db(transaction=True)
class TestHomeIntegration(BaseCase):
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

    def test_footer_links_and_hero_gap_at_desktop_width(self) -> None:
        self.set_window_size(1280, 900)
        self.open(APP_URL)
        self.wait_for_text(HERO, timeout=30)
        heights = self.execute_script(
            "return [...document.querySelectorAll('footer nav a')]"
            ".map(a => a.getBoundingClientRect().height)"
        )
        self.assertTrue(heights)
        self.assertGreaterEqual(min(heights), 44)
        # The hero sits 24px below the header, as it did before.
        gap = self.execute_script(
            "const section = document.querySelector('section.grow');"
            "const home = section.querySelector('h1').closest('section.grow > div > div > div');"
            "return home.firstElementChild.getBoundingClientRect().top - section.getBoundingClientRect().top"
        )
        self.assertEqual(gap, 24)

    def test_the_hero_headline_is_one_solid_colour(self) -> None:
        self.open(APP_URL)
        self.wait_for_text(HERO, timeout=30)
        style = self.execute_script(
            "const s = getComputedStyle(document.querySelector('h1 span'));"
            "return [s.backgroundImage, s.color]"
        )
        # Brand indigo, not a gradient clipped to the text.
        self.assertEqual(["none", "rgb(33, 56, 142)"], style)

    def test_home_by_visitor_state(self) -> None:
        self.open(APP_URL)
        self.wait_for_text(HERO, timeout=30)
        self.assert_text_not_visible(FINISH)

        user = User.objects.create(username="asha", first_name="Asha", last_name="Verma")
        self.sign_in_as(user)
        self.open(APP_URL)
        self.wait_for_text(FINISH, timeout=30)
        self.assert_text_not_visible(HERO)
        self.assertEqual(len(self.find_elements(COMPLETE_LINK)), 1)
        self.assert_text("Complete my profile", COMPLETE_LINK)
        self.assert_text_not_visible("My child")

        create_player(user)
        self.open(APP_URL)
        self.wait_for_text("Hey Asha", timeout=30)
        self.assert_text(f"Your {today().year} season")
        self.assert_text_not_visible(HERO)

        for first_name, greeting in (("asha", "Hey Asha!"), ("A", "Welcome back!")):
            User.objects.filter(pk=user.pk).update(first_name=first_name)
            self.open(APP_URL)
            self.wait_for_text(greeting, "h1", timeout=30)

    def hero_links(self) -> list[str]:
        return self.execute_script(
            "return [...document.querySelectorAll('section:has(svg.scene):not(:has(section)) a')]"
            ".map(a => a.innerText.trim())"
        )

    def allow_motion(self) -> None:
        """The suite asks Chrome for reduced motion, which shows the rest frame."""
        if self.browser != "firefox":
            self.driver.execute_cdp_cmd(
                "Emulation.setEmulatedMedia",
                {"features": [{"name": "prefers-reduced-motion", "value": "no-preference"}]},
            )

    def restore_motion(self) -> None:
        if self.browser != "firefox":
            self.driver.execute_cdp_cmd("Emulation.setEmulatedMedia", {"features": []})

    def test_signed_in_player_gets_the_hero_once_per_session(self) -> None:
        user = User.objects.create(username="asha", first_name="Asha", last_name="Verma")
        create_player(user)
        self.sign_in_as(user)
        self.open(APP_URL)
        self.execute_script("sessionStorage.clear()")
        self.allow_motion()
        try:
            self.open(APP_URL)
            self.wait_for_text("Hey Asha", "h1", timeout=30)
            self.assert_element_present("svg.scene")
            self.assert_element_not_present("svg.scene.rest")
            self.assertNotIn("Register", self.hero_links())
            self.assertNotIn("Find a team", self.hero_links())
            self.assert_text_not_visible(HERO)

            self.open(APP_URL)
            self.wait_for_text("Hey Asha", "h1", timeout=30)
            self.assert_element_present("svg.scene.rest")
        finally:
            self.restore_motion()

    def test_signed_in_without_a_player_gets_the_hero(self) -> None:
        user = User.objects.create(username="asha", first_name="Asha", last_name="Verma")
        self.sign_in_as(user)
        self.open(APP_URL)
        self.wait_for_text(FINISH, timeout=30)
        self.assert_element_present("svg.scene")
        self.assert_text("Hey Asha", "h1")
        self.assertEqual(len(self.find_elements(COMPLETE_LINK)), 1)

    def live_tournament(self, times: dict[str, datetime.datetime]) -> dict[str, Match]:
        day = today()
        event = open_event(
            title="Wall Clock Open",
            type="OPN",
            start_date=day - datetime.timedelta(days=1),
            end_date=day + datetime.timedelta(days=1),
        )
        tournament = Tournament.objects.create(event=event, status=Tournament.Status.LIVE)
        home = Team.objects.create(name="Asha FC")
        matches = {}
        for i, (name, time) in enumerate(times.items()):
            matches[name] = Match.objects.create(
                tournament=tournament,
                sequence_number=i + 1,
                status=Match.Status.SCHEDULED,
                time=time,
                team_1=home,
                team_2=Team.objects.create(name=f"Rival {name}"),
                placeholder_seed_1=1,
                placeholder_seed_2=2,
            )
        return matches

    def test_match_times_read_as_india_wall_clock(self) -> None:
        wall_now = timezone.now() + datetime.timedelta(hours=5, minutes=30)
        later = (wall_now + datetime.timedelta(days=2)).replace(
            hour=7, minute=40, second=0, microsecond=0
        )
        shifted = later + datetime.timedelta(hours=5, minutes=30)
        wrong = shifted.strftime("%I:%M %p").lstrip("0").lower()
        matches = self.live_tournament(
            {
                "live": wall_now - datetime.timedelta(minutes=10),
                "overrun": wall_now - datetime.timedelta(minutes=75 + 40),
                "later": later,
            }
        )
        self.open(APP_URL)
        self.wait_for_text("Wall Clock Open", timeout=30)
        self.assert_text("1 game live")
        self.assert_text("Awaiting score")
        self.assert_text("7:40 am")
        self.assert_text_not_visible(wrong)

        event = matches["live"].tournament.event
        first_day = event.start_date
        self.open(f"{APP_URL}/tournament/{event.slug}/schedule")
        self.wait_for_text("Day 1", timeout=30)
        for name, chip in (("live", "LIVE"), ("overrun", "Awaiting score")):
            match = matches[name]
            assert match.time is not None  # noqa: S101
            self.click(f'button:contains("Day {(match.time.date() - first_day).days + 1}")')
            self.wait_for_element(f'[id="{match.id}"]')
            self.assertIn(chip, self.get_text(f'[id="{match.id}"]'))

    def test_next_match_counts_only_this_events_team(self) -> None:
        wall_now = timezone.now() + datetime.timedelta(hours=5, minutes=30)
        day = today()
        past = open_event(
            title="Last Year Open",
            type="OPN",
            start_date=day - datetime.timedelta(days=300),
            end_date=day - datetime.timedelta(days=299),
        )
        event = open_event(
            title="Nationals Now",
            type="OPN",
            start_date=day,
            end_date=day + datetime.timedelta(days=2),
        )
        tournament = Tournament.objects.create(event=event, status=Tournament.Status.LIVE)
        old_team = Team.objects.create(name="Old FC")
        new_team = Team.objects.create(name="New FC")
        for i, (team, rival, hours) in enumerate(
            ((old_team, "Early Rival", 1), (new_team, "Later Rival", 2))
        ):
            Match.objects.create(
                tournament=tournament,
                sequence_number=i + 1,
                status=Match.Status.SCHEDULED,
                time=wall_now + datetime.timedelta(days=1, hours=hours),
                team_1=team,
                team_2=Team.objects.create(name=rival),
                placeholder_seed_1=1,
                placeholder_seed_2=2,
            )
        user = User.objects.create(username="jas", first_name="Jas", last_name="Singh")
        player = create_player(user)
        Registration.objects.create(event=past, team=old_team, player=player)
        Registration.objects.create(event=event, team=new_team, player=player)

        self.sign_in_as(user)
        self.open(APP_URL)
        self.wait_for_text("Hey Jas", timeout=30)
        self.wait_for_text("vs Later Rival", timeout=30)
        self.assert_text_not_visible("vs Early Rival")

    def test_your_team_follows_the_next_match_event(self) -> None:
        wall_now = timezone.now() + datetime.timedelta(hours=5, minutes=30)
        day = today()
        events = [
            open_event(
                title=title,
                type="OPN",
                start_date=day,
                end_date=day + datetime.timedelta(days=2),
            )
            for title in ("Opens", "Womens Nationals")
        ]
        user = User.objects.create(username="jas", first_name="Jas", last_name="Singh")
        player = create_player(user)
        for event, name, hours in zip(events, ("Opens FC", "Womens FC"), (30, 2), strict=True):
            tournament = Tournament.objects.create(event=event, status=Tournament.Status.LIVE)
            team = Team.objects.create(name=name)
            Registration.objects.create(event=event, team=team, player=player)
            Match.objects.create(
                tournament=tournament,
                sequence_number=1,
                status=Match.Status.SCHEDULED,
                time=wall_now + datetime.timedelta(hours=hours),
                team_1=team,
                team_2=Team.objects.create(name=f"Rival of {name}"),
                placeholder_seed_1=1,
                placeholder_seed_2=2,
            )

        self.sign_in_as(user)
        self.open(APP_URL)
        self.wait_for_text("vs Rival of Womens FC", timeout=30)
        self.assert_text("Womens FC", 'a[href^="/team/"]')
        self.assert_text("Womens Nationals", 'a[href^="/team/"]')

    def freeze_clock(self, wall: datetime.datetime) -> None:
        """Home reads "now" in the browser: pin it to this India wall-clock moment."""
        real_ms = int((wall - datetime.timedelta(hours=5, minutes=30)).timestamp() * 1000)
        self.driver.execute_cdp_cmd(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": f"""
                const T = {real_ms}, Real = Date;
                window.Date = class extends Real {{
                  constructor(...a) {{ a.length ? super(...a) : super(T); }}
                  static now() {{ return T; }}
                }};
                """},
        )

    def test_next_match_tile_states(self) -> None:
        if self.browser == "firefox":
            self.skipTest("the clock is frozen over CDP")
        day = today()
        noon = datetime.datetime.combine(day, datetime.time(12, 0), datetime.UTC)
        event = open_event(
            title="Frozen Open",
            type="OPN",
            start_date=day - datetime.timedelta(days=1),
            end_date=day + datetime.timedelta(days=2),
        )
        tournament = Tournament.objects.create(event=event, status=Tournament.Status.LIVE)
        field = TournamentField.objects.create(tournament=tournament, name="Field 3")
        users = {}

        def player(
            name: str,
            offset: datetime.timedelta,
            *,
            stats: tuple[int, int] | None,
            second: bool = False,
        ) -> None:
            user = User.objects.create(username=name, first_name=name)
            users[name] = user
            mine = Team.objects.create(name=f"{name} FC")
            rival = Team.objects.create(name="West Coast Rascals")
            Registration.objects.create(event=event, team=mine, player=create_player(user))
            team_1, team_2 = (rival, mine) if second else (mine, rival)
            match = Match.objects.create(
                tournament=tournament,
                sequence_number=Match.objects.count() + 1,
                status=Match.Status.SCHEDULED,
                time=noon + offset,
                team_1=team_1,
                team_2=team_2,
                placeholder_seed_1=1,
                placeholder_seed_2=2,
                field=field,
            )
            if stats:
                MatchStats.objects.create(
                    match=match,
                    tournament=tournament,
                    initial_possession=team_1,
                    current_possession=team_1,
                    score_team_1=stats[0],
                    score_team_2=stats[1],
                )

        player("Livea", datetime.timedelta(minutes=-10), stats=(6, 4), second=True)
        player("Livenostats", datetime.timedelta(minutes=-11), stats=None)
        player("Awaiting", datetime.timedelta(minutes=-150), stats=None)
        player("Today", datetime.timedelta(hours=3), stats=None)
        player("Tomorrow", datetime.timedelta(days=1, hours=3), stats=None)

        self.freeze_clock(noon)
        expected = {
            "Livea": ["LIVE NOW", "4\u20136", "Field 3 \u00b7 vs West Coast Rascals"],
            "Livenostats": ["LIVE NOW", "In play", "Field 3"],
            "Awaiting": ["NEXT MATCH", "Awaiting score", "Field 3"],
            "Today": ["NEXT MATCH", "Today 3:00\u00a0pm", "Field 3"],
            "Tomorrow": ["NEXT MATCH", "Tomorrow 3:00\u00a0pm", "Field 3"],
        }
        tile = "return [...document.querySelectorAll('a.lift')].find(a => /^(LIVE NOW|NEXT MATCH)/i.test(a.innerText.trim()))?.innerText"
        for name, parts in expected.items():
            self.sign_in_as(users[name])
            self.open(APP_URL)
            self.wait_for_text(f"Hey {name}", "h1", timeout=30)
            self.wait_for_text("Frozen Open", timeout=30)
            text = self.execute_script(tile)
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            self.assertEqual(lines[:2], parts[:2], name)
            self.assertTrue(lines[2].startswith(parts[2]), (name, lines))
            if name == "Livea":
                self.assert_text("6 \u2013 4")
