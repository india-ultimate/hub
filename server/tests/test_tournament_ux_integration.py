"""The public standings and schedule label what they show."""

import datetime
from contextlib import ExitStack

import pytest
from django.test import Client
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament import utils
from server.tournament.models import Match, SwissRound, Tournament, TournamentField
from server.utils import today

IST = datetime.timedelta(hours=5, minutes=30)


@pytest.mark.django_db(transaction=True)
class TestTournamentUxIntegration(BaseCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def make(self, title: str, count: int) -> Tournament:
        day = today()
        event = open_event(title=title, type="OPN", start_date=day, end_date=day)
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
            assert response.status_code == 200  # noqa: PLR2004

    def test_a_finished_swiss_names_its_tiebreaks_last_round_and_bye(self) -> None:
        tournament = self.make("Swiss", 5)
        utils.build_swiss_round(
            tournament, name="B", sequence_number=1, seeding=[1, 2, 3, 4, 5], num_rounds=2
        )
        self.schedule(tournament, datetime.datetime(2030, 1, 1, 9, tzinfo=datetime.UTC))
        utils.start_tournament(tournament)
        api = Client()
        api.force_login(User.objects.create_user("s@example.com", "s@example.com", "pw", is_staff=True))
        for round_number in (1, 2):
            self.score(
                api,
                list(
                    Match.objects.filter(
                        tournament=tournament, sequence_number=round_number, team_1__isnull=False
                    ).order_by("id")
                ),
            )
        assert SwissRound.objects.get().current_round == 2  # noqa: PLR2004
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/standings")
        self.click('button:contains("Swiss")')
        self.assert_text("R2 · Final")
        self.assert_text_not_visible("(Current)")
        self.assertEqual(len(self.find_elements('button:contains("R2")')), 1)
        self.assertIn("goals scored", self.get_text('[data-testid="swiss-note"]'))
        self.assert_text("BYE")
        self.assert_text_not_visible("15 - 0")

    def test_brackets_start_with_the_top_one(self) -> None:
        tournament = self.make("Brackets", 8)
        utils.build_pool(tournament, name="A", sequence_number=1, seeding=[1, 4, 5, 8])
        utils.build_pool(tournament, name="B", sequence_number=1, seeding=[2, 3, 6, 7])
        utils.build_bracket(tournament, name="5-8", sequence_number=1)
        utils.build_bracket(tournament, name="1-4", sequence_number=1)
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/standings")
        self.click('button:contains("Brackets")')
        self.assert_text("Bracket 1-4")
        self.assertEqual(self.get_text("ul.flex-column li:first-child"), "Bracket 1-4")
        self.click('button:contains("Pools")')
        self.assert_text("head-to-head goal difference")
        self.assertEqual(len(self.find_elements("[data-testid=pool-note]")), 2)

    def test_a_match_is_live_by_the_ist_wall_clock(self) -> None:
        tournament = self.make("Live", 4)
        utils.build_pool(tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4])
        utils.start_tournament(tournament)
        now = datetime.datetime.now(datetime.UTC) + IST
        live, later, earlier = list(Match.objects.filter(tournament=tournament).order_by("id")[:3])
        live.time = now - datetime.timedelta(minutes=10)
        later.time = now + datetime.timedelta(hours=3)
        earlier.time = now - datetime.timedelta(hours=3)
        for match in (live, later, earlier):
            match.status = Match.Status.SCHEDULED
            match.save()
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/schedule")
        self.wait_for_text("LIVE")
        self.assertEqual(len(self.find_elements("span.live-red")), 1)
