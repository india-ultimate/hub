import csv
import datetime
import tempfile
from io import StringIO
from pathlib import Path
from typing import Any
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.timezone import now

from server.accreditation.models import Accreditation
from server.core.models import Guardianship, Player, Team, Vaccination
from server.duplicates.players.models import EmailAlias
from server.season.models import Season
from server.series.models import Series, SeriesRegistration
from server.servicerequests.models import (
    ServiceRequest,
    ServiceRequestStatus,
    ServiceRequestType,
)
from server.subscription import catalog
from server.subscription.models import SponsorshipGrant, Subscription
from server.task.models import Task
from server.tests.base import create_event
from server.tournament.models import (
    Event,
    Match,
    MatchEvent,
    MatchStats,
    Registration,
    SpiritScore,
    Tournament,
)
from server.transaction.models import (
    ManualTransaction,
    RazorpayRefund,
    RazorpayTransaction,
    RazorpayTransactionPlayer,
)

from .test_subscription_migration import make_transaction
from .test_subscription_model import make_player

User = get_user_model()


class TestInvalidateSubscriptions(TestCase):
    def test_invalidate_subscriptions(self) -> None:
        start_date = "2001-01-01"
        end_date = "2001-12-31"
        season = Season.objects.get(name="Season 2023-2024")
        for i in range(10):
            user = User.objects.create(username=f"user-{i}")
            player = Player.objects.create(
                user=user, date_of_birth=start_date, sponsored=i % 2 == 0
            )
            Subscription.objects.create(
                player=player,
                season=season,
                start_date=start_date,
                end_date=end_date,
                is_active=True,
                waiver_signed_by=user,
                waiver_signed_at=now(),
                waiver_valid=True,
                coc_agreed=True,
                coc_agreed_by=user,
            )
        call_command("invalidate_subscriptions")
        for subscription in Subscription.objects.filter():
            self.assertFalse(subscription.is_active)
            self.assertFalse(subscription.waiver_valid)
            self.assertFalse(subscription.coc_agreed)
            self.assertIsNotNone(subscription.coc_agreed_by)
            self.assertIsNotNone(subscription.waiver_signed_at)
            self.assertIsNotNone(subscription.waiver_signed_by)


class MergeUsersCommandTestCase(TestCase):
    def setUp(self) -> None:
        # Create test users and data. Named alike: two nameless accounts are
        # refused as no evidence of being one person, admin or not.
        self.user1 = User.objects.create(
            username="user1@example.com",
            email="user1@example.com",
            phone="1234567890",
            first_name="Rahul",
            last_name="Sharma",
        )
        self.user2 = User.objects.create(
            username="user2@example.com",
            email="user2@example.com",
            phone="9876543210",
            first_name="Rahul",
            last_name="Sharma",
        )
        self.player1 = Player.objects.create(
            user=self.user1, date_of_birth=datetime.date(2000, 1, 1), ultimate_central_id=None
        )
        self.player2 = Player.objects.create(
            user=self.user2, date_of_birth=datetime.date(1995, 5, 5), ultimate_central_id=100
        )
        season = Season.objects.get(name="Season 2023-2024")
        self.subscription1 = Subscription.objects.create(
            player=self.player1,
            season=season,
            start_date=datetime.date(2023, 1, 1),
            end_date=datetime.date(2023, 12, 31),
            is_active=False,
            waiver_valid=False,
            waiver_signed_by=self.user1,
            waiver_signed_at=now(),
        )
        self.subscription2 = Subscription.objects.create(
            player=self.player2,
            season=season,
            start_date=datetime.date(2023, 1, 1),
            end_date=datetime.date(2023, 12, 31),
            is_active=True,
            waiver_valid=True,
            waiver_signed_by=self.user2,
            waiver_signed_at=now(),
        )
        self.guardianship = Guardianship.objects.create(
            user=self.user2, player=self.player2, relation="FA"
        )

        transaction = ManualTransaction.objects.create(user=self.user2, amount=10000)
        transaction.players.add(self.player2)

        Accreditation.objects.create(
            player=self.player2,
            is_valid=False,
            date="2023-01-01",
            level=Accreditation.AccreditationLevel.STANDARD,
            certificate="foo.pdf",
        )
        Vaccination.objects.create(
            player=self.player2,
            is_vaccinated=True,
            name=Vaccination.VaccinationName.COVAXIN,
            certificate="foo.pdf",
        )

    def test_merge_users(self) -> None:
        usernames = ["user1@example.com", "user2@example.com"]

        # Call the command
        call_command("merge_accounts", *usernames, apply=True)

        # Check the database state after the merge
        user = User.objects.get()

        self.assertEqual(user.email, user.email)
        self.assertEqual(user.username, usernames[0])

        player = Player.objects.get(user=user)

        # Subscription data should be merged correctly
        subscription = Subscription.objects.get(player=player)
        self.assertTrue(subscription.is_active)
        self.assertTrue(subscription.waiver_valid)

        # Guardianship should be transferred
        self.assertEqual(player.guardianship.player, player)
        self.assertEqual(player.guardianship.id, self.guardianship.id)

        # Transactions are transferred
        transaction = ManualTransaction.objects.get(user=user)
        self.assertEqual(player, transaction.players.first())

        # UC id copied
        self.assertEqual(player.ultimate_central_id, self.player2.ultimate_central_id)

        # Accreditation copied
        Accreditation.objects.get(player=player)

        # Accreditation copied
        Vaccination.objects.get(player=player)

    def tearDown(self) -> None:
        # Clean up test data
        User.objects.all().delete()
        Player.objects.all().delete()
        Subscription.objects.all().delete()
        Guardianship.objects.all().delete()


class TestImportPlayers(TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.fixtures_dir = Path(__file__).parent.joinpath("fixtures")
        self.fixture = self.fixtures_dir / "import-players.csv"
        self.cert_dir = self.fixtures_dir / "certificates"
        self.cert_dir.mkdir(exist_ok=True)
        self.cert_names = ["std.pdf", "std-2.pdf", "adv.pdf"]  # 'adv-2.pdf not created
        for name in self.cert_names:
            path = self.cert_dir / name
            with path.open("w"):
                pass

    def test_import_players(self) -> None:
        call_command("import_players", self.fixture, "--date-format", "%d-%m-%Y")

        n_players = 4
        self.assertEqual(n_players, User.objects.count())
        self.assertEqual(n_players, Player.objects.count())
        self.assertEqual(0, Guardianship.objects.count())
        self.assertEqual(n_players - 1, Accreditation.objects.count())

    def test_importing_again_moves_the_expiry_with_the_date(self) -> None:
        call_command("import_players", self.fixture, "--date-format", "%d-%m-%Y")
        shiv = Accreditation.objects.filter(player__user__email="ultimate+shiv@gmail.com")
        shiv.update(expiry_date=datetime.date(2000, 1, 1))
        call_command("import_players", self.fixture, "--date-format", "%d-%m-%Y")
        self.assertEqual(datetime.date(2025, 5, 22), shiv.get().expiry_date)

    def tearDown(self) -> None:
        for name in self.cert_names:
            path = self.cert_dir / name
            path.unlink(missing_ok=True)
        self.cert_dir.rmdir()


class TestImportingAnAbsorbedAddress(TestCase):
    """A row whose address a merge absorbed belongs to the account that
    absorbed it: no new account, and that account keeps its own address."""

    HEADER = (
        "first_name,last_name,email,uc.email,phone,date_of_birth,gender,other_gender,city,"
        "state_ut,not_in_india,occupation,educational_institution,guardian.first_name,"
        "guardian.last_name,guardian.email,guardian.phone,guardian.relation"
    )

    def setUp(self) -> None:
        self.owner = get_user_model().objects.create(
            username="owner@x.com", email="owner@x.com", first_name="Old", last_name="Owner"
        )
        EmailAlias.objects.create(email="gone@x.com", user=self.owner)

    def run_import(self, row: str) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "players.csv"
            path.write_text(f"{self.HEADER}\n{row}\n")
            call_command("import_players", path, "--date-format", "%d-%m-%Y", stdout=StringIO())

    def test_a_player_row_lands_on_the_account(self) -> None:
        users = get_user_model().objects.count()
        self.run_import("Old,Owner,gone@x.com,,+91999,01-01-2001,Male,,Pune,,N,,,,,,,")
        self.assertEqual(get_user_model().objects.count(), users)
        self.assertEqual(Player.objects.get().user, self.owner)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.email, "owner@x.com")

    def test_a_guardian_row_lands_on_the_account(self) -> None:
        minor = (now() - datetime.timedelta(days=15 * 365)).strftime("%d-%m-%Y")
        self.run_import(
            f"Kid,Owner,kid@x.com,,,{minor},Male,,Pune,,N,,,Old,Owner,gone@x.com,+91999,Mother"
        )
        self.assertEqual(Guardianship.objects.get().user, self.owner)
        self.assertEqual(get_user_model().objects.count(), 2)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.email, "owner@x.com")


class TestActivateSubscriptions(TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.fixtures_dir = Path(__file__).parent.joinpath("fixtures")
        self.fixture = self.fixtures_dir / "import-players.csv"
        # The seeded current season, not one of this test's own: subscriptions
        # now need a plan, and only the seeded seasons have a catalog.
        self.season = Season.current()
        assert self.season is not None  # noqa: S101 - seeded

    def test_import_players(self) -> None:
        call_command("import_players", self.fixture, "--date-format", "%d-%m-%Y")
        call_command("activate_subscriptions", self.fixture)

        n_players = 4
        self.assertEqual(n_players, User.objects.count())
        self.assertEqual(n_players, Player.objects.count())
        self.assertEqual(n_players, Subscription.objects.count())

    def test_activation_counts_the_code_of_conduct_agreed_offline(self) -> None:
        call_command("import_players", self.fixture, "--date-format", "%d-%m-%Y")
        call_command("activate_subscriptions", self.fixture)
        for sub in Subscription.objects.all():
            self.assertTrue(sub.coc_agreed)
            self.assertIsNotNone(sub.coc_agreed_at)
            self.assertIsNone(sub.coc_agreed_by)  # nobody agreed on the Hub

    def test_activating_again_keeps_an_agreement_made_on_the_hub(self) -> None:
        call_command("import_players", self.fixture, "--date-format", "%d-%m-%Y")
        call_command("activate_subscriptions", self.fixture)
        sub = Subscription.objects.select_related("player__user").first()
        assert sub is not None  # noqa: S101
        agreed_at = datetime.datetime(2026, 8, 2, tzinfo=datetime.UTC)
        Subscription.objects.filter(pk=sub.pk).update(
            coc_agreed_by=sub.player.user, coc_agreed_at=agreed_at
        )
        call_command("activate_subscriptions", self.fixture)
        sub.refresh_from_db()
        self.assertEqual(agreed_at, sub.coc_agreed_at)
        self.assertEqual(sub.player.user, sub.coc_agreed_by)

    def test_activating_a_member_keeps_the_plan_they_paid_for(self) -> None:
        call_command("import_players", self.fixture, "--date-format", "%d-%m-%Y")
        player = Player.objects.get(user__username="loka@gmail.com")
        season = Season.current()
        assert season is not None  # noqa: S101 - seeded
        discounted = catalog.plan_for(season, catalog.DISCOUNTED)
        Subscription.objects.create(
            player=player,
            season=season,
            plan=discounted,
            amount_paid=30000,
            start_date=season.start_date,
            end_date=season.end_date,
            is_active=True,
        )

        call_command("activate_subscriptions", self.fixture)

        sub = Subscription.objects.get(player=player)
        self.assertEqual(discounted, sub.plan)
        self.assertEqual(30000, sub.amount_paid)
        self.assertTrue(sub.waiver_valid)

    def test_activating_a_refunded_member_starts_them_afresh(self) -> None:
        call_command("import_players", self.fixture, "--date-format", "%d-%m-%Y")
        player = Player.objects.get(user__username="loka@gmail.com")
        season = Season.current()
        assert season is not None  # noqa: S101 - seeded
        Subscription.objects.create(
            player=player,
            season=season,
            plan=catalog.plan_for(season, catalog.PATRON),
            amount_paid=150000,
            refunded_at=now(),
            start_date=season.start_date,
            end_date=season.end_date,
        )

        call_command("activate_subscriptions", self.fixture)

        sub = Subscription.objects.get(player=player)
        self.assertEqual(catalog.plan_for(season, catalog.REGULAR), sub.plan)
        self.assertIsNone(sub.refunded_at)
        self.assertIsNone(sub.amount_paid)
        self.assertTrue(sub.is_active)

    def test_activation_says_what_it_did_for_each_row(self) -> None:
        call_command("import_players", self.fixture, "--date-format", "%d-%m-%Y")
        call_command("activate_subscriptions", self.fixture)
        Subscription.objects.filter(player__user__username="loka@gmail.com").delete()
        Player.objects.get(user__username="loka@gmail.com").delete()
        out, err = StringIO(), StringIO()

        call_command("activate_subscriptions", self.fixture, stdout=out, stderr=err)

        self.assertIn(
            "Already a member, kept Regular Subscription: ultimate+shiv@gmail.com", out.getvalue()
        )
        self.assertIn("Player not found: loka@gmail.com", err.getvalue())
        Subscription.objects.filter(player__user__username="ultimate+shiv@gmail.com").delete()
        out = StringIO()
        call_command("activate_subscriptions", self.fixture, stdout=out, stderr=StringIO())
        self.assertIn("Activated: ultimate+shiv@gmail.com", out.getvalue())

    def test_the_upload_page_lists_who_went_through_beside_the_errors(self) -> None:
        call_command("import_players", self.fixture, "--date-format", "%d-%m-%Y")
        Player.objects.get(user__username="loka@gmail.com").delete()
        staff = get_user_model().objects.create(username="staff@x.com", is_staff=True)
        self.client.force_login(staff)

        with self.fixture.open("rb") as csv_file:
            response = self.client.post(
                reverse("admin:csv_imports"),
                {"action": "activate_subscriptions", "csv_file": csv_file},
            )

        shown = "\n".join(str(m) for m in get_messages(response.wsgi_request))
        self.assertIn("Player not found: loka@gmail.com", shown)
        self.assertIn("Activated: ultimate+shiv@gmail.com", shown)

    def tearDown(self) -> None:
        # Clean up test data. Subscriptions protect their season, so go
        # first; delete only the season this test created, not the ones
        # the catalog migration seeded (they protect their own plans).
        Subscription.objects.all().delete()


class TestAddToSeriesRoster(TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.fixtures_dir = Path(__file__).parent.joinpath("fixtures")
        self.fixture = self.fixtures_dir / "import-players.csv"
        ind_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30), name="IND")
        # The seeded current season, not one of this test's own: subscriptions
        # now need a plan, and only the seeded seasons have a catalog.
        self.season = Season.current()
        assert self.season is not None  # noqa: S101 - seeded
        self.series = Series.objects.create(
            name="NCS",
            start_date=f"{datetime.datetime.now(ind_tz).year}-08-01",
            end_date=f"{datetime.datetime.now(ind_tz).year}-12-30",
            type=Series.Type.MIXED,
            category=Series.Category.CLUB,
            series_roster_max_players=20,
            event_min_players_male=10,
            event_min_players_female=10,
            event_max_players_male=12,
            event_max_players_female=12,
        )
        self.team = Team.objects.create(name="Team A")

    def test_a_sheet_without_the_column_keeps_sponsorship(self) -> None:
        call_command("import_players", self.fixture, "--date-format", "%d-%m-%Y")
        Player.objects.all().update(sponsored=True)

        call_command("import_players", self.fixture, "--date-format", "%d-%m-%Y")

        self.assertFalse(Player.objects.filter(sponsored=False).exists())

    def test_add_to_series_roster(self) -> None:
        call_command("import_players", self.fixture, "--date-format", "%d-%m-%Y")
        call_command("activate_subscriptions", self.fixture)
        call_command(
            "add_to_series_roster",
            self.fixture,
            "--series-id",
            self.series.id,
            "--team-id",
            self.team.id,
        )

        n_players = 4
        self.assertEqual(n_players, User.objects.count())
        self.assertEqual(n_players, Player.objects.count())
        self.assertEqual(n_players, Subscription.objects.count())
        self.assertEqual(n_players, SeriesRegistration.objects.count())
        self.assertEqual(n_players, self.team.players.count())

    def tearDown(self) -> None:
        # Clean up test data. Subscriptions protect their season, so go
        # first; delete only the season this test created, not the ones
        # the catalog migration seeded (they protect their own plans).
        Subscription.objects.all().delete()
        Series.objects.all().delete()
        Team.objects.all().delete()
        SeriesRegistration.objects.all().delete()


class TestAddToEventRoster(TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.fixtures_dir = Path(__file__).parent.joinpath("fixtures")
        self.fixture = self.fixtures_dir / "import-players.csv"
        ind_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30), name="IND")
        # The seeded current season, not one of this test's own: subscriptions
        # now need a plan, and only the seeded seasons have a catalog.
        self.season = Season.current()
        assert self.season is not None  # noqa: S101 - seeded
        self.series = Series.objects.create(
            name="NCS",
            start_date=f"{datetime.datetime.now(ind_tz).year}-08-01",
            end_date=f"{datetime.datetime.now(ind_tz).year}-12-30",
            type=Series.Type.MIXED,
            category=Series.Category.CLUB,
            series_roster_max_players=20,
            event_min_players_male=10,
            event_min_players_female=10,
            event_max_players_male=12,
            event_max_players_female=12,
        )
        self.team = Team.objects.create(name="Team A")
        self.event = Event.objects.create(
            title="Event",
            start_date=f"{datetime.datetime.now(ind_tz).year}-08-01",
            end_date=f"{datetime.datetime.now(ind_tz).year}-12-30",
            team_registration_start_date=f"{datetime.datetime.now(ind_tz).year}-08-01",
            team_registration_end_date=f"{datetime.datetime.now(ind_tz).year}-08-01",
            player_registration_start_date=f"{datetime.datetime.now(ind_tz).year}-08-01",
            player_registration_end_date=f"{datetime.datetime.now(ind_tz).year}-08-01",
        )
        self.tournament = Tournament.objects.create(event=self.event)
        self.series.teams.add(self.team)
        self.tournament.teams.add(self.team)

    def test_add_to_event_roster(self) -> None:
        call_command("import_players", self.fixture, "--date-format", "%d-%m-%Y")
        call_command("activate_subscriptions", self.fixture)
        call_command(
            "add_to_series_roster",
            self.fixture,
            "--series-id",
            self.series.id,
            "--team-id",
            self.team.id,
        )
        call_command(
            "add_to_event_roster",
            self.fixture,
            "--event-id",
            self.event.id,
            "--team-id",
            self.team.id,
        )

        n_players = 4
        self.assertEqual(n_players, User.objects.count())
        self.assertEqual(n_players, Player.objects.count())
        self.assertEqual(n_players, Subscription.objects.count())
        self.assertEqual(n_players, SeriesRegistration.objects.count())
        self.assertEqual(n_players, Registration.objects.count())
        self.assertEqual(n_players, self.team.players.count())

    def tearDown(self) -> None:
        # Clean up test data. Subscriptions protect their season, so go
        # first; delete only the season this test created, not the ones
        # the catalog migration seeded (they protect their own plans).
        Subscription.objects.all().delete()
        Series.objects.all().delete()
        Team.objects.all().delete()
        SeriesRegistration.objects.all().delete()
        Registration.objects.all().delete()
        Event.objects.all().delete()
        Tournament.objects.all().delete()


class TestSampleData(TestCase):
    def test_import_sample_data(self) -> None:
        fixtures_dir = Path(__file__).parent.parent.joinpath("fixtures")
        fixture = fixtures_dir / "sample_data.json"
        call_command("loaddata", fixture)


class TestGenerateWrappedData(TestCase):
    def setUp(self) -> None:
        super().setUp()
        # Create user and player
        self.user = User.objects.create(
            username="testplayer@example.com",
            email="testplayer@example.com",
            first_name="Test",
            last_name="Player",
        )
        self.player = Player.objects.create(
            user=self.user,
            date_of_birth=datetime.date(1990, 1, 1),
            gender=Player.GenderTypes.MALE,
            match_up=Player.MatchupTypes.MALE,
            city="Test City",
        )

        # Create another player for teammate stats
        self.teammate_user = User.objects.create(
            username="teammate@example.com",
            email="teammate@example.com",
            first_name="Teammate",
            last_name="Player",
        )
        self.teammate = Player.objects.create(
            user=self.teammate_user,
            date_of_birth=datetime.date(1990, 1, 1),
            gender=Player.GenderTypes.MALE,
            match_up=Player.MatchupTypes.MALE,
            city="Test City",
        )

        # Create team
        self.team = Team.objects.create(name="Test Team")
        self.opponent_team = Team.objects.create(name="Opponent Team")

        # Create event and tournament for 2024
        self.event = Event.objects.create(
            title="Test Tournament 2024",
            start_date=datetime.date(2024, 6, 1),
            end_date=datetime.date(2024, 6, 3),
            team_registration_start_date=datetime.date(2024, 5, 1),
            team_registration_end_date=datetime.date(2024, 5, 15),
            player_registration_start_date=datetime.date(2024, 5, 16),
            player_registration_end_date=datetime.date(2024, 5, 30),
        )
        self.tournament = Tournament.objects.create(event=self.event)
        self.tournament.teams.add(self.team, self.opponent_team)

        # Create registration
        self.registration = Registration.objects.create(
            event=self.event,
            team=self.team,
            player=self.player,
        )

        # Create matches
        self.match1 = Match.objects.create(
            tournament=self.tournament,
            team_1=self.team,
            team_2=self.opponent_team,
            time=datetime.datetime(2024, 6, 1, 10, 0, 0, tzinfo=datetime.UTC),
            status=Match.Status.COMPLETED,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
            sequence_number=1,
        )
        self.match2 = Match.objects.create(
            tournament=self.tournament,
            team_1=self.team,
            team_2=self.opponent_team,
            time=datetime.datetime(2024, 6, 2, 10, 0, 0, tzinfo=datetime.UTC),
            status=Match.Status.COMPLETED,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
            sequence_number=2,
        )

        # Create MatchStats for matches
        self.match_stats1 = MatchStats.objects.create(
            match=self.match1,
            tournament=self.tournament,
            initial_possession=self.team,
            current_possession=self.team,
            status=MatchStats.Status.COMPLETED,
        )
        self.match_stats2 = MatchStats.objects.create(
            match=self.match2,
            tournament=self.tournament,
            initial_possession=self.team,
            current_possession=self.team,
            status=MatchStats.Status.COMPLETED,
        )

        # Create MatchEvents - scores, assists, blocks
        # Match 1: 2 scores, 1 assist, 1 block
        MatchEvent.objects.create(
            stats=self.match_stats1,
            team=self.team,
            type=MatchEvent.EventType.SCORE,
            scored_by=self.player,
            assisted_by=self.teammate,
            started_on=MatchEvent.Mode.OFFENSE,
        )
        MatchEvent.objects.create(
            stats=self.match_stats1,
            team=self.team,
            type=MatchEvent.EventType.SCORE,
            scored_by=self.player,
            assisted_by=None,
            started_on=MatchEvent.Mode.OFFENSE,
        )
        MatchEvent.objects.create(
            stats=self.match_stats1,
            team=self.team,
            type=MatchEvent.EventType.SCORE,
            scored_by=self.teammate,
            assisted_by=self.player,
            started_on=MatchEvent.Mode.OFFENSE,
        )
        MatchEvent.objects.create(
            stats=self.match_stats1,
            team=self.team,
            type=MatchEvent.EventType.BLOCK,
            block_by=self.player,
            started_on=MatchEvent.Mode.DEFENSE,
        )

        # Match 2: 1 score, 1 assist
        MatchEvent.objects.create(
            stats=self.match_stats2,
            team=self.team,
            type=MatchEvent.EventType.SCORE,
            scored_by=self.player,
            assisted_by=self.teammate,
            started_on=MatchEvent.Mode.OFFENSE,
        )
        MatchEvent.objects.create(
            stats=self.match_stats2,
            team=self.team,
            type=MatchEvent.EventType.SCORE,
            scored_by=self.teammate,
            assisted_by=self.player,
            started_on=MatchEvent.Mode.OFFENSE,
        )

        # Create SpiritScore with MVP
        spirit_score = SpiritScore.objects.create(
            rules=5,
            fouls=5,
            fair=5,
            positive=5,
            communication=5,
            total=25,
            mvp_v2=self.player,
        )
        self.match1.spirit_score_team_1 = spirit_score
        self.match1.save()

    def test_generate_wrapped_data_success(self) -> None:
        """Test that wrapped data is generated successfully for a player."""
        from server.wrapped.models import PlayerWrapped

        # Verify no wrapped data exists initially
        self.assertEqual(PlayerWrapped.objects.filter(player=self.player, year=2024).count(), 0)

        # Call the command
        call_command("generate_wrapped_data", "--years", "2024")

        # Verify wrapped data was created
        wrapped = PlayerWrapped.objects.get(player=self.player, year=2024)

        # Verify basic statistics
        self.assertEqual(wrapped.tournaments_played, 1)
        self.assertEqual(wrapped.total_games, 2)
        self.assertEqual(wrapped.total_scores, 3)  # 2 in match1, 1 in match2
        self.assertEqual(wrapped.total_assists, 2)  # 1 in match1, 1 in match2
        self.assertEqual(wrapped.total_blocks, 1)
        self.assertEqual(wrapped.match_mvps, 1)
        self.assertEqual(wrapped.match_msps, 0)

        # Verify streak (both matches had scores/assists, so streak should be 2)
        self.assertEqual(wrapped.continuous_streak_scored_or_assisted, 2)

        # Verify tournament bests
        self.assertIsNotNone(wrapped.most_scores_in_tournament)
        self.assertEqual(wrapped.most_scores_in_tournament["tournament_id"], self.tournament.id)
        self.assertEqual(wrapped.most_scores_in_tournament["count"], 3)

        self.assertIsNotNone(wrapped.most_assists_in_tournament)
        self.assertEqual(wrapped.most_assists_in_tournament["tournament_id"], self.tournament.id)
        self.assertEqual(wrapped.most_assists_in_tournament["count"], 2)

        self.assertIsNotNone(wrapped.most_blocks_in_tournament)
        self.assertEqual(wrapped.most_blocks_in_tournament["tournament_id"], self.tournament.id)
        self.assertEqual(wrapped.most_blocks_in_tournament["count"], 1)

        # Verify teams played for
        self.assertEqual(len(wrapped.teams_played_for), 1)
        self.assertEqual(wrapped.teams_played_for[0]["team_id"], self.team.id)
        self.assertEqual(wrapped.teams_played_for[0]["tournament_count"], 1)

        # Verify teammate statistics
        self.assertEqual(len(wrapped.top_teammates_i_assisted), 1)
        self.assertEqual(wrapped.top_teammates_i_assisted[0]["player_id"], self.teammate.id)
        self.assertEqual(wrapped.top_teammates_i_assisted[0]["count"], 2)

        self.assertEqual(len(wrapped.top_teammates_who_assisted_me), 1)
        self.assertEqual(wrapped.top_teammates_who_assisted_me[0]["player_id"], self.teammate.id)
        self.assertEqual(wrapped.top_teammates_who_assisted_me[0]["count"], 2)

    def tearDown(self) -> None:
        # Clean up test data
        from server.wrapped.models import PlayerWrapped

        MatchEvent.objects.all().delete()
        MatchStats.objects.all().delete()
        SpiritScore.objects.all().delete()
        Match.objects.all().delete()
        Registration.objects.all().delete()
        Tournament.objects.all().delete()
        Event.objects.all().delete()
        Team.objects.all().delete()
        PlayerWrapped.objects.all().delete()
        Player.objects.all().delete()
        User.objects.all().delete()


def no_season_today() -> Any:
    """Today falls in no season, so Season.current() is None."""
    return mock.patch("server.season.models.today", return_value=datetime.date(2019, 1, 1))


class TestSubscriptionCommandFailures(TestCase):
    """What each subscription command does when it cannot do its job."""

    def setUp(self) -> None:
        self.season = Season.objects.get(name="Season 2026-2027")
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def sheet(self, text: str) -> Path:
        path = Path(self.folder.name) / "sheet.csv"
        path.write_text(text)
        return path

    def run_command(self, *args: Any) -> tuple[str, str]:
        out, err = StringIO(), StringIO()
        call_command(*args, stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    def test_import_players_grants_sponsorship_for_the_current_season(self) -> None:
        sheet = self.sheet(
            f"{TestImportingAnAbsorbedAddress.HEADER},sponsored\n"
            "Spon,Sored,yes@x.com,,+91999,01-01-2001,Male,,Pune,,N,,,,,,,,Y\n"
            "Not,Sored,no@x.com,,+91998,01-01-2001,Male,,Pune,,N,,,,,,,,N\n"
        )
        self.run_command("import_players", sheet, "--date-format", "%d-%m-%Y")
        grant = SponsorshipGrant.objects.get()
        self.assertEqual((grant.player.user.email, grant.season), ("yes@x.com", self.season))
        self.assertEqual(grant.note, "Imported from a sheet")

    def test_import_players_reports_a_sponsored_row_with_no_season(self) -> None:
        sheet = self.sheet(
            f"{TestImportingAnAbsorbedAddress.HEADER},sponsored\n"
            "Spon,Sored,yes@x.com,,+91999,01-01-2001,Male,,Pune,,N,,,,,,,,Y\n"
        )
        with no_season_today():
            _, err = self.run_command("import_players", sheet, "--date-format", "%d-%m-%Y")
        self.assertIn("No current season: yes@x.com", err)
        self.assertTrue(Player.objects.filter(user__email="yes@x.com").exists())
        self.assertFalse(SponsorshipGrant.objects.exists())

    def test_activate_subscriptions_refuses_an_unknown_tier(self) -> None:
        make_player("member@x.com")
        sheet = self.sheet("email\nmember@x.com\n")
        _, err = self.run_command("activate_subscriptions", sheet, "--tier", "gold")
        self.assertIn(f"No 'gold' plan for {self.season.name}", err)
        self.assertFalse(Subscription.objects.exists())

    def test_add_to_event_roster_checks_subscription(self) -> None:
        make_player("member@x.com")
        team = Team.objects.create(name="Team A")
        event = Event.objects.create(
            title="Nationals",
            start_date="2026-11-01",
            end_date="2026-11-03",
            team_registration_start_date="2026-10-01",
            team_registration_end_date="2026-10-10",
            player_registration_start_date="2026-10-01",
            player_registration_end_date="2026-10-10",
            is_subscription_needed=True,
        )
        Tournament.objects.create(event=event).teams.add(team)
        sheet = self.sheet("email\nmember@x.com\n")

        _, err = self.run_command(
            "add_to_event_roster", sheet, "--event-id", event.id, "--team-id", team.id
        )

        self.assertIn("Subscription missing: member@x.com", err)
        self.assertFalse(Registration.objects.exists())

    def test_email_sponsorship_reset_needs_a_current_season(self) -> None:
        player = make_player("was-sponsored@x.com")
        player.sponsored = True
        player.save()
        with no_season_today():
            out, err = self.run_command("email_sponsorship_reset")
        self.assertIn("No current season.", err)
        self.assertEqual(out, "")
        self.assertFalse(Task.objects.exists())

    def test_sync_razorpay_transactions_refuses_a_bad_since(self) -> None:
        with self.assertRaisesMessage(CommandError, "YYYY-MM-DD"):
            call_command("sync_razorpay_transactions", "--since", "last week")

    def test_sync_razorpay_transactions_skips_refunds_it_cannot_use(self) -> None:
        player = make_player("payer@x.com")
        RazorpayTransaction.objects.create(
            order_id="order_known",
            payment_id="pay_known",
            amount=75000,
            currency="INR",
            user=player.user,
            status=RazorpayTransaction.TransactionStatusChoices.COMPLETED,
        )
        refunds = [
            # A dashboard refund that failed: no money moved, nothing to record.
            {"id": "rfnd_failed", "payment_id": "pay_known", "amount": 75000, "status": "failed"},
            # A refund of a payment the Hub never saw.
            {"id": "rfnd_other", "payment_id": "pay_other", "amount": 100, "status": "processed"},
        ]
        command = "server.management.commands.sync_razorpay_transactions"
        with mock.patch(f"{command}.get_transactions", return_value=[]), mock.patch(
            f"{command}.get_refunds", return_value=refunds
        ):
            out, _ = self.run_command("sync_razorpay_transactions")

        self.assertIn("Recorded 0 refunds.", out)
        self.assertFalse(RazorpayRefund.objects.exists())
        self.assertFalse(RazorpayTransactionPlayer.objects.filter(needs_review=True).exists())

    def test_sync_razorpay_transactions_survives_an_unknown_payment_status(self) -> None:
        player = make_player("payer@x.com")
        RazorpayTransaction.objects.create(
            order_id="order_authorized",
            payment_id="pay_authorized",
            amount=75000,
            currency="INR",
            user=player.user,
            status=RazorpayTransaction.TransactionStatusChoices.PENDING,
        )
        RazorpayTransaction.objects.create(
            order_id="order_refundable",
            payment_id="pay_refundable",
            amount=75000,
            currency="INR",
            user=player.user,
            status=RazorpayTransaction.TransactionStatusChoices.COMPLETED,
        )
        payments = [
            # Razorpay's own statuses for an uncaptured payment: neither is one
            # of the Hub's own TransactionStatusChoices.
            {"order_id": "order_authorized", "status": "authorized"},
            # A status the Hub has never heard of.
            {"order_id": "order_unknown", "status": "disputed"},
        ]
        refunds = [
            {
                "id": "rfnd_ok",
                "payment_id": "pay_refundable",
                "amount": 75000,
                "status": "processed",
            }
        ]
        command = "server.management.commands.sync_razorpay_transactions"
        with mock.patch(f"{command}.get_transactions", return_value=payments), mock.patch(
            f"{command}.get_refunds", return_value=refunds
        ):
            out, err = self.run_command("sync_razorpay_transactions")

        self.assertIn("disputed", err)
        self.assertIn("Recorded 1 refunds.", out)
        self.assertEqual(
            RazorpayTransaction.TransactionStatusChoices.PENDING,
            RazorpayTransaction.objects.get(order_id="order_authorized").status,
        )
        self.assertEqual(
            RazorpayTransaction.TransactionStatusChoices.REFUNDED,
            RazorpayTransaction.objects.get(order_id="order_refundable").status,
        )

    def test_sync_razorpay_transactions_stores_the_captured_payment_id(self) -> None:
        player = make_player("payer@x.com")
        RazorpayTransaction.objects.create(
            order_id="order_captured",
            amount=75000,
            currency="INR",
            user=player.user,
            status=RazorpayTransaction.TransactionStatusChoices.PENDING,
        )
        payments = [
            # A failed try and the capture that followed share one order.
            {"id": "pay_failed", "order_id": "order_captured", "status": "failed"},
            {"id": "pay_captured", "order_id": "order_captured", "status": "captured"},
        ]
        command = "server.management.commands.sync_razorpay_transactions"
        with mock.patch(f"{command}.get_transactions", return_value=payments), mock.patch(
            f"{command}.get_refunds", return_value=[]
        ), mock.patch(f"{command}.apply_transaction"):
            self.run_command("sync_razorpay_transactions")

        transaction = RazorpayTransaction.objects.get(order_id="order_captured")
        self.assertEqual(RazorpayTransaction.TransactionStatusChoices.COMPLETED, transaction.status)
        self.assertEqual("pay_captured", transaction.payment_id)


class TestSubscriptionMigrationReport(TestCase):
    def setUp(self) -> None:
        self.season = Season.objects.get(name="Season 2026-2027")

    def hold(self, player: Player) -> Subscription:
        return Subscription.objects.create(
            player=player,
            season=self.season,
            start_date=self.season.start_date,
            end_date=self.season.end_date,
        )

    def test_it_counts_what_the_migration_would_change(self) -> None:
        lost = make_player("lost@x.com")  # Paid, and the subscription was overwritten.
        unpaid = make_player("unpaid@x.com")  # Holds one, never paid for it.
        paid = make_player("paid@x.com")  # Paid, and holds it.
        make_transaction(order_id="o_lost", season=self.season, players=[lost], amount=75000)
        make_transaction(order_id="o_paid", season=self.season, players=[paid], amount=75000)
        # An order that was never paid recovers nothing.
        make_transaction(
            order_id="o_abandoned",
            season=self.season,
            players=[make_player("abandoned@x.com")],
            amount=75000,
            status="created",
        )
        unpaid_row = self.hold(unpaid)
        paid_row = self.hold(paid)
        for status in (ServiceRequestStatus.APPROVED, ServiceRequestStatus.PENDING):
            ServiceRequest.objects.create(
                user=unpaid.user,
                type=ServiceRequestType.REQUEST_SPONSORED_SUBSCRIPTION,
                message="please",
                status=status,
            )

        out = StringIO()
        call_command("subscription_migration_report", stdout=out)
        report = out.getvalue()

        self.assertIn("subscriptions:            2", report)
        self.assertIn("with no tier:         2", report)
        self.assertIn("recoverable history:  1", report)
        self.assertIn("no completed payment: 1", report)
        self.assertIn("approved sponsorships touched since 2026-27 began: 1", report)
        self.assertIn("Every row can be placed in a season.", report)
        self.assertIn(f"subscription {unpaid_row.pk}  player {unpaid.pk}", report)
        self.assertNotIn(f"subscription {paid_row.pk}  player {paid.pk}", report)


class TestTagEvents(TestCase):
    HEADER = ",".join(["id", "title", *Event.TAG_FIELDS])

    def setUp(self) -> None:
        self.event = create_event("Beach Nationals")
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def tag(self, *rows: str, dry_run: bool = False) -> str:
        path = Path(self.folder.name) / "tags.csv"
        path.write_text("\n".join([self.HEADER, *rows]) + "\n")
        return self.tag_file(path, dry_run=dry_run)

    def tag_file(self, path: Path, dry_run: bool = False) -> str:
        out = StringIO()
        call_command("tag_events", path, dry_run=dry_run, stdout=out)
        return out.getvalue()

    def row(self, **changes: str) -> str:
        values = {
            "id": str(self.event.id),
            "title": "Beach Nationals",
            "is_iu_sanctioned": "true",
            "age": "Open",
            "surface": "Beach",
            "level": "Club",
            "stage": "Nationals",
            "format": "5v5",
            "skill_division": "",
            "is_adaptive": "false",
            **changes,
        }
        return ",".join(values.values())

    def saved(self) -> tuple[Any, ...]:
        self.event.refresh_from_db()
        return tuple(getattr(self.event, field) for field in Event.TAG_FIELDS)

    def test_tags_the_events_in_the_sheet(self) -> None:
        out = self.tag(self.row())
        self.assertEqual(
            (True, "Open", "Beach", "Club", "Nationals", "5v5", None, False), self.saved()
        )
        self.assertIn("Tagged 1 event", out)
        self.assertIn("Tagged 0 events", self.tag(self.row()))

    def test_a_dry_run_saves_nothing(self) -> None:
        out = self.tag(self.row(), dry_run=True)
        self.assertIn("Would tag 1 event", out)
        self.event.refresh_from_db()
        self.assertIsNone(self.event.surface)

    def test_any_bad_row_saves_nothing(self) -> None:
        other = create_event("Grass Open")
        good = self.row(id=str(other.id), title="Grass Open", surface="Grass")
        for bad in (
            self.row(surface="Moon"),
            self.row(title="Someone Else"),
            self.row(id="999999"),
            self.row(is_adaptive=""),
        ):
            with self.subTest(bad=bad), self.assertRaises(CommandError):
                self.tag(good, bad)
            other.refresh_from_db()
            self.assertIsNone(other.surface)

    def test_the_reviewed_sheet_tags_every_event_in_it(self) -> None:
        sheet = Path(__file__).parents[1] / "tournament" / "data" / "event_tags.csv"
        with sheet.open(encoding="utf-8") as file:
            rows = list(csv.DictReader(file))
        self.event.delete()
        day = self.event.start_date
        dates = ["start_date", "end_date", "team_registration_start_date"]
        dates += ["team_registration_end_date", "player_registration_start_date"]
        dates += ["player_registration_end_date"]
        Event.objects.bulk_create(
            Event(id=int(row["id"]), title=row["title"], **dict.fromkeys(dates, day))
            for row in rows
        )
        self.assertIn(f"Tagged {len(rows)} events", self.tag_file(sheet))


class TestCleanTeamCities(TestCase):
    def setUp(self) -> None:
        rows = [("a", "bangalore", None)] * 2 + [("c", "karnataka", None), ("d", "pan india", "KA")]
        rows += [("e", "Pune, Mumbai", None), ("f", "Pune", None)]
        Team.objects.bulk_create(
            Team(
                name=f"T{i}", slug=f"t{i}", city=city, state_ut=state, ultimate_central_slug=f"t{i}"
            )
            for i, (_, city, state) in enumerate(rows)
        )

    def run_command(self, *args: str) -> str:
        out = StringIO()
        call_command("clean_team_cities", *args, stdout=out)
        return out.getvalue()

    def test_clean_team_cities_preview_writes_nothing(self) -> None:
        output = self.run_command()
        self.assertIn("bangalore → Bengaluru · 2\n", output)
        self.assertIn("karnataka → (no city), state KA · 1\n", output)
        self.assertIn("pan india → (no city) · 1\n", output)
        self.assertIn('Two cities, kept the first:\nt4: "Pune, Mumbai" → Pune\n', output)
        self.assertIn('t2: "karnataka" → (no city)\n', output)
        self.assertIn('t3: "pan india" → (no city)\n', output)
        self.assertTrue(output.endswith("5 teams would change\n"))
        self.assertEqual(2, Team.objects.filter(city="bangalore").count())

    def test_clean_team_cities_lists_unseparated_city_pairs(self) -> None:
        for i, city in enumerate(["Chennai", "Coimbatore", "Coimbatore Chennai", "Navi Mumbai"]):
            Team.objects.create(
                name=f"P{i}", slug=f"p{i}", city=city, ultimate_central_slug=f"p{i}"
            )
        output = self.run_command()
        self.assertIn('Maybe two cities, check by hand:\np2: "Coimbatore Chennai"\n', output)
        self.assertNotIn("Navi Mumbai", output)

    @override_settings(
        CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    )
    def test_clean_team_cities_apply_clears_cached_cities(self) -> None:
        cache.set("teams:cities", ["stale"], 300)
        self.run_command("--apply")
        self.assertIsNone(cache.get("teams:cities"))

    def test_clean_team_cities_apply_is_atomic(self) -> None:
        with mock.patch("server.management.commands.clean_team_cities.clean_team_city") as clean:
            clean.side_effect = [("Pune", None), RuntimeError("boom")] + [("Pune", None)] * 10
            with self.assertRaises(RuntimeError):
                self.run_command("--apply")
        self.assertEqual(2, Team.objects.filter(city="bangalore").count())

    def test_clean_team_cities_apply(self) -> None:
        before = Team.objects.get(slug="t0").name
        self.assertTrue(self.run_command("--apply").endswith("5 teams changed\n"))
        self.assertEqual(2, Team.objects.filter(city="Bengaluru").count())
        karnataka = Team.objects.get(slug="t2")
        self.assertEqual((None, "KA"), (karnataka.city, karnataka.state_ut))
        self.assertEqual(before, Team.objects.get(slug="t0").name)
        self.assertTrue(self.run_command().endswith("0 teams would change\n"))
