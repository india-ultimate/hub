"""The safety net: a write to a watched table that no hook covered makes every page stale."""

from collections.abc import Callable
from typing import Any
from unittest.mock import patch

from django.db import IntegrityError, connection, transaction
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext

from server.cache import net, store
from server.core.models import OTPAttempt
from server.tests.base import create_event, not_none
from server.tests.test_cache_store import LOCMEM, CacheTestCase
from server.tournament.models import Match, MatchEvent, Tournament


class TestWrittenTable(CacheTestCase):
    def test_written_table_parses_dialects(self) -> None:
        cases = {
            'UPDATE "server_tournament" SET': "server_tournament",
            "INSERT INTO `server_match` (": "server_match",
            'DELETE FROM "public"."server_pool" WHERE': "server_pool",
            "  insert into [dbo].[Server_Team] (": "server_team",
            'INSERT OR IGNORE INTO "server_match" (': "server_match",
            "REPLACE INTO server_match (": "server_match",
            "SELECT 1": None,
            'SELECT * FROM "server_match" FOR UPDATE': None,
            'SAVEPOINT "s1"': None,
            "WITH x AS (SELECT 1) SELECT * FROM server_team FOR UPDATE": None,
            'WITH x AS (SELECT 1) UPDATE "server_team" SET': "server_team",
            "WITH x AS (SELECT 1) INSERT INTO server_team (a) SELECT 1": "server_team",
            "WITH\nx AS (SELECT 1) UPDATE server_team SET a = 1": "server_team",
            "with\tx AS (SELECT 1) DELETE FROM server_team": "server_team",
        }
        for sql, table in cases.items():
            with self.subTest(sql=sql):
                self.assertEqual(table, net.written_table(sql))

    def test_written_table_recognises_what_the_orm_emits(self) -> None:
        postgres = [
            'INSERT INTO "server_match" ("a") VALUES (%s) RETURNING "server_match"."id"',
            'UPDATE "server_match" SET "a" = %s WHERE "server_match"."id" = %s',
            'DELETE FROM "server_match" WHERE "server_match"."id" IN (%s)',
            '\n  UPDATE "server_match" SET "a" = %s',
        ]
        for sql in postgres:
            with self.subTest(sql=sql):
                self.assertEqual("server_match", net.written_table(sql))
        with CaptureQueriesContext(connection) as queries:
            match = Match.objects.get(pk=self.match.pk)
            match.save()
            Match.objects.filter(pk=match.pk).update(status=match.status)
            Tournament.objects.create(event=create_event("Written"))
        written = {net.written_table(q["sql"]) for q in queries.captured_queries}
        self.assertTrue({"server_match", "server_tournament"} <= written)


class TestNet(CacheTestCase):
    def bumps(self) -> float:
        return sum(
            s.value
            for m in store.EPOCH_BUMPS.collect()
            for s in m.samples
            if s.name.endswith("_total")
        )

    def count(self, fn: Callable[[], Any]) -> float:
        before = self.bumps()
        with self.captureOnCommitCallbacks(execute=True):
            fn()
        return self.bumps() - before

    def assert_epoch_bumped(self, fn: Callable[[], Any]) -> None:
        self.assertEqual(1, self.count(fn))

    def assert_not_bumped(self, fn: Callable[[], Any]) -> None:
        self.assertEqual(0, self.count(fn))

    def warm(self, name: str) -> str:
        url = self.pages[name]
        self.client.get(url)
        self.assertEqual(0, self.get_counting(url)[1])
        return url

    def test_queryset_update_bumps_the_epoch(self) -> None:
        url = self.warm("query id")
        self.assert_epoch_bumped(
            lambda: Tournament.objects.filter(pk=self.tournament.pk).update(
                status=Tournament.Status.LIVE
            )
        )
        self.assertGreater(self.get_counting(url)[1], 0)

    def test_bulk_create_bumps_the_epoch(self) -> None:
        stats = self.match.stats
        events = [
            MatchEvent(stats=stats, team=self.team_1, started_on="OF", type="SC") for _ in range(3)
        ]
        self.assert_epoch_bumped(lambda: MatchEvent.objects.bulk_create(events))

    def test_save_is_precise_not_epoch(self) -> None:
        url = self.warm("id")
        self.assert_not_bumped(self.tournament.save)
        self.assertGreater(self.get_counting(url)[1], 0)

    def test_queryset_delete_is_covered(self) -> None:
        url = self.warm("id")
        self.assert_not_bumped(lambda: Match.objects.filter(pk=self.match.pk).delete())
        self.assertGreater(self.get_counting(url)[1], 0)

    def test_set_null_onto_a_watched_table_bumps(self) -> None:
        mvp = not_none(not_none(self.match.spirit_score_team_1).mvp_v2)
        before = self.bumps()
        with self.captureOnCommitCallbacks(execute=True):
            mvp.delete()
        self.assertGreater(self.bumps(), before)

    def test_unwatched_table_is_ignored(self) -> None:
        self.assert_not_bumped(
            lambda: OTPAttempt.objects.create(kind="send", email="a@b.c", ip="1.1.1.1")
        )

    def test_rolled_back_write_bumps_nothing_then_next_bumps_once(self) -> None:
        def rolled_back() -> None:
            with self.assertRaises(IntegrityError), transaction.atomic():
                Tournament.objects.filter(pk=self.tournament.pk).update(
                    status=Tournament.Status.LIVE
                )
                raise IntegrityError

        self.assert_not_bumped(rolled_back)
        self.assert_epoch_bumped(
            lambda: Tournament.objects.filter(pk=self.tournament.pk).update(
                status=Tournament.Status.LIVE
            )
        )

    def test_rolled_back_savepoint_inside_a_committed_transaction(self) -> None:
        def run() -> None:
            with transaction.atomic():
                with self.assertRaises(IntegrityError), transaction.atomic():
                    Tournament.objects.filter(pk=self.tournament.pk).update(rules="a")
                    raise IntegrityError
                Tournament.objects.filter(pk=self.tournament.pk).update(rules="b")

        self.assert_epoch_bumped(run)

    def test_many_writes_in_a_transaction_bump_once(self) -> None:
        def run() -> None:
            with transaction.atomic():
                for name in "abc":
                    Tournament.objects.filter(pk=self.tournament.pk).update(rules=name)

        self.assert_epoch_bumped(run)

    def test_covered_context_suppresses_the_epoch(self) -> None:
        def run() -> None:
            with net.covered(Tournament):
                Tournament.objects.filter(pk=self.tournament.pk).update(
                    status=Tournament.Status.LIVE
                )

        self.assert_not_bumped(run)
        self.assert_epoch_bumped(
            lambda: Tournament.objects.filter(pk=self.tournament.pk).update(rules="x")
        )

    def test_install_is_idempotent(self) -> None:
        net.install()
        net.install()
        self.assertEqual(1, connection.execute_wrappers.count(net._wrapper))
        self.assert_epoch_bumped(
            lambda: Tournament.objects.filter(pk=self.tournament.pk).update(rules="y")
        )

    def test_failed_save_does_not_leave_its_cover_open(self) -> None:
        def run() -> None:
            with self.assertRaises(IntegrityError), transaction.atomic():
                Tournament.objects.create(event=self.tournament.event)
            Tournament.objects.filter(pk=self.tournament.pk).update(rules="z")

        self.assert_epoch_bumped(run)

    def test_a_raw_save_bumps_the_epoch(self) -> None:
        tournament = Tournament.objects.get(pk=self.tournament.pk)
        self.assert_epoch_bumped(lambda: tournament.save_base(raw=True))

    def test_forget_covers_closes_an_abandoned_cover(self) -> None:
        net.on_pre(Tournament)
        net.forget_covers()
        self.assert_epoch_bumped(
            lambda: Tournament.objects.filter(pk=self.tournament.pk).update(rules="w")
        )


class TestNetAutocommit(TransactionTestCase):
    def test_bare_update_bumps_once_after_the_row_changes(self) -> None:
        tournament = Tournament.objects.create(event=create_event("net-auto"))
        seen: list[Any] = []

        def spy(table: str) -> None:
            seen.append(Tournament.objects.get(pk=tournament.pk).rules)

        with patch.object(store, "bump_epoch", spy):
            Tournament.objects.filter(pk=tournament.pk).update(rules="after")
        self.assertEqual(["after"], seen)

    def test_bare_update_bumps_exactly_once(self) -> None:
        tournament = Tournament.objects.create(event=create_event("net-once"))
        counter = store.EPOCH_BUMPS.labels(table="server_tournament")
        before = counter._value.get()
        with override_settings(CACHES=LOCMEM):
            Tournament.objects.filter(pk=tournament.pk).update(rules="once")
        self.assertEqual(1, counter._value.get() - before)
