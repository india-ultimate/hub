"""The Watch page, its tile on the tournament page and the match cards' Watch buttons."""

import datetime
from contextlib import ExitStack

import pytest
from django.utils import timezone
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.tests import test_ui
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament.models import Match, Tournament, TournamentField
from server.utils import today
from server.videos.models import Video, VideoLink


@pytest.mark.django_db(transaction=True)
class TestVideosIntegration(BaseCase):
    sign_in_as = test_ui.TestIntegration.sign_in_as

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def test_watch_page(self) -> None:
        day = today()
        event = open_event(title="Watch Open", type="OPN", start_date=day, end_date=day)
        tournament = Tournament.objects.create(event=event, status=Tournament.Status.LIVE)
        field = TournamentField.objects.create(name="Field 1", tournament=tournament)
        match = Match.objects.create(
            tournament=tournament,
            name="Show Match",
            team_1=Team.objects.create(name="Watch Thunder"),
            team_2=Team.objects.create(name="Watch Monsoon"),
            field=field,
            time=datetime.datetime.combine(day, datetime.time(10), tzinfo=datetime.UTC),
            sequence_number=1,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
            duration_mins=75,
            status=Match.Status.SCHEDULED,
        )
        now = timezone.now()
        # Built straight in the database: nothing here talks to YouTube.
        for youtube_id, status, start in (
            ("livelivel01", Video.Status.LIVE, now - datetime.timedelta(minutes=20)),
            ("donedoned01", Video.Status.COMPLETED, now - datetime.timedelta(minutes=10)),
            ("partpart001", Video.Status.COMPLETED, now - datetime.timedelta(minutes=5)),
        ):
            video = Video.objects.create(
                youtube_id=youtube_id,
                tournament=tournament,
                title="",
                status=status,
                actual_start=start,
                duration_s=3600,
            )
            VideoLink.objects.create(video=video, match=match, source=VideoLink.Source.AUTO)
        Video.objects.create(
            youtube_id="ceremony001", tournament=tournament, title="Opening ceremony"
        )

        self.open(f"{APP_URL}/tournament/{event.slug}")
        tile = f'a[href="/tournament/{event.slug}/videos"]'
        self.assert_text("Watch", tile, timeout=30)
        self.assert_text("1 live now", tile)
        self.click(tile)

        live = 'section:contains("Live now")'
        self.assert_element(live, timeout=30)
        self.assert_text("Watch Thunder v Watch Monsoon", live)
        self.assert_text("LIVE", live)
        matches = 'section:contains("Matches")'
        self.assert_text("Watch Thunder v Watch Monsoon", matches)
        self.assert_text("Opening ceremony", 'section:contains("More videos")')
        link = f'{live} a[href="https://www.youtube.com/watch?v=livelivel01"]'
        self.assertEqual("_blank", self.get_attribute(link, "target"))
        self.assertIn("noopener", str(self.get_attribute(link, "rel")))
        # A screen reader hears which match a part shows, and that it leaves the page.
        context = "Watch Thunder v Watch Monsoon (opens in a new tab)"
        part = f'{matches} a[href="https://www.youtube.com/watch?v=partpart001"]'
        self.assertIn(context, " ".join(str(self.get_attribute(part, "textContent")).split()))
        self.assert_text("Part 1", matches)

        self.open(f"{APP_URL}/tournament/{event.slug}/schedule")
        # Three streams of one match: a button per part, like the Watch page's card.
        self.assert_text("Part 1", timeout=30)
        self.assert_text("Part 3")
        self.assert_element_absent('a:contains("Watch live")')
        part_1 = " ".join(str(self.get_attribute('a:contains("Part 1")', "textContent")).split())
        self.assertIn("(live)", part_1)
        for youtube_id in ("livelivel01", "partpart001"):
            card = f'a[href="https://www.youtube.com/watch?v={youtube_id}"]'
            text = " ".join(str(self.get_attribute(card, "textContent")).split())
            self.assertIn("Watch Thunder vs Watch Monsoon (opens in a new tab)", text)

    def test_director_adds_and_moves_video(self) -> None:
        day = today()
        event = open_event(title="Fix Open", type="OPN", start_date=day, end_date=day)
        tournament = Tournament.objects.create(event=event, status=Tournament.Status.LIVE)
        match = Match.objects.create(
            tournament=tournament,
            name="Fix Match",
            team_1=Team.objects.create(name="Fix Thunder"),
            team_2=Team.objects.create(name="Fix Monsoon"),
            time=datetime.datetime.combine(day, datetime.time(10), tzinfo=datetime.UTC),
            sequence_number=1,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
            duration_mins=75,
            status=Match.Status.SCHEDULED,
        )
        Video.objects.create(
            youtube_id="strayvideo1", tournament=tournament, title="Stray stream", duration_s=3600
        )
        gone = Video.objects.create(
            youtube_id="gonevideo01", tournament=tournament, title="Gone stream", available=False
        )
        VideoLink.objects.create(video=gone, match=match, source=VideoLink.Source.DIRECTOR)
        soon = Video.objects.create(
            youtube_id="soonvideo01", tournament=tournament, title="Soon stream", status="upcoming"
        )
        VideoLink.objects.create(video=soon, match=match, source=VideoLink.Source.DIRECTOR)
        staff = User.objects.create_user(
            "videos@example.com", "videos@example.com", "pw", is_staff=True
        )
        self.sign_in_as(staff)

        self.open(f"{APP_URL}/tournament-manager")
        self.select_option_by_text("select#tournaments", "Fix Open")
        field = f"input#video-url-{match.id}"
        self.type(field, "https://www.youtube.com/watch?v=addedvideo1", timeout=30)
        row = f'tr[id="{match.id}"]'
        self.click(f"{field} + button")
        self.assert_text("https://www.youtube.com/watch?v=addedvideo1", row, timeout=30)
        self.assertTrue(
            VideoLink.objects.filter(match=match, video__youtube_id="addedvideo1").exists()
        )

        self.open(f"{APP_URL}/tournament/{event.slug}/videos")
        self.assert_text("Fix Thunder v Fix Monsoon", 'section:contains("Matches")', timeout=30)

        self.open(f"{APP_URL}/tournament-manager")
        self.select_option_by_text("select#tournaments", "Fix Open")
        unmatched = 'select[aria-label^="Link Stray stream"]'
        self.assert_element(unmatched, timeout=30)
        self.assert_element('button[aria-label="Hide Stray stream"]')
        self.select_option_by_value(unmatched, str(match.id))
        # Choosing a match links nothing until the director presses Link.
        self.assertFalse(VideoLink.objects.filter(video__youtube_id="strayvideo1").exists())
        self.click('button[aria-label="Link Stray stream"]')
        self.assert_element_absent(unmatched, timeout=30)
        self.assertTrue(
            VideoLink.objects.filter(match=match, video__youtube_id="strayvideo1").exists()
        )

        remove = f'{row} button[aria-label="Remove Stray stream"]'
        self.click(remove)
        self.assert_element_absent(remove, timeout=30)
        self.assertFalse(
            VideoLink.objects.filter(match=match, video__youtube_id="strayvideo1").exists()
        )

        self.assert_text("Unavailable on YouTube", row, timeout=30)
        self.assert_text("Upcoming", row)
        self.assert_element(f'{row} button[aria-label="Remove Soon stream"]')
        gone_remove = f'{row} button[aria-label="Remove Gone stream"]'
        self.click(gone_remove)
        self.assert_element_absent(gone_remove, timeout=30)
        self.assertFalse(VideoLink.objects.filter(video=gone).exists())
