from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from server.cache import store
from server.core.models import Team
from server.home.cached import cached
from server.home.teams import _team_ids_in_city, state_for_city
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


class TestTeamCitiesEndpoint(TestCase):
    def test_outage_still_served(self) -> None:
        Team.objects.create(name="A", city="Pune")
        with cache_down():
            response = self.client.get("/api/teams/cities")
        self.assertEqual(["Pune"], response.json())

    def test_cities_are_cleaned_labelled_and_deduped(self) -> None:
        Team.objects.bulk_create(
            Team(name=name, slug=name, city=city, ultimate_central_slug=name)
            for name, city in [
                ("a", "Bangalore"),
                ("b", "Bengaluru"),
                ("c", "Karnataka"),
                ("d", "pune"),
            ]
        )
        response = self.client.get("/api/teams/cities")
        self.assertEqual(["Bengaluru", "Pune"], response.json())


@override_settings(CACHES={"default": {"BACKEND": LOCMEM}})
class TestServeStaleWhileRebuilding(SimpleTestCase):
    def setUp(self) -> None:
        cache.clear()

    def test_fresh_value_is_not_rebuilt(self) -> None:
        build = MagicMock(return_value=[1])
        self.assertEqual([1], cached("k", build, 300))
        self.assertEqual([1], cached("k", build, 300))
        build.assert_called_once()

    def test_lock_held_serves_last(self) -> None:
        cache.set("k:last", ["old"], None)
        cache.set("k:lock", 1, 60)
        build = MagicMock(return_value=["new"])
        self.assertEqual(["old"], cached("k", build, 300))
        build.assert_not_called()

    def test_lock_held_with_no_last_builds(self) -> None:
        cache.set("k:lock", 1, 60)
        self.assertEqual(["new"], cached("k", lambda: ["new"], 300))

    def test_rebuild_keeps_a_last_copy(self) -> None:
        cached("k", lambda: ["new"], 300)
        self.assertEqual(["new"], cache.get("k:last"))

    def test_outage_builds(self) -> None:
        with cache_down():
            self.assertEqual(["new"], cached("k", lambda: ["new"], 300))


@override_settings(CACHES={"default": {"BACKEND": LOCMEM}})
class TestTeamSearchCaches(TestCase):
    def setUp(self) -> None:
        cache.clear()

    def test_states_are_scanned_once_for_every_city(self) -> None:
        with patch("server.home.teams._states_by_city", return_value={"pune": "MH"}) as scan:
            self.assertEqual("MH", state_for_city("pune"))
            self.assertIsNone(state_for_city("x" * 300))
            self.assertIsNone(state_for_city("nowhere"))
        scan.assert_called_once()
        self.assertEqual([], [k for k in cache._cache if "x" * 50 in k])  # type: ignore[attr-defined]

    def test_city_team_ids_are_scanned_once(self) -> None:
        team = Team.objects.create(name="A", city="Pune")
        self.assertEqual([team.id], _team_ids_in_city("pune"))
        Team.objects.create(name="B", city="Pune")
        self.assertEqual([team.id], _team_ids_in_city("pune"))
