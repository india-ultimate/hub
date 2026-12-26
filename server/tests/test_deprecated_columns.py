"""Release one of #655: the deprecated fields leave Django, their columns stay.

Django sends nothing for a column it no longer knows, so every row inserted
from now on must still be valid without one. Release two drops the columns.
"""

import datetime
import importlib

from django.core.management import call_command
from django.db import connection
from django.test import TestCase

from server.core.models import Player, User
from server.season.models import Season
from server.subscription.models import Subscription
from server.ticket.models import Ticket

from .test_subscription_model import make_player

GONE = {
    Player: ("sponsored",),
    Subscription: ("subscription_number", "is_annual"),
    Ticket: ("assigned_to",),
    Season: (
        "annual_subscription_amount",
        "sponsored_annual_subscription_amount",
        "supporter_annual_subscription_amount",
    ),
}


def columns(table: str) -> set[str]:
    with connection.cursor() as cursor:
        return {c.name for c in connection.introspection.get_table_description(cursor, table)}


def row(table: str, pk: int, *names: str) -> tuple[object, ...]:
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT {', '.join(names)} FROM {table} WHERE id = %s", [pk])  # noqa: S608
        return tuple(cursor.fetchone())


class TestOnlyTheStateChanges(TestCase):
    def test_no_model_knows_the_fields(self) -> None:
        for model, names in GONE.items():
            known = {f.name for f in model._meta.get_fields()}
            self.assertEqual(set(), known & set(names), model.__name__)

    def test_the_columns_stay_for_release_two(self) -> None:
        self.assertIn("sponsored", columns("server_player"))
        self.assertLessEqual({"subscription_number", "is_annual"}, columns("server_subscription"))
        self.assertIn("assigned_to_id", columns("server_ticket"))
        self.assertLessEqual(set(GONE[Season]), columns("server_season"))


class TestInsertsWithoutTheColumns(TestCase):
    def test_new_seasons_players_subscriptions_and_tickets_save(self) -> None:
        season = Season.objects.create(
            name="Season 2040-2041",
            start_date=datetime.date(2040, 8, 1),
            end_date=datetime.date(2041, 7, 31),
        )
        first, second = make_player("a@example.com"), make_player("b@example.com")
        # Two rows with no number: NULLs never collide on the unique column.
        for player in (first, second):
            Subscription.objects.create(
                player=player, season=season, start_date=season.start_date, end_date=season.end_date
            )
        ticket = Ticket.objects.create(title="Help", description="Please", created_by=first.user)

        self.assertEqual((0, 0, 0), row("server_season", season.pk, *GONE[Season]))
        self.assertFalse(row("server_player", first.pk, "sponsored")[0])
        self.assertEqual((None,), row("server_ticket", ticket.pk, "assigned_to_id"))


class TestDeletingAnOldAssignee(TestCase):
    def test_a_user_an_old_ticket_was_assigned_to_can_be_deleted(self) -> None:
        migration = importlib.import_module("server.migrations.0220_forget_deprecated_fields")
        creator = User.objects.create(username="creator@example.com")
        assignee = User.objects.create(username="assignee@example.com")
        ticket = Ticket.objects.create(title="Old", description="x", created_by=creator)
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE server_ticket SET assigned_to_id = %s WHERE id = %s",
                [assignee.pk, ticket.pk],
            )
            cursor.execute(migration.FORGET_ASSIGNED_TO)

        assignee.delete()

        # The constraint is deferred: this is where a dangling id would fail.
        connection.check_constraints()
        self.assertTrue(Ticket.objects.filter(pk=ticket.pk).exists())


class TestTheSampleFixture(TestCase):
    def test_it_still_loads(self) -> None:
        call_command("loaddata", "server/fixtures/sample_data.json", verbosity=0)
        self.assertTrue(Season.objects.filter(name="Season 2024-2025").exists())
