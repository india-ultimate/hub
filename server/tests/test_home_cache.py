from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import patch

from django.test import TestCase, override_settings

from server.cache import store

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
