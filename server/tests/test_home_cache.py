from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from server.cache import store
from server.core.models import Team
from server.tests.test_home import github_get, github_reply, listed, make_player

LOCMEM = "django.core.cache.backends.locmem.LocMemCache"


@contextmanager
def cache_down() -> Iterator[None]:
    store.reset()
    down = ConnectionError("redis down")
    with (
        override_settings(CACHES={"default": {"BACKEND": LOCMEM}}),
        patch(f"{LOCMEM}.get", side_effect=down),
        patch(f"{LOCMEM}.set", side_effect=down),
        patch(f"{LOCMEM}.add", side_effect=down),
        patch(f"{LOCMEM}.get_or_set", side_effect=down),
    ):
        yield
    store.reset()


class TestHomeCacheOutage(TestCase):
    def test_stats_still_served(self) -> None:
        with cache_down():
            self.assertEqual(200, self.client.get("/api/home/stats").status_code)

    def test_champions_still_served(self) -> None:
        with cache_down():
            response = self.client.get("/api/home/champions")
        self.assertEqual((200, []), (response.status_code, response.json()))

    def test_leaders_still_served(self) -> None:
        with cache_down():
            self.assertEqual(200, self.client.get("/api/home/leaders").status_code)


@override_settings(CACHES={"default": {"BACKEND": LOCMEM}})
class TestContributorsCache(SimpleTestCase):
    def setUp(self) -> None:
        cache.clear()

    def get(self) -> list[dict[str, object]]:
        return self.client.get("/api/home/contributors").json()

    def test_outage_still_served(self) -> None:
        with (
            cache_down(),
            patch("server.home.contributors.requests.get", side_effect=github_get),
        ):
            self.assertEqual([c["login"] for c in self.get()], ["ann"])

    def test_one_request_fetches_while_others_serve_last(self) -> None:
        last = [{"login": "old", "name": None, "avatar_url": "a", "html_url": "h"}]
        cache.set("home:contributors:last", last, None)
        cache.set("home:contributors:lock", 1, 60)
        with patch("server.home.contributors.requests.get", side_effect=github_get) as get:
            self.assertEqual(self.get(), last)
        get.assert_not_called()

    def test_locked_with_nothing_cached_is_empty(self) -> None:
        cache.set("home:contributors:lock", 1, 60)
        with patch("server.home.contributors.requests.get", side_effect=github_get) as get:
            self.assertEqual(self.get(), [])
        get.assert_not_called()

    def test_incomplete_list_is_cached_for_ten_minutes(self) -> None:
        def get(url: str, timeout: int) -> MagicMock:
            if url.endswith("per_page=100"):
                return github_reply([listed("ann"), listed("bob")])
            if url.endswith("/bob"):
                return github_reply({}, ok=False)
            return github_get(url, timeout)

        with (
            patch("server.home.contributors.requests.get", side_effect=get),
            patch.object(cache, "set", wraps=cache.set) as spy,
        ):
            self.get()
        ttls = {call.args[0]: call.args[2] for call in spy.call_args_list}
        self.assertEqual(600, ttls["home:contributors"])


@override_settings(CACHES={"default": {"BACKEND": LOCMEM}})
class TestSeasonCache(TestCase):
    def setUp(self) -> None:
        cache.clear()

    def test_season_is_computed_once_per_player(self) -> None:
        self.client.force_login(make_player("s@example.com", "S").user)
        stats = {
            "total_scores": 0,
            "total_assists": 0,
            "total_blocks": 0,
            "match_mvps": 0,
            "match_msps": 0,
            "top_teammates_i_assisted": [],
            "most_scores_in_tournament": None,
            "continuous_streak_scored_or_assisted": 0,
        }
        with patch("server.home.api.player_year_stats", return_value=stats) as compute:
            self.assertEqual(200, self.client.get("/api/home/season").status_code)
            self.assertEqual(200, self.client.get("/api/home/season").status_code)
        compute.assert_called_once()


class TestTeamFacetsCache(TestCase):
    def facets(self, query: str = "") -> dict[str, Any]:
        return self.client.get(f"/api/teams/facets?{query}").json()

    def test_outage_still_served(self) -> None:
        Team.objects.create(name="One", city="Pune")
        with cache_down():
            self.assertEqual(1, self.facets()["total"])

    @override_settings(CACHES={"default": {"BACKEND": LOCMEM}})
    def test_only_the_filter_independent_part_is_cached(self) -> None:
        cache.clear()
        Team.objects.create(name="One", city="Pune")
        self.assertEqual(1, self.facets("text=one")["total"])
        Team.objects.create(name="Two", city="Mumbai")
        data = self.facets("text=two")
        self.assertEqual(1, data["total"])
        self.assertEqual(["pune"], [c["key"] for c in data["cities"]])
        self.assertEqual(2, self.facets()["total"])
