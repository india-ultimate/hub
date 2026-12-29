from django.test import SimpleTestCase

from server.series.models import Series
from server.tournament.models import Event


class TestRosterLimit(SimpleTestCase):
    def test_no_limit_without_one_set(self) -> None:
        self.assertIsNone(Event().roster_limit())

    def test_the_events_own_limit(self) -> None:
        self.assertEqual(15, Event(max_roster_players=15).roster_limit())

    def test_the_stricter_of_event_and_series(self) -> None:
        series = Series(event_max_players_total=20)
        self.assertEqual(15, Event(max_roster_players=15, series=series).roster_limit())
        series.event_max_players_total = 12
        self.assertEqual(12, Event(max_roster_players=15, series=series).roster_limit())

    def test_a_series_limit_alone(self) -> None:
        # 0 on a series means no one, and stays so
        self.assertEqual(0, Event(series=Series(event_max_players_total=0)).roster_limit())
