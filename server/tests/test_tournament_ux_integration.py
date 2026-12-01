"""The public standings and schedule label what they show."""

import datetime
from contextlib import ExitStack

import pytest
from django.test import Client
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.tests import test_ui
from server.tests.base import create_player
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament import utils
from server.tournament.models import (
    Bracket,
    Match,
    MatchStats,
    Registration,
    SwissRound,
    Tournament,
    TournamentField,
)
from server.utils import today

IST = datetime.timedelta(hours=5, minutes=30)


@pytest.mark.django_db(transaction=True)
class TestTournamentUxIntegration(BaseCase):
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

    def make(self, title: str, count: int, days: int = 0) -> Tournament:
        day = today()
        event = open_event(
            title=title,
            type="OPN",
            start_date=day - datetime.timedelta(days=days),
            end_date=day + datetime.timedelta(days=days),
        )
        tournament = Tournament.objects.create(event=event, status=Tournament.Status.SCHEDULING)
        teams = [Team.objects.create(name=f"{title} {chr(65 + i)}") for i in range(count)]
        tournament.teams.set(teams)
        tournament.initial_seeding = {str(i + 1): t.id for i, t in enumerate(teams)}
        tournament.save()
        return tournament

    def schedule(self, tournament: Tournament, start: datetime.datetime) -> None:
        field = TournamentField.objects.create(name="Field 1", tournament=tournament)
        matches = Match.objects.filter(tournament=tournament).order_by("id")
        for i, match in enumerate(matches):
            match.time = start + datetime.timedelta(hours=i)
            match.field = field
            match.save()

    def score(self, api: Client, matches: "list[Match]") -> None:
        for match in matches:
            response = api.post(
                f"/api/match/{match.id}/score",
                {"team_1_score": 15, "team_2_score": 9},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 200)

    def test_a_finished_swiss_names_its_tiebreaks_last_round_and_bye(self) -> None:
        tournament = self.make("Swiss", 5)
        utils.build_swiss_round(
            tournament, name="B", sequence_number=1, seeding=[1, 2, 3, 4, 5], num_rounds=2
        )
        self.schedule(tournament, datetime.datetime(2030, 1, 1, 9, tzinfo=datetime.UTC))
        utils.start_tournament(tournament)
        api = Client()
        api.force_login(
            User.objects.create_user("s@example.com", "s@example.com", "pw", is_staff=True)
        )
        for round_number in (1, 2):
            self.score(
                api,
                list(
                    Match.objects.filter(
                        tournament=tournament, sequence_number=round_number, team_1__isnull=False
                    ).order_by("id")
                ),
            )
        self.assertEqual(SwissRound.objects.get().current_round, 2)
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/standings")
        self.click('button:contains("Swiss")')
        self.assert_text("R2 · Final")
        self.assert_text_not_visible("(Current)")
        self.assertEqual(len(self.find_elements('button:contains("R2")')), 1)
        self.assertIn("goals scored", self.get_text('[data-testid="swiss-note"]'))
        self.assert_text("BYE")
        self.assert_text_not_visible("15 - 0")

    def test_brackets_start_with_the_top_one(self) -> None:
        tournament = self.make("Brackets", 24)
        utils.build_pool(tournament, name="A", sequence_number=1, seeding=[1, 4, 5, 8])
        utils.build_pool(tournament, name="B", sequence_number=1, seeding=[2, 3, 6, 7])
        utils.build_bracket(tournament, name="5-8", sequence_number=1)
        utils.build_bracket(tournament, name="1-4", sequence_number=1)
        utils.build_bracket(tournament, name="23-24", sequence_number=1)
        utils.build_bracket(tournament, name="15-16", sequence_number=1)
        for name in ("Final", "3rd"):
            Bracket.objects.create(
                tournament=tournament,
                name=name,
                sequence_number=1,
                initial_seeding={"1": 0, "2": 0},
                current_seeding={"1": 0, "2": 0},
            )
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/standings")
        self.click('button:contains("Brackets")')
        self.assert_text("Bracket 1-4")
        self.assertEqual(self.get_text("ul.flex-column li:first-child"), "Bracket 1-4")
        labels = [e.text for e in self.find_elements("ul.flex-column li")]
        self.assertEqual(
            labels,
            [
                "Bracket 1-4",
                "Bracket 5-8",
                "Bracket 15-16",
                "Bracket 23-24",
                "Bracket Final",
                "Bracket 3rd",
            ],
        )
        self.click('button:contains("Pools")')
        self.assert_text("head-to-head goal difference")
        self.assertEqual(len(self.find_elements("[data-testid=pool-note]")), 2)

    def test_a_match_is_live_by_the_ist_wall_clock(self) -> None:
        tournament = self.make("Live", 8, days=1)
        utils.build_pool(tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4])
        utils.build_pool(tournament, name="B", sequence_number=1, seeding=[5, 6, 7, 8])
        utils.start_tournament(tournament)
        now = datetime.datetime.now(datetime.UTC) + IST
        delta = datetime.timedelta
        names = ("live", "stats", "capped", "done", "no_team", "ytf", "overrun", "future")
        ordered = Match.objects.filter(tournament=tournament).order_by("id")
        matches = dict(zip(names, ordered, strict=False))
        times = {
            "live": now - delta(minutes=10),
            "stats": now + delta(minutes=5),
            "capped": now - delta(minutes=75 + 95),
            "done": now - delta(minutes=10),
            "no_team": now - delta(minutes=10),
            "ytf": now - delta(minutes=10),
            "overrun": now - delta(minutes=75 + 40),
            "future": now + delta(hours=3),
        }
        for name, match in matches.items():
            match.time = times[name]
            match.status = Match.Status.SCHEDULED
        matches["done"].status = Match.Status.COMPLETED
        matches["ytf"].status = Match.Status.YET_TO_FIX
        matches["no_team"].team_2 = None
        for match in matches.values():
            match.save()
        for name in ("stats", "capped"):
            MatchStats.objects.create(
                match=matches[name],
                tournament=tournament,
                initial_possession_id=matches[name].team_1_id or 0,
                current_possession_id=matches[name].team_1_id or 0,
            )
        expected = {
            "live": "LIVE",
            "stats": "LIVE",
            "capped": "Awaiting score",
            "done": "Final",
            "overrun": "Awaiting score",
            "future": "Scheduled",
        }
        chips = ("LIVE", "Awaiting score", "Final", "Scheduled")
        first_day = tournament.event.start_date
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/schedule")
        self.wait_for_text("Day 1", timeout=30)
        for name, match in matches.items():
            assert match.time is not None  # noqa: S101
            self.click(f'button:contains("Day {(match.time.date() - first_day).days + 1}")')
            self.wait_for_element(f'[id="{match.id}"]')
            text = self.get_text(f'[id="{match.id}"]')
            for chip in chips:
                self.assertEqual(chip in text, expected.get(name) == chip, (name, chip, text))

    def test_your_team_banner_clears_in_a_tournament_you_dont_play(self) -> None:
        mine = self.make("Banner Mine", 4)
        other = self.make("Banner Other", 4)
        user = User.objects.create(username="ban", first_name="Ban", last_name="Ner")
        player = create_player(user)
        team = mine.teams.first()
        assert team is not None  # noqa: S101 - make() adds four teams
        Registration.objects.create(event=mine.event, team=team, player=player)
        self.sign_in_as(user)

        self.open(f"{APP_URL}/tournament/{mine.event.slug}")
        self.wait_for_text("Matches and roster", timeout=30)
        self.assert_text(team.name)

        self.execute_script(
            f"window.history.pushState({{}}, '', '/tournament/{other.event.slug}');"
            "window.dispatchEvent(new PopStateEvent('popstate'));"
        )
        self.wait_for_text(other.event.title, timeout=30)
        self.assert_text_not_visible("Matches and roster")
        self.assert_text_not_visible(team.name)
