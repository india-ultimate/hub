"""#655: the deprecated fields left Django in release one, and release two
drops their columns."""

import datetime
import importlib

from django.core.management import call_command
from django.db import connection, migrations
from django.db.migrations.loader import MigrationLoader
from django.test import TestCase

from server.core.models import Player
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


class TestTheFieldsAreGone(TestCase):
    def test_no_model_knows_the_fields(self) -> None:
        for model, names in GONE.items():
            known = {f.name for f in model._meta.get_fields()}
            self.assertEqual(set(), known & set(names), model.__name__)

    def test_the_columns_are_gone(self) -> None:
        tables = {"server_player": {"sponsored"}, "server_ticket": {"assigned_to_id"}}
        tables["server_subscription"] = {"subscription_number", "is_annual"}
        tables["server_season"] = set(GONE[Season])
        for table, names in tables.items():
            self.assertEqual(set(), columns(table) & names, table)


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

        self.assertEqual(2, Subscription.objects.filter(season=season).count())
        self.assertTrue(Ticket.objects.filter(pk=ticket.pk).exists())


class TestTheSampleFixture(TestCase):
    def test_it_still_loads(self) -> None:
        call_command("loaddata", "server/fixtures/sample_data.json", verbosity=0)
        self.assertTrue(Season.objects.filter(name="Season 2024-2025").exists())


class TestRollingBack(TestCase):
    def test_the_dropped_fields_come_back_as_0224_left_them(self) -> None:
        # Rolling back re-adds each column from these: without 0224's database
        # defaults, release one's inserts would leave them out and fail.
        load = importlib.import_module
        dropping = load("server.migrations.0229_drop_deprecated_columns")
        forgetting = load("server.migrations.0224_forget_deprecated_fields")
        state = MigrationLoader(connection).project_state(("server", "0223_team_slug_redirect"))
        last = {(m, n): f.fields[n] for (_, m), f in state.models.items() for n in f.fields}
        for op in forgetting.Migration.operations:
            if isinstance(op, migrations.AlterField):
                last[op.model_name, op.name] = op.field
        for model, name, field in dropping.FIELDS:
            self.assertEqual(last[model, name].deconstruct()[1:], field.deconstruct()[1:], name)
