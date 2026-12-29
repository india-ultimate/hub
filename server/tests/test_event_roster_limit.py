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


class TestMatchingLimits(SimpleTestCase):
    def test_the_events_own_matching_limits(self) -> None:
        event = Event(max_roster_male=8, max_roster_female=0)
        self.assertEqual(8, event.roster_limit("M"))
        self.assertEqual(0, event.roster_limit("F"))  # 0 means no one
        self.assertIsNone(event.roster_limit())

    def test_none_set_is_no_limit(self) -> None:
        self.assertIsNone(Event(max_roster_players=15).roster_limit("M"))

    def test_the_stricter_of_event_and_series_per_matching(self) -> None:
        series = Series(event_max_players_male=10, event_max_players_female=5)
        event = Event(max_roster_male=8, max_roster_female=7, series=series)
        self.assertEqual((8, 5), (event.roster_limit("M"), event.roster_limit("F")))

    def test_no_matching_on_the_profile_has_no_limit_of_its_own(self) -> None:
        self.assertIsNone(Event(max_roster_male=8, max_roster_female=8).roster_limit(""))
