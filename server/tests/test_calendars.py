import datetime

from django.test import TestCase

from server.calendars.models import CalendarFeed
from server.core.models import Player, User
from server.duplicates.players.merge import merge_accounts


class TestFeedToken(TestCase):
    def make_account(self, username: str) -> User:
        user = User.objects.create(username=username, email=username)
        Player.objects.create(
            user=user,
            date_of_birth=datetime.date(1995, 6, 15),
            gender=Player.GenderTypes.MALE,
            match_up=Player.MatchupTypes.MALE,
            city="Bengaluru",
        )
        return user

    def test_for_user_creates_once(self) -> None:
        user = self.make_account("a@x.com")
        first = CalendarFeed.for_user(user)
        self.assertEqual(CalendarFeed.for_user(user).token, first.token)
        self.assertGreaterEqual(len(first.token), 32)

    def test_reset_changes_token(self) -> None:
        user = self.make_account("a@x.com")
        old = CalendarFeed.for_user(user).token
        new = CalendarFeed.reset(user).token
        self.assertNotEqual(old, new)
        self.assertFalse(CalendarFeed.objects.filter(token=old).exists())
        self.assertEqual(CalendarFeed.objects.filter(user=user).count(), 1)

    def test_merge_drops_absorbed_feed(self) -> None:
        keeper = self.make_account("keeper@x.com")
        absorbed = self.make_account("absorbed@x.com")
        kept = CalendarFeed.for_user(keeper).token
        CalendarFeed.for_user(absorbed)
        merge_accounts(keeper, [absorbed], actor=keeper, dry_run=False)
        self.assertEqual(list(CalendarFeed.objects.values_list("token", flat=True)), [kept])

    def test_merge_does_not_hand_the_absorbed_token_to_the_survivor(self) -> None:
        keeper = self.make_account("keeper@x.com")
        absorbed = self.make_account("absorbed@x.com")
        CalendarFeed.for_user(absorbed)
        merge_accounts(keeper, [absorbed], actor=keeper, dry_run=False)
        self.assertFalse(CalendarFeed.objects.exists())
