"""Which pages the cache keeps, and the tournament each is scoped to."""

import time
from unittest.mock import patch

from django.core.cache import cache

from server.cache import store
from server.tests.base import create_event
from server.tests.test_cache_store import CacheTestCase
from server.tournament.models import Tournament


class TestCacheRoutes(CacheTestCase):
    def scoped_to(self, url: str, tid: int) -> None:
        self.client.get(url)
        self.assertEqual(1, len(self.page_keys()), url)
        self.assertIn(f"page:{tid}:0:", self.page_keys()[0])

    def test_a_route_is_scoped_by_the_input_its_view_reads(self) -> None:
        slug, tid = self.tournament.event.slug, self.tournament.id
        # The pools view reads the slug when id is 0.
        for url in (
            f"/api/tournament/slug/{slug}/matches",
            f"/api/tournament/pools?id=0&slug={slug}",
        ):
            cache.clear()
            self.scoped_to(url, tid)

    def test_ids_are_normalised(self) -> None:
        tid = self.tournament.id
        self.scoped_to(f"/api/tournament?id=0{tid}", tid)

    def test_spellings_the_view_ignores_share_one_key(self) -> None:
        tid, mid = self.tournament.id, self.match.id
        slug = self.tournament.event.slug
        for route in ("", "/pools", "/cross-pool", "/brackets", "/position-pools", "/swiss-rounds"):
            base = f"/api/tournament{route}"
            canonical = f"{base}?id={tid}"
            first = self.client.get(canonical)
            keys = self.page_keys()
            self.assertEqual(1, len(keys), canonical)
            for url in (
                f"{base}?id={tid}&slug=junk1",
                f"{base}?slug=junk2&id=00{tid}",
                f"{base}?id=00{tid}",
            ):
                response = self.client.get(url)
                self.assertEqual(first.content, response.content, url)
                self.assertEqual(keys, self.page_keys(), url)
            cache.clear()
        for canonical, others in (
            (
                f"/api/tournament/{tid}/matches",
                [f"/api/tournament/00{tid}/matches"],
            ),
            (f"/api/match/{mid}", [f"/api/match/00{mid}"]),
            (f"/api/match/{mid}/stats", [f"/api/match/000{mid}/stats"]),
            (f"/api/tournament/{tid}/fields", [f"/api/tournament/0{tid}/fields"]),
        ):
            first = self.client.get(canonical)
            keys = self.page_keys()
            self.assertEqual(1, len(keys), canonical)
            for url in others:
                self.assertEqual(first.content, self.client.get(url).content, url)
                self.assertEqual(keys, self.page_keys(), url)
            cache.clear()
        # The slug is the key when no id is given.
        self.client.get(f"/api/tournament?slug={slug}")
        self.assertEqual(1, len(self.page_keys()))

    def test_a_non_ascii_digit_id_is_not_an_error(self) -> None:
        with self.assertNoLogs("server.cache", "WARNING"):
            status, _ = self.get_counting("/api/match/\u00b2")
        self.assertNotEqual(500, status)
        self.assertEqual([], self.page_keys())

    def test_an_id_the_view_may_reject_is_not_cached(self) -> None:
        mid = self.match.id
        for url in (f"/api/match/%2B{mid}", f"/api/match/{mid}_", "/api/match/\u0661"):
            self.client.get(url)
        self.client.get(f"/api/tournament?id=%2B{self.tournament.id}")
        self.assertEqual([], self.page_keys())

    def test_other_routes_are_not_cached(self) -> None:
        self.client.get("/api/me")
        self.assertEqual([], self.page_keys())

    def test_a_recreated_tournament_is_not_followed_by_its_dead_id(self) -> None:
        url = self.pages["slug"]
        self.client.get(url)
        event = self.tournament.event
        self.tournament.delete()
        new = Tournament.objects.create(event=event)
        # The lookup may point at the dead id for one page TTL, not longer.
        with patch("time.time", return_value=time.time() + store.TTL + 1):
            self.assertEqual(200, self.client.get(url).status_code)
            with self.captureOnCommitCallbacks(execute=True):
                new.save()
            self.assertGreater(self.count_queries(url), 0)


class TestSlugLookups(CacheTestCase):
    def lookup(self) -> str | None:
        return cache.get(store.tournament_slug_key(self.slug()))

    def slug(self) -> str:
        return str(self.tournament.event.slug)

    def test_lookups_live_an_hour(self) -> None:
        self.client.get(self.pages["slug"])
        self.assertEqual(str(self.tournament.id), self.lookup())
        self.assertEqual(60 * 60, store.LOOKUP_TTL)

    def test_a_renamed_slug_drops_its_lookup(self) -> None:
        self.client.get(self.pages["slug"])
        event = self.tournament.event
        old = self.slug()
        with self.captureOnCommitCallbacks(execute=True):
            event.slug = "renamed"
            event.save()
        self.assertIsNone(cache.get(store.tournament_slug_key(old)))

    def test_a_slug_recreated_for_another_tournament_serves_the_new_one(self) -> None:
        url = self.pages["slug"]
        self.client.get(url)
        event = self.tournament.event
        slug = self.slug()
        with self.captureOnCommitCallbacks(execute=True):
            event.delete()
        event.pk = None
        event._state.adding = True
        event.save()
        self.assertEqual(slug, event.slug)
        new = Tournament.objects.create(event=event)
        self.assertEqual(200, self.client.get(url).status_code)
        self.assertEqual(str(new.id), cache.get(store.tournament_slug_key(slug)))

    def test_a_moved_tournament_drops_the_lookups_of_both_events(self) -> None:
        self.client.get(self.pages["slug"])
        other = create_event("Moved to")
        new = str(other.slug)
        cache.set(store.tournament_slug_key(new), "999")
        moved = Tournament.objects.get(pk=self.tournament.pk)
        old = self.slug()
        moved.event = other
        with self.captureOnCommitCallbacks(execute=True):
            moved.save()
        self.assertIsNone(cache.get(store.tournament_slug_key(old)))
        self.assertIsNone(cache.get(store.tournament_slug_key(new)))

    def test_a_deleted_tournament_drops_its_lookup(self) -> None:
        self.client.get(self.pages["slug"])
        with self.captureOnCommitCallbacks(execute=True):
            self.tournament.delete()
        self.assertIsNone(self.lookup())

    def test_a_player_slug_is_dropped_on_rename_and_delete(self) -> None:
        from server.core.models import Player, User

        user = User.objects.create(username="slugger", email="s@example.com")
        player = Player.objects.create(user=user, date_of_birth="1990-01-01")
        old = str(player.slug)
        key = store.player_slug_key(old)
        self.assertEqual("7", store.player_by_slug(old, lambda: 7))
        self.assertEqual("7", cache.get(key))
        with self.captureOnCommitCallbacks(execute=True):
            player.slug = "elsewhere"
            player.save()
        self.assertIsNone(cache.get(key))
        self.assertEqual("8", store.player_by_slug("elsewhere", lambda: 8))
        with self.captureOnCommitCallbacks(execute=True):
            player.delete()
        self.assertIsNone(cache.get(store.player_slug_key("elsewhere")))

    def test_an_unknown_tournament_slug_is_not_stored_in_the_lookup(self) -> None:
        self.assertIsNone(store.slug_tournament("nope", lambda: None))
        self.assertIsNone(cache.get(store.tournament_slug_key("nope")))
