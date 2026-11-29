"""Serving and storing the public pages."""

import datetime
import time
from collections.abc import Callable
from contextlib import suppress
from typing import Any
from unittest.mock import patch

from django.core.cache import cache
from django.core.exceptions import TooManyFieldsSent
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse
from django.test import Client, RequestFactory

from server.cache import middleware, routes, store
from server.tests.test_cache_store import CacheTestCase
from server.tournament.models import Tournament


class TestCacheMiddleware(CacheTestCase):
    def test_a_second_get_runs_no_queries(self) -> None:
        for name, url in self.pages.items():
            first = self.client.get(url)
            self.assertEqual(200, first.status_code, name)
            self.assertEqual(0, self.count_queries(url), name)
            self.assertEqual(first.content, self.client.get(url).content, name)

    def test_a_hit_keeps_the_content_type_and_sets_no_cookie(self) -> None:
        url = self.pages["match"]
        self.client.get(url)
        hit = self.client.get(url)
        self.assertEqual("application/json; charset=utf-8", hit["Content-Type"])
        self.assertFalse(hit.cookies)

    def test_a_hit_carries_the_headers_a_miss_has(self) -> None:
        url = self.pages["match"]
        miss = self.client.get(url)
        hit = self.client.get(url)
        self.assertEqual("DENY", miss["X-Frame-Options"])
        skipped = {"date"}
        self.assertEqual(
            {k.lower(): v for k, v in miss.headers.items() if k.lower() not in skipped},
            {k.lower(): v for k, v in hit.headers.items() if k.lower() not in skipped},
        )

    def test_a_response_that_sets_a_cookie_or_varies_on_it_is_not_stored(self) -> None:
        def cookie(_: HttpRequest) -> HttpResponse:
            response = HttpResponse(b"{}")
            response.set_cookie("hint", "1")
            return response

        def varies(_: HttpRequest) -> HttpResponse:
            response = HttpResponse(b"{}")
            response["Vary"] = "Accept, Cookie"
            return response

        for view in (cookie, varies):
            request = RequestFactory().get(f"/api/match/{self.match.id}")
            middleware.PublicCacheMiddleware(view)(request)
        self.assertEqual([], self.page_keys())

    def test_an_unknown_or_repeated_param_skips_the_cache(self) -> None:
        tid = self.tournament.id
        for url in (
            f"{self.pages['match']}?junk=1",
            f"/api/tournament?id={tid}&junk=1",
            f"/api/tournament?id={tid}&id={tid}",
            f"/api/tournament/{tid}/matches?id={tid}",
        ):
            cache.clear()
            plain = url.replace("&junk=1", "").replace("?junk=1", "")
            first = self.client.get(url)
            self.assertEqual(200, first.status_code, url)
            self.assertEqual([], self.page_keys(), url)
            self.assertGreater(self.count_queries(url), 0, url)
            if "junk" in url:  # Same body as the page without the param.
                self.assertEqual(first.content, self.client.get(plain).content, url)

    def test_allowed_params_in_any_order_share_a_page(self) -> None:
        for url in (
            "/api/tournaments/public?year=2026&recent=true",
            "/api/tournaments/public?recent=true&year=2026",
        ):
            self.client.get(url)
        self.assertEqual(1, len(self.page_keys()))
        self.assertEqual(0, self.count_queries("/api/tournaments/public?recent=true&year=2026"))

    def test_spellings_the_cards_view_reads_alike_share_a_page(self) -> None:
        groups = (
            ("", "?recent=false", "?recent=0", "?recent=No", "?recent=off"),
            ("?recent=true", "?recent=1&year=2026", "?year=02026&recent=Yes", "?recent=ON"),
            ("?year=2026", "?year=02026", "?recent=n&year=2026"),
        )
        for group in groups:
            cache.clear()
            contents = set()
            for query in group:
                response = self.client.get(f"/api/tournaments/public{query}")
                self.assertEqual(200, response.status_code, query)
                contents.add(response.content)
            self.assertEqual(1, len(self.page_keys()), group)
            self.assertEqual(1, len(contents), group)

    def test_a_spelling_the_cards_view_may_not_read_alike_skips_the_cache(self) -> None:
        for query in (
            "?recent=maybe",
            "?recent=",
            "?recent=true&year=abc",
            "?year=0",
            "?year=10000",
        ):
            cache.clear()
            response = self.client.get(f"/api/tournaments/public{query}")
            self.assertEqual(422, response.status_code, query)
            self.assertEqual([], self.page_keys(), query)

    def test_every_spelling_pydantic_reads_as_a_bool_is_known_to_the_cache(self) -> None:
        from pydantic import TypeAdapter, ValidationError

        for text in (
            "true",
            "TRUE",
            "t",
            "1",
            "yes",
            "on",
            "false",
            "f",
            "0",
            "no",
            "off",
            "2",
            "",
            " 1",
            "x",
        ):
            try:
                expected: bool | None = TypeAdapter(bool).validate_python(text)
            except ValidationError:
                expected = None
            self.assertEqual(expected, routes.as_bool(text), text)

    def test_a_page_stored_during_a_heal_is_unreachable_after_it(self) -> None:
        url = self.pages["id"]
        self.client.get(url)
        original = middleware.PublicCacheMiddleware.__init__

        def init(
            instance: middleware.PublicCacheMiddleware,
            get_response: Callable[[HttpRequest], HttpResponse],
        ) -> None:
            def healing_view(request: HttpRequest) -> HttpResponse:
                # The stamp was read before the heal; the page is stored after it.
                store.miss()
                store.heal()
                return get_response(request)

            original(instance, healing_view)

        cache.clear()  # Forget the first page so this request stores one.
        with patch.object(middleware.PublicCacheMiddleware, "__init__", init):
            Client().get(url)
        self.assertGreater(self.count_queries(url), 0)

    def test_a_request_heals_a_missed_write_before_reading_its_stamp(self) -> None:
        url = self.pages["id"]
        self.client.get(url)
        before = cache.get(store.EPOCH)
        with patch("server.cache.store.threading.Timer"):
            store.miss()
        self.client.get(url)
        self.assertNotEqual(before, cache.get(store.EPOCH))

    def test_errors_are_not_cached(self) -> None:
        # The id and slug lookups reach their view, which queries each time.
        for url in ("/api/match/999999", "/api/tournament?slug=nope"):
            for attempt in ("first", "second"):
                status, queries = self.get_counting(url)
                self.assertNotEqual(200, status, f"{url} {attempt}")
                self.assertGreater(queries, 0, f"{url} {attempt}")
        # A non-numeric id is refused by validation before any query.
        for attempt in ("first", "second"):
            status, _ = self.get_counting("/api/tournament/abc/matches")
            self.assertNotEqual(200, status, attempt)

    def test_a_failed_view_is_not_cached(self) -> None:
        # An id scope needs no lookup, so this reaches the view, which says 400.
        url = "/api/tournament/cross-pool?id=999999"
        for attempt in ("first", "second"):
            status, queries = self.get_counting(url)
            self.assertEqual(400, status, attempt)
            self.assertGreater(queries, 0, attempt)

    def test_a_write_method_is_never_stored(self) -> None:
        # A route the cache scopes, and a view that answers 200: only the
        # GET-only check keeps this out of the cache.
        request = RequestFactory().post(f"/api/match/{self.match.id}")
        response = middleware.PublicCacheMiddleware(lambda _: HttpResponse(b"{}", status=200))(
            request
        )
        self.assertEqual(200, response.status_code)
        self.assertEqual([], self.page_keys())

    def test_a_malformed_entry_is_a_miss(self) -> None:
        url = self.pages["match"]
        first = self.client.get(url)
        (key,) = self.page_keys()
        for bad in ("junk", (b"x",), ("x", "text/plain"), (b"x", b"y"), None):
            cache.set(key.split(":", 2)[2], bad, 30)  # Strip Django's ":1:" prefix
            response = self.client.get(url)
            self.assertEqual(200, response.status_code, bad)
            self.assertEqual(first.content, response.content, bad)

    @property
    def lenient(self) -> Client:
        return Client(raise_request_exception=False)

    def test_a_failing_lookup_does_not_pause_the_cache(self) -> None:
        # A database error is the view's to report, not a cache outage.
        with (
            self.assertNoLogs("server.cache", "WARNING"),
            patch("django.db.models.query.QuerySet.first", side_effect=ValueError("nul")),
        ):
            response = self.lenient.get("/api/tournament?slug=anything")
        self.assertTrue(store.enabled())
        self.assertNotIn(response.status_code, (200,))

    def test_too_many_query_params_do_not_pause_the_cache(self) -> None:
        query = "&".join(f"p{i}=1" for i in range(1001))
        # The view's own answer; the error handler re-reads GET and raises.
        with self.assertNoLogs("server.cache", "WARNING"), suppress(TooManyFieldsSent):
            self.lenient.get(f"/api/tournament?{query}")
        self.assertTrue(store.enabled())

    def test_a_write_during_a_view_is_not_hidden(self) -> None:
        # The view's write lands after the version is read but before the page
        # is stored, so the stored page is already stale and must not be served.
        original = middleware.PublicCacheMiddleware.__init__
        tid = str(self.tournament.id)

        def init(
            instance: middleware.PublicCacheMiddleware,
            get_response: Callable[[HttpRequest], HttpResponse],
        ) -> None:
            def writing_view(request: HttpRequest) -> HttpResponse:
                response = get_response(request)
                with self.captureOnCommitCallbacks(execute=True):
                    store.bump(tid)
                return response

            original(instance, writing_view)

        url = self.pages["id"]
        with patch.object(middleware.PublicCacheMiddleware, "__init__", init):
            Client().get(url)  # Its own client, so self.client's views stay unpatched.
        self.assertGreater(self.count_queries(url), 0)

    def test_ist_day_rollover_misses(self) -> None:
        url = self.pages["match"]
        with patch("server.cache.store.today", return_value=datetime.date(2026, 11, 24)):
            self.client.get(url)
            self.assertEqual(0, self.count_queries(url))
        with patch("server.cache.store.today", return_value=datetime.date(2026, 11, 25)):
            self.assertGreater(self.count_queries(url), 0)

    def test_bump_invalidates_every_query_variant(self) -> None:
        urls = [self.pages["query id"], f"/api/tournament?slug={self.tournament.event.slug}"]
        for url in urls:
            self.client.get(url)
            self.assertEqual(0, self.count_queries(url))
        with self.captureOnCommitCallbacks(execute=True):
            store.bump(str(self.tournament.id))
        for url in urls:
            self.assertGreater(self.count_queries(url), 0)

    def test_write_during_render_is_not_served(self) -> None:
        # The write commits after the middleware read the stamp, mid-request.
        real = QuerySet.get
        written: list[bool] = []

        def writing_get(queryset: QuerySet[Any], *args: Any, **kwargs: Any) -> Any:
            found = real(queryset, *args, **kwargs)
            if queryset.model is Tournament and not written:
                with self.captureOnCommitCallbacks(execute=True):
                    self.tournament.save()
                written.append(True)
            return found

        url = self.pages["query id"]
        with patch.object(QuerySet, "get", writing_get):
            self.assertEqual(200, self.client.get(url).status_code)
        self.assertTrue(written)
        self.assertGreater(self.count_queries(url), 0)

    def test_pages_live_an_hour(self) -> None:
        self.client.get(self.pages["match"])
        (key,) = self.page_keys()
        expiry = cache._expire_info[key]  # type: ignore[attr-defined]
        self.assertAlmostEqual(3600, expiry - time.time(), delta=5)
