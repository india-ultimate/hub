import datetime

from django.test import SimpleTestCase, TestCase

from server.calendars.ics import render
from server.calendars.items import Item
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


MAX_OCTETS = 75
NINE_AM = datetime.datetime.fromisoformat("2026-12-04T09:00")
QUARTER_PAST_TEN = datetime.datetime.fromisoformat("2026-12-04T10:15")


def make_item(
    title: str = "Pool A",
    start: datetime.date = NINE_AM,
    end: datetime.date | None = QUARTER_PAST_TEN,
    wall_clock: bool = True,
) -> Item:
    return Item("match-1", "match", title, start, end, wall_clock, "/match/1")


class TestIcs(SimpleTestCase):
    def lines(self, *items: Item) -> list[str]:
        out = render(list(items), "Hub")
        self.assertTrue(out.endswith("\r\n"))
        return out.split("\r\n")

    def test_match_keeps_india_wall_time(self) -> None:
        lines = self.lines(make_item())
        self.assertIn("DTSTART;TZID=Asia/Kolkata:20261204T090000", lines)
        self.assertIn("DTEND;TZID=Asia/Kolkata:20261204T101500", lines)
        self.assertIn("X-WR-TIMEZONE:Asia/Kolkata", lines)
        self.assertIn("TZOFFSETFROM:+0530", lines)
        self.assertIn("UID:match-1@indiaultimate.org", lines)
        self.assertIn("URL:http://localhost:3000/match/1", lines)

    def test_late_match_stays_on_its_day(self) -> None:
        item = make_item(start=datetime.datetime.fromisoformat("2026-12-04T23:30"), end=None)
        self.assertIn("DTSTART;TZID=Asia/Kolkata:20261204T233000", self.lines(item))

    def test_election_is_utc(self) -> None:
        start = datetime.datetime(2026, 12, 4, 3, 30, tzinfo=datetime.UTC)
        item = make_item(start=start, end=None, wall_clock=False)
        self.assertIn("DTSTART:20261204T033000Z", self.lines(item))

    def test_all_day_end_is_exclusive(self) -> None:
        item = make_item(start=datetime.date(2026, 12, 4), end=datetime.date(2026, 12, 6))
        lines = self.lines(item)
        self.assertIn("DTSTART;VALUE=DATE:20261204", lines)
        self.assertIn("DTEND;VALUE=DATE:20261207", lines)

    def test_escapes_and_folds(self) -> None:
        lines = self.lines(make_item(title="A, B; C\\D\nE"))
        self.assertIn("SUMMARY:A\\, B\\; C\\\\D\\nE", lines)
        out = render([make_item(title="த" * 200)], "Hub")
        physical = out.encode().split(b"\r\n")
        self.assertTrue(all(len(line) <= MAX_OCTETS for line in physical))
        self.assertIn("த" * 200, out.replace("\r\n ", ""))

    def test_uid_is_stable(self) -> None:
        def uids() -> list[str]:
            return [x for x in self.lines(make_item()) if x.startswith("UID")]

        self.assertEqual(uids(), uids())
