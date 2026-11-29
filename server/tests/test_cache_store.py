"""The page cache's Redis layer: bumps, fail-open and the pause."""

import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from typing import Any
from unittest.mock import patch

from django.core.cache import cache, caches
from django.core.signals import request_started
from django.db import DEFAULT_DB_ALIAS, connection, connections, transaction
from django.test import override_settings
from django.test.utils import CaptureQueriesContext

from server.cache import store
from server.core.models import Player
from server.tests.test_tournament_api_perf import TournamentApiTestCase
from server.tournament.models import MatchEvent, Registration

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


@override_settings(CACHES=LOCMEM)
class CacheTestCase(TournamentApiTestCase):
    """A fresh, working cache and one match, with a page of each scope."""

    def setUp(self) -> None:
        super().setUp()
        store.reset()
        cache.clear()
        request_started.connect(self.commit, weak=False)
        self.addCleanup(request_started.disconnect, self.commit)
        self.match = self.make_match()
        connection.run_on_commit.clear()  # The fixtures' bumps are not pages' business.
        slug = self.tournament.event.slug
        self.pages = {
            "all": "/api/tournaments/public",
            "id": f"/api/tournament/{self.tournament.id}/matches",
            "query id": f"/api/tournament?id={self.tournament.id}",
            "slug": f"/api/tournament/slug/{slug}/matches",
            "query slug": f"/api/tournament/pools?slug={slug}",
            "match": f"/api/match/{self.match.id}",
            "roster": f"/api/v2/tournament/{slug}/team/{self.team_1.slug}/roster",
        }

    @staticmethod
    def commit(using: str = DEFAULT_DB_ALIAS, **kwargs: Any) -> None:
        """Run what earlier writes queued, as their commit would: a page is read after it."""
        queued: Any = connections[using].run_on_commit
        due = [callback for _, callback, _ in queued]
        queued.clear()
        for callback in due:
            callback()

    @classmethod
    @contextmanager
    def captureOnCommitCallbacks(  # noqa: N802
        cls, *, using: str = DEFAULT_DB_ALIAS, execute: bool = False
    ) -> Iterator[list[Callable[[], None]]]:
        cls.commit(using)
        with super().captureOnCommitCallbacks(using=using, execute=execute) as callbacks:
            yield callbacks

    def get_counting(self, url: str) -> tuple[int, int]:
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(url)
        return response.status_code, len(queries.captured_queries)

    def page_keys(self) -> list[str]:
        return [k for k in cache._cache if "page:" in k]  # type: ignore[attr-defined]


class TestCacheStore(CacheTestCase):
    def test_one_bump_is_one_cache_call(self) -> None:
        calls: list[str] = []
        backend = type(caches["default"])
        names = ("get", "set", "add", "incr", "get_many", "set_many", "delete")
        patches = [
            patch.object(backend, n, autospec=True, side_effect=self.recorder(backend, n, calls))
            for n in names
        ]
        with ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            with self.captureOnCommitCallbacks(execute=True):
                store.bump("7")
        self.assertEqual(["set"], calls)
        self.assertEqual(1, len(self.version_keys()))

    def test_stamp_is_one_cache_call(self) -> None:
        calls: list[str] = []
        backend = type(caches["default"])
        names = ("get", "set", "add", "incr", "get_many", "set_many", "delete")
        patches = [
            patch.object(backend, n, autospec=True, side_effect=self.recorder(backend, n, calls))
            for n in names
        ]
        store.stamp("7")  # Seeds the epoch, once.
        with ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            self.assertIsNotNone(store.stamp("7"))
        self.assertEqual(["get_many"], calls)

    def test_epoch_bump_makes_every_page_miss(self) -> None:
        urls = [self.pages["id"], self.pages["all"]]
        for url in urls:
            self.client.get(url)
            self.assertEqual(0, self.get_counting(url)[1])
        with self.captureOnCommitCallbacks(execute=True):
            store.bump_epoch("x")
        for url in urls:
            self.assertGreater(self.get_counting(url)[1], 0)

    def test_epoch_bump_counts_its_table(self) -> None:
        counter = store.EPOCH_BUMPS.labels(table="x")
        before = counter._value.get()
        with self.captureOnCommitCallbacks(execute=True):
            store.bump_epoch("x")
        self.assertEqual(1, counter._value.get() - before)

    depth = [0]  # Shared, so a call that makes others (get_many) counts once.

    @staticmethod
    def recorder(backend: Any, name: str, calls: list[str]) -> Callable[..., Any]:
        real = getattr(backend, name)
        depth = TestCacheStore.depth

        def call(*args: Any, **kwargs: Any) -> Any:
            if depth[0] == 0:
                calls.append(name)
            depth[0] += 1
            try:
                return real(*args, **kwargs)
            finally:
                depth[0] -= 1

        return call

    def version_keys(self) -> list[str]:
        return [k for k in cache._cache if "tver:" in k]  # type: ignore[attr-defined]


class TestEpochSeed(CacheTestCase):
    def test_a_restarted_redis_never_repeats_a_stamp(self) -> None:
        before = store.stamp("7")
        self.assertEqual(before, store.stamp("7"))
        cache.clear()  # A Redis that lost its keys: every version is back at 0.
        self.assertNotEqual(before, store.stamp("7"))


class TestMissedBumpsHeal(CacheTestCase):
    def pause(self) -> None:
        store._state["down_until"] = time.monotonic() + 60

    def recover(self) -> None:
        store._state["down_until"] = 0.0

    def test_a_registration_saved_while_paused_shows_after_recovery(self) -> None:
        url = self.pages["roster"]
        self.client.get(url)
        self.assertEqual(0, self.count_queries(url))
        self.pause()
        with self.captureOnCommitCallbacks(execute=True):
            Registration.objects.create(
                event=self.event, team=self.team_1, player=self.make_player()
            )
        self.recover()
        self.assertGreater(self.count_queries(url), 0)

    def test_a_bump_whose_write_fails_shows_after_recovery(self) -> None:
        url = self.pages["id"]
        self.client.get(url)
        backend = type(caches["default"])
        with (
            patch.object(backend, "set", side_effect=ConnectionError),
            self.assertLogs("server.cache", "WARNING"),
            self.captureOnCommitCallbacks(execute=True),
        ):
            store.bump(str(self.tournament.id))
        self.recover()
        self.assertGreater(self.count_queries(url), 0)

    def test_a_lost_lookup_is_deleted_on_heal(self) -> None:
        key = store.tournament_slug_key("gone")
        cache.set(key, "1")
        self.pause()
        with self.captureOnCommitCallbacks(execute=True):
            store.forget_lookup(key)
        self.assertEqual("1", cache.get(key))
        self.recover()
        store.heal()
        self.assertIsNone(cache.get(key))

    def test_a_heal_that_fails_is_tried_again(self) -> None:
        self.pause()
        with self.captureOnCommitCallbacks(execute=True):
            store.bump_epoch("x")
        self.recover()
        backend = type(caches["default"])
        with (
            patch.object(backend, "set", side_effect=ConnectionError),
            self.assertLogs("server.cache", "WARNING"),
        ):
            store.heal()
        self.assertTrue(store._state["missed"])
        self.recover()
        store.heal()
        self.assertFalse(store._state["missed"])

    def test_a_miss_heals_without_another_request(self) -> None:
        self.pause()
        store.stamp("7")
        before = cache.get(store.EPOCH)
        with self.captureOnCommitCallbacks(execute=True):
            store.bump_epoch("x")
        self.recover()
        with patch.object(store, "PAUSE", 0), patch.object(store, "SLACK", 0.01):
            store.reset()
            store.miss()
            for _ in range(200):
                if not store._state["missed"]:
                    break
                time.sleep(0.01)
        self.assertFalse(store._state["missed"])
        self.assertNotEqual(before, cache.get(store.EPOCH))

    def test_misses_arm_one_timer_at_a_time(self) -> None:
        with patch("server.cache.store.threading.Timer") as timer:
            for _ in range(5):
                store.miss()
        self.assertEqual(1, timer.call_count)

    def test_a_heal_at_exit_ignores_the_pause(self) -> None:
        before = cache.get(store.EPOCH)
        store.miss("k")
        self.pause()
        store.heal_at_exit()
        self.assertFalse(store._state["missed"])
        self.assertNotEqual(before, cache.get(store.EPOCH))

    def test_a_heal_at_exit_that_fails_raises_nothing(self) -> None:
        with patch("server.cache.store.heal", side_effect=RuntimeError("closing")):
            store.heal_at_exit()

    def test_a_hook_that_runs_while_paused_bumps_on_commit(self) -> None:
        self.pause()
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            Registration.objects.create(
                event=self.event, team=self.team_1, player=self.make_player()
            )
        self.recover()
        for callback in callbacks:
            callback()
        self.assertIsNotNone(cache.get(f"tver:{self.tournament.id}"))

    def test_an_unchanged_save_while_paused_still_skips_the_bump(self) -> None:
        player = Player.objects.get(pk=self.make_player().pk)
        self.pause()
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            player.save(update_fields=["slug"])
        self.assertEqual(["forget_lookup"], [c.__qualname__.split(".")[0] for c in callbacks])

    def test_nothing_missed_is_no_redis_call(self) -> None:
        backend = type(caches["default"])
        with patch.object(backend, "set", side_effect=AssertionError):
            store.heal()

    def test_a_different_build_misses(self) -> None:
        url = self.pages["id"]
        self.client.get(url)
        self.assertEqual(0, self.count_queries(url))
        with patch.object(store, "BUILD", "other-image"):
            self.assertGreater(self.count_queries(url), 0)


class TestPublicCacheOff(TournamentApiTestCase):
    def test_nothing_is_missed_without_a_cache(self) -> None:
        store.reset()
        key = store.tournament_slug_key("x")
        with self.captureOnCommitCallbacks(execute=True):
            store.bump("1")
            store.bump_epoch("x")
            store.forget_lookup(key)
            Registration.objects.create(
                event=self.tournament.event, team=self.team_1, player=self.make_player()
            )
        self.assertFalse(store._state["missed"])

    def test_off_without_redis(self) -> None:
        url = f"/api/match/{self.make_match().id}"
        self.client.get(url)
        self.assertGreater(self.count_queries(url), 0)


@override_settings(
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": "redis://127.0.0.1:1/0",
            "OPTIONS": {"socket_connect_timeout": 0.1, "socket_timeout": 0.2},
        }
    }
)
class TestRedisDown(TournamentApiTestCase):
    def setUp(self) -> None:
        super().setUp()
        store.reset()
        self.addCleanup(store.reset)

    def test_pages_load_when_redis_is_down(self) -> None:
        url = f"/api/match/{self.make_match().id}"
        with self.assertLogs("server.cache", "WARNING"):
            response = self.client.get(url)
        self.assertEqual(200, response.status_code)
        self.assertEqual(self.team_1.slug, response.json()["team_1"]["slug"])

    def test_one_failing_call_per_request(self) -> None:
        url = f"/api/tournament/{self.tournament.id}/matches"
        with self.assertLogs("server.cache", "WARNING") as logs:
            self.assertEqual(200, self.client.get(url).status_code)
        self.assertEqual(1, len(logs.records))

    def test_epoch_bump_with_redis_down_is_remembered_not_counted(self) -> None:
        counter = store.EPOCH_BUMPS.labels(table="x")
        before = counter._value.get()
        with self.assertLogs("server.cache", "WARNING"):
            self.assertIsNone(store.stamp("1"))
        with self.captureOnCommitCallbacks(execute=True):
            store.bump_epoch("x")
        self.assertTrue(store._state["missed"])
        self.assertEqual(0, counter._value.get() - before)

    def test_after_a_failure_the_cache_is_skipped_for_five_seconds(self) -> None:
        url = f"/api/tournament/{self.tournament.id}/matches"
        backend = type(caches["default"])
        with self.assertLogs("server.cache", "WARNING"):
            first = self.client.get(url)
        with (
            patch.object(backend, "get", side_effect=AssertionError) as get,
            patch.object(backend, "set", side_effect=AssertionError) as put,
            self.assertNoLogs("server.cache", "WARNING"),
        ):
            second = self.client.get(url)
            self.assertFalse(store.enabled())
            with self.captureOnCommitCallbacks(execute=True):
                store.bump("1")
        self.assertEqual(200, second.status_code)
        self.assertEqual(first.content, second.content)
        self.assertEqual(0, get.call_count + put.call_count)

    def test_the_cache_is_tried_again_after_five_seconds(self) -> None:
        url = f"/api/tournament/{self.tournament.id}/matches"
        now = time.monotonic()
        with self.assertLogs("server.cache", "WARNING"):
            self.client.get(url)
        with (
            patch("server.cache.store.time.monotonic", return_value=now + 6),
            self.assertLogs("server.cache", "WARNING"),
        ):
            self.assertTrue(store.enabled())
            self.assertEqual(200, self.client.get(url).status_code)


class TestBumpOncePerTransaction(CacheTestCase):
    def sets(self, write: Callable[[], object]) -> list[str]:
        self.commit()
        with (
            patch("server.cache.store.cache") as fake,
            self.captureOnCommitCallbacks(execute=True),
        ):
            write()
        return [c.args[0] for c in fake.set.call_args_list]

    def test_a_scope_bumped_again_is_set_once_at_commit(self) -> None:
        def write() -> None:
            for scope in ("7", "8", "7", "7"):
                store.bump(scope)

        self.assertEqual(["tver:7", "tver:8"], sorted(self.sets(write)))

    def test_a_bump_in_a_rolled_back_savepoint_doesnt_hide_a_later_one(self) -> None:
        def write() -> None:
            try:
                with transaction.atomic():
                    store.bump("7")
                    raise RuntimeError
            except RuntimeError:
                pass
            store.bump("7")

        self.assertEqual(["tver:7"], self.sets(write))

    def test_the_memo_ends_with_its_transaction(self) -> None:
        self.commit()
        with self.captureOnCommitCallbacks(execute=True):
            memo = store.transaction_memo()
            memo["stats"] = {1: [2]}
            self.assertIs(memo, store.transaction_memo())
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual({}, store.transaction_memo())

    def test_a_memo_made_in_a_rolled_back_savepoint_is_gone(self) -> None:
        with self.captureOnCommitCallbacks(execute=True):
            try:
                with transaction.atomic():
                    store.transaction_memo()["stats"] = {1: [2]}
                    raise RuntimeError
            except RuntimeError:
                pass
            self.assertEqual({}, store.transaction_memo())

    def test_a_bump_after_the_commit_is_set_again(self) -> None:
        self.assertEqual(["tver:7"], self.sets(lambda: store.bump("7")))
        self.assertEqual(["tver:7"], self.sets(lambda: store.bump("7")))

    def test_deleting_a_match_costs_the_same_however_many_events_it_has(self) -> None:
        def delete(events: int) -> tuple[int, list[str]]:
            match = self.make_match()
            for _ in range(events):
                MatchEvent.objects.create(
                    stats=match.stats, team=self.team_1, type=MatchEvent.EventType.SCORE
                )
            with CaptureQueriesContext(connection) as queries:
                keys = self.sets(match.delete)
            return len(queries.captured_queries), keys

        few, few_keys = delete(2)
        many, many_keys = delete(12)
        self.assertEqual(few, many)
        self.assertEqual(len(many_keys), len(set(many_keys)))
        self.assertEqual(few_keys, many_keys)
