import datetime
import os
from contextlib import ExitStack
from unittest import mock

import pytest
from django.utils import timezone
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.tests import test_ui
from server.tests.base import create_player
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament.models import Match, Registration, Tournament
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
        # The server is a subprocess: a dead proxy keeps the contributors
        # endpoint off GitHub, and localhost bypasses it.
        with mock.patch.dict(
            os.environ,
            {"HTTPS_PROXY": "http://127.0.0.1:9", "NO_PROXY": "localhost,127.0.0.1"},
        ):
            cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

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
