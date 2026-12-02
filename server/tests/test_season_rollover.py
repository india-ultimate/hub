import datetime
from unittest import mock

from django.test import TestCase

from server.season.models import Season
from server.subscription.models import SubscriptionPlan
from server.tests.base import ensure_season_covers_today, not_none

SEPTEMBER_2027 = datetime.date(2027, 9, 1)


class TestSeasonRollover(TestCase):
    def test_the_real_clock_creates_nothing(self) -> None:
        before = list(Season.objects.values_list("pk", flat=True))
        ensure_season_covers_today()
        self.assertEqual(before, list(Season.objects.values_list("pk", flat=True)))

    def test_after_the_last_season_the_next_one_is_made_with_the_old_prices(self) -> None:
        previous = Season.objects.get(name="Season 2026-2027")
        with mock.patch("server.season.models.today", return_value=SEPTEMBER_2027):
            ensure_season_covers_today()
            season = not_none(Season.current())
            ensure_season_covers_today()
        self.assertEqual(
            ("Season 2027-2028", datetime.date(2027, 8, 1), datetime.date(2028, 7, 31)),
            (season.name, season.start_date, season.end_date),
        )
        self.assertEqual(1, Season.objects.filter(name="Season 2027-2028").count())
        self.assertEqual(previous.annual_subscription_amount, season.annual_subscription_amount)
        self.assertEqual(
            SubscriptionPlan.objects.filter(season=previous).count(),
            SubscriptionPlan.objects.filter(season=season).count(),
        )
        self.assertTrue(SubscriptionPlan.objects.filter(season=season).exists())

    def test_before_august_the_season_started_the_year_before(self) -> None:
        with mock.patch("server.season.models.today", return_value=datetime.date(2028, 3, 10)):
            ensure_season_covers_today()
            self.assertEqual("Season 2027-2028", not_none(Season.current()).name)
