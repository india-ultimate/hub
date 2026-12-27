# ruff: noqa: S106
from typing import Any
from unittest import TestCase
from unittest.mock import MagicMock, patch

from server.top_score_utils import TopScoreClient

TOTAL = 25
GET = "server.top_score_utils.requests.get"


def _fake_get(url: str, **kwargs: Any) -> MagicMock:
    qs = dict(p.split("=") for p in url.split("?")[1].split("&") if "[" not in p)
    per_page, page = int(qs["per_page"]), int(qs["page"])
    start = (page - 1) * per_page
    result = [{"id": i} for i in range(start, min(start + per_page, TOTAL))]
    return MagicMock(status_code=200, json=lambda: {"result": result, "count": TOTAL})


def _client() -> TopScoreClient:
    return TopScoreClient(client_id="x", client_secret="y", site_slug="z", per_page=10)


class TestPaginatedRequest(TestCase):
    def test_get_events_respects_n(self) -> None:
        with patch(GET, side_effect=_fake_get) as get:
            events = _client().get_events(5)
        self.assertEqual([0, 1, 2, 3, 4], [e["id"] for e in events or []])
        self.assertEqual(1, get.call_count)

    def test_get_events_n_larger_than_page_stops_at_n(self) -> None:
        with patch(GET, side_effect=_fake_get) as get:
            events = _client().get_events(15)
        self.assertEqual(15, len(events or []))
        self.assertEqual(2, get.call_count)

    def test_get_events_without_n_fetches_all(self) -> None:
        with patch(GET, side_effect=_fake_get):
            events = _client().get_events()
        self.assertEqual(TOTAL, len(events or []))

    def test_an_empty_page_ends_the_fetch(self) -> None:
        """A count larger than what the API returns must not loop forever."""
        pages = [
            MagicMock(status_code=200, json=lambda: {"result": [{"id": 1}], "count": 99}),
            MagicMock(status_code=200, json=lambda: {"result": [], "count": 99}),
        ]
        with patch(GET, side_effect=pages) as get:
            events = _client().get_events()
        self.assertEqual([{"id": 1}], events)
        self.assertEqual(2, get.call_count)
