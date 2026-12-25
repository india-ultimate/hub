"""The Watch page, its tile on the tournament page and the match cards' Watch buttons."""

import datetime
from contextlib import ExitStack

import pytest
from django.utils import timezone
from seleniumbase import BaseCase

from server.core.models import Team
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament.models import Match, Tournament, TournamentField
from server.utils import today
from server.videos.models import Video, VideoLink


@pytest.mark.django_db(transaction=True)
class TestVideosIntegration(BaseCase):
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

        self.open(f"{APP_URL}/tournament/{event.slug}/schedule")
        self.assert_text("Watch live", timeout=30)
        self.assert_text("Part 2")
