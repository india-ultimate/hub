"""The site-wide Watch page: every public match video, with filters."""

import datetime
from typing import Any

from django.utils.timezone import now

from server.core.models import Team
from server.duplicates.teams.models import TeamSlugRedirect
from server.national_teams.models import InternationalEvent, Squad
from server.tests.base import create_event
from server.tests.test_tournament_api_perf import TournamentApiTestCase
from server.tournament.models import Match, Tournament
from server.videos.models import Video, VideoLink

URL = "/api/videos"
HOUR = datetime.timedelta(hours=1)


class TestWatchApi(TournamentApiTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.tournament.status = Tournament.Status.COMPLETED
        self.tournament.save()
        self.start = now() - datetime.timedelta(days=30)

    def other_tournament(self, status: str = "COM", type: str = "WMN") -> Tournament:
        self.n += 1
        event = create_event(f"Other {self.n}")
        event.type = type
        event.save()
        return Tournament.objects.create(event=event, status=status)

    def game(self, tournament: Tournament | None = None, hours: int = 0, **fields: Any) -> Match:
        self.n += 1
        defaults: dict[str, Any] = {
            "tournament": tournament or self.tournament,
            "sequence_number": self.n,
            "time": self.start + hours * HOUR,
            "team_1": self.team_1,
            "team_2": self.team_2,
            "placeholder_seed_1": 1,
            "placeholder_seed_2": 2,
            "status": Match.Status.COMPLETED,
            "score_team_1": 15,
            "score_team_2": 11,
        }
        return Match.objects.create(**{**defaults, **fields})

    def video(self, match: Match | None = None, hours: int = 0, **fields: Any) -> Video:
        self.n += 1
        defaults: dict[str, Any] = {
            "status": Video.Status.COMPLETED,
            "duration_s": 3600,
            "actual_start": self.start + hours * HOUR,
            "title": f"Stream {self.n}",
        }
        video = Video.objects.create(youtube_id=f"w{self.n:010d}", **{**defaults, **fields})
        if match:
            VideoLink.objects.create(video=video, match=match, source=VideoLink.Source.AUTO)
        return video

    def get(self, query: str = "", status: int = 200) -> Any:
        response = self.client.get(f"{URL}{query}")
        self.assertEqual(status, response.status_code, response.content)
        return response.json()

    def ids(self, query: str = "") -> list[list[int]]:
        return [[v["id"] for v in item["videos"]] for item in self.get(query)["items"]]

    def test_one_card_per_match_newest_first_then_loose_videos(self) -> None:
        old = self.game(hours=0, pool=self.pool)
        part_1 = self.video(old, hours=0)
        part_2 = self.video(old, hours=1)
        new = self.game(hours=48, bracket=self.bracket)
        final = self.video(new, hours=48)
        highlight = self.video(hours=24, title="Team India highlights")

        body = self.get()
        self.assertEqual(
            [[final.id], [highlight.id], [part_1.id, part_2.id]],
            [[v["id"] for v in i["videos"]] for i in body["items"]],
        )
        self.assertEqual(3, body["total"])
        latest, loose, earlier = body["items"]
        self.assertEqual(f"{self.team_1.name} v {self.team_2.name}", latest["title"])
        self.assertEqual("Bracket 1\u20138", latest["stage"])
        self.assertEqual("Pool A", earlier["stage"])
        self.assertEqual([15, 11], earlier["score"])
        self.assertEqual(new.id, latest["match_id"])
        self.assertEqual(new.time.date().isoformat(), latest["date"])  # type: ignore[union-attr]
        event = self.tournament.event
        self.assertEqual(
            {"slug": event.slug, "title": event.title, "division": event.type},
            latest["tournament"],
        )
        self.assertEqual("Team India highlights", loose["title"])
        self.assertIsNone(loose["match_id"])
        self.assertIsNone(loose["tournament"])
        self.assertIsNone(loose["score"])
        self.assertEqual(
            "https://i.ytimg.com/vi/" + str(final.youtube_id) + "/mqdefault.jpg",
            latest["videos"][0]["thumbnail_url"],
        )

    def test_a_field_stream_opens_at_each_match(self) -> None:
        first, second = self.game(hours=0), self.game(hours=2)
        stream = self.video(first, hours=0)
        VideoLink.objects.filter(video=stream).update(start_s=180)
        VideoLink.objects.create(
            video=stream, match=second, source=VideoLink.Source.AUTO, start_s=7380
        )
        url = f"https://www.youtube.com/watch?v={stream.youtube_id}"
        self.assertEqual(
            [f"{url}&t=7380s", f"{url}&t=180s"],
            [item["videos"][0]["watch_url"] for item in self.get()["items"]],
        )

    def test_score_only_once_the_match_is_over(self) -> None:
        self.video(self.game(status=Match.Status.SCHEDULED))
        self.assertIsNone(self.get()["items"][0]["score"])

    def test_live_streams_come_first_on_their_own(self) -> None:
        match = self.game()
        done = self.video(match, hours=0)
        live = self.video(match, hours=1, status=Video.Status.LIVE)
        body = self.get()
        self.assertEqual([[live.id]], [[v["id"] for v in i["videos"]] for i in body["live"]])
        self.assertEqual(match.id, body["live"][0]["match_id"])
        self.assertEqual([[done.id]], self.ids())

    def test_only_public_videos_and_published_tournaments(self) -> None:
        match = self.game()
        shown = self.video(match)
        for fields in (
            {"hidden": True},
            {"available": False},
            {"status": Video.Status.UPCOMING},
            {"duration_s": 10},  # A stub: a stream that never really started.
        ):
            self.video(match, **fields)
            self.video(**fields)
        draft = self.other_tournament(status="DFT")
        self.video(self.game(tournament=draft))
        self.video(tournament=draft)
        self.assertEqual([[shown.id]], self.ids())
        filters = self.get("/filters")
        self.assertEqual([self.tournament.event.slug], [t["slug"] for t in filters["tournaments"]])

    def test_filters(self) -> None:
        mine = self.video(self.game(hours=2))
        womens = self.other_tournament(type="WMN")
        rival = Team.objects.create(name="Rival")
        theirs = self.video(self.game(tournament=womens, team_1=rival, team_2=self.team_2))
        loose = self.video(hours=-24 * 400, title="Old upload")
        ceremony = self.video(tournament=womens, title="Opening ceremony")
        year = loose.actual_start.year  # type: ignore[union-attr]

        self.assertEqual([[mine.id]], self.ids(f"?team={self.team_1.slug}"))
        self.assertEqual([[mine.id]], self.ids(f"?team={self.team_1.id}"))
        self.assertEqual([[ceremony.id], [theirs.id]], self.ids(f"?tournament={womens.event.slug}"))
        self.assertEqual([[ceremony.id], [theirs.id]], self.ids("?division=WMN"))
        self.assertEqual([[theirs.id]], self.ids(f"?division=WMN&team={rival.slug}"))
        self.assertIn([loose.id], self.ids(f"?year={year}"))
        self.assertNotIn([loose.id], self.ids(f"?year={year + 1}"))
        self.assertEqual(1, self.get(f"?team={rival.slug}")["total"])

    def test_live_streams_follow_the_filters(self) -> None:
        self.video(self.game(), status=Video.Status.LIVE)
        rival = Team.objects.create(name="Rival")
        self.assertEqual(1, len(self.get(f"?team={self.team_1.slug}")["live"]))
        self.assertEqual([], self.get(f"?team={rival.slug}")["live"])

    def test_merged_team_slug_still_finds_its_videos(self) -> None:
        shown = self.video(self.game())
        TeamSlugRedirect.objects.create(slug="old-name", team=self.team_1)
        self.assertEqual([[shown.id]], self.ids("?team=old-name"))

    def test_team_slug_of_digits_is_a_slug_before_an_id(self) -> None:
        year_team = Team.objects.create(name="2024")
        self.assertEqual("2024", year_team.slug)
        shown = self.video(self.game(team_1=year_team))
        self.assertEqual([[shown.id]], self.ids("?team=2024"))
        TeamSlugRedirect.objects.create(slug=str(self.team_2.id + 1000), team=year_team)
        self.assertEqual([[shown.id]], self.ids(f"?team={self.team_2.id + 1000}"))

    def test_live_cards_left_out_of_counts_like_total(self) -> None:
        self.video(self.game())
        rival = Team.objects.create(name="Rival", city="Pune")
        self.video(self.game(team_1=rival), status=Video.Status.LIVE)
        filters = self.get("/filters")
        teams = {t["slug"]: (t["count"], t["city"]) for t in filters["teams"]}
        self.assertEqual((0, "Pune"), teams[rival.slug])
        self.assertEqual(self.get(f"?team={self.team_2.slug}")["total"], teams[self.team_2.slug][0])
        self.assertEqual([("MXD", 1)], [(d["value"], d["count"]) for d in filters["divisions"]])

    def test_bad_filters_find_nothing_not_an_error(self) -> None:
        self.video(self.game())
        for query in (
            "?team=nobody",
            "?team=999999",
            "?tournament=nope",
            "?year=abc",
            "?year=99999999999999999999",
            "?division=XYZ",
            "?team=\u00b2",  # A digit to isdigit(), not to int().
            "?team=" + "9" * 5000,
            "?type=nope",
        ):
            body = self.get(query)
            self.assertEqual(([], [], 0), (body["live"], body["items"], body["total"]), query)
        self.assertGreaterEqual(self.client.get(f"{URL}?limit=abc").status_code, 400)
        self.assertLess(self.client.get(f"{URL}?limit=abc").status_code, 500)

    def test_paging(self) -> None:
        videos = [self.video(self.game(hours=h), hours=h) for h in range(5)]
        newest = [[v.id] for v in reversed(videos)]
        self.assertEqual(newest[:2], self.ids("?limit=2"))
        self.assertEqual(newest[2:4], self.ids("?offset=2&limit=2"))
        self.assertEqual(5, self.get("?offset=4&limit=2")["total"])
        self.assertEqual([], self.ids("?offset=50"))
        # Out-of-range numbers are clamped, never a crash or a huge page.
        self.assertEqual(newest, self.ids("?offset=-3&limit=1000"))

    def test_filter_options_list_only_values_with_videos(self) -> None:
        self.video(self.game())
        self.video(self.game(team_2=self.teams[2]))
        womens = self.other_tournament(type="WMN")
        womens.event.start_date = self.tournament.event.start_date + datetime.timedelta(days=9)
        womens.event.save()
        self.video(self.game(tournament=womens))
        self.other_tournament(type="OPN")  # No videos.
        self.video(hours=-24 * 800, title="Old upload")
        filters = self.get("/filters")

        self.assertEqual(
            [womens.event.slug, self.tournament.event.slug],
            [t["slug"] for t in filters["tournaments"]],
        )
        self.assertEqual(
            {"slug": womens.event.slug, "title": womens.event.title, "division": "WMN"},
            {k: filters["tournaments"][0][k] for k in ("slug", "title", "division")},
        )
        self.assertEqual(filters["years"], sorted(set(filters["years"]), reverse=True))
        self.assertEqual(
            [("MXD", "Mixed", 2), ("WMN", "Womens", 1)],
            [(d["value"], d["label"], d["count"]) for d in filters["divisions"]],
        )
        teams = {t["slug"]: (t["name"], t["count"]) for t in filters["teams"]}
        self.assertEqual(
            {
                self.team_1.slug: (self.team_1.name, 3),
                self.team_2.slug: (self.team_2.name, 2),
                self.teams[2].slug: (self.teams[2].name, 1),
            },
            teams,
        )
        names = [t["name"] for t in filters["teams"]]
        self.assertEqual(sorted(names, key=str.lower), names)

    def squad(self) -> Squad:
        wbuc = InternationalEvent.objects.create(
            name="WBUC 2025", slug="wbuc-2025", start_date=self.start.date(), surface="Beach"
        )
        return Squad.objects.create(event=wbuc, division="Mixed", age="Open")

    def test_talks_drop_out_unless_asked(self) -> None:
        match = self.video(self.game(hours=12))  # Match times are IST wall clock.
        stream = self.video(hours=2, tournament=self.tournament, kind="stream")
        feature = self.video(hours=1, kind="feature", title="Journey to China")
        talk = self.video(kind="talk", title="Nutrition and Ultimate", hours=-24 * 400)
        talk.teams.add(self.team_1)
        self.assertEqual([[match.id], [stream.id]], self.ids())
        self.assertEqual([[match.id], [stream.id]], self.ids("?type=matches"))
        self.assertEqual([[feature.id], [talk.id]], self.ids("?type=talks"))
        self.assertEqual(4, self.get("?type=all")["total"])
        filters = self.get("/filters")
        self.assertEqual(
            [
                ("matches", "Matches & streams", 2),
                ("talks", "Talks & more", 2),
                ("all", "Everything", 4),
            ],
            [(t["value"], t["label"], t["count"]) for t in filters["types"]],
        )
        # The other counts follow the type, so a team's count is what its filter lists.
        for query in ("", "?type=talks", "?type=all"):
            filters = self.get(f"/filters{query}")
            teams = {t["slug"]: t["count"] for t in filters["teams"]}
            listed = self.get(f"?team={self.team_1.slug}&{query[1:]}")["total"]
            self.assertEqual(listed, teams.get(self.team_1.slug, 0), query)
            years = self.get(f"?year={talk.actual_start.year}&{query[1:]}")["total"]  # type: ignore[union-attr]
            self.assertEqual(bool(years), talk.actual_start.year in filters["years"], query)  # type: ignore[union-attr]
        self.assertEqual([], self.get("/filters?type=talks")["divisions"])

    def test_tagged_videos_join_the_team_and_tournament_filters(self) -> None:
        old = create_event("Interstate 2023")  # No tournament: its title shows instead.
        legacy = self.video(hours=-24 * 700, title="Pitch 2: Gujarat VS Kerala", event=old)
        legacy.teams.add(self.team_1)
        womens = self.other_tournament(type="WMN")
        tagged = self.video(title="Womens finals", event=womens.event)
        draft = self.other_tournament(status="DFT")
        hidden_event = self.video(title="Draft event video", event=draft.event)

        self.assertIn([legacy.id], self.ids(f"?team={self.team_1.slug}"))
        self.assertEqual([[tagged.id]], self.ids(f"?tournament={womens.event.slug}"))
        self.assertEqual([[tagged.id]], self.ids("?division=WMN"))
        cards = {c["videos"][0]["id"]: c for c in self.get()["items"]}
        self.assertEqual(
            (None, "Interstate 2023"), (cards[legacy.id]["tournament"], cards[legacy.id]["event"])
        )
        self.assertEqual(womens.event.title, cards[tagged.id]["tournament"]["title"])
        self.assertNotIn(hidden_event.id, cards)  # A draft's event stays unseen.
        teams = {t["slug"]: t["count"] for t in self.get("/filters")["teams"]}
        self.assertEqual(1, teams[self.team_1.slug])

    def test_national_team_videos_name_india_and_the_opponent(self) -> None:
        squad = self.squad()
        with_squad = self.video(
            title="Team India Mixed vs Philippines", squad=squad, opponent="Philippines"
        )
        no_squad = self.video(
            title="WMUC 2024 India vs USA", event_name="WFDF WMUC 2024", opponent="USA"
        )
        cards = {c["videos"][0]["id"]: c for c in self.get("?india=1")["items"]}
        self.assertEqual(
            ("India Mixed v Philippines", "WBUC 2025"),
            (cards[with_squad.id]["title"], cards[with_squad.id]["event"]),
        )
        self.assertEqual(
            ("India v USA", "WFDF WMUC 2024"),
            (cards[no_squad.id]["title"], cards[no_squad.id]["event"]),
        )

    def test_team_india_filter(self) -> None:
        domestic = self.video(self.game(hours=3))
        squad = self.squad()  # Mixed, open age
        with_squad = self.video(hours=2, squad=squad, opponent="Philippines")
        no_flag = self.video(hours=1, event_name="WMUC 2024", opponent="USA")
        talk = self.video(hours=-24 * 400, kind="talk", title="Building Team India")
        Video.objects.filter(id=talk.id).update(team_india=True)  # Ticked in the admin.
        self.assertTrue(Video.objects.get(id=no_flag.id).team_india)  # An opponent: India.
        self.assertFalse(Video.objects.get(id=domestic.id).team_india)

        # Two views: club and state videos by default, Team India with ?india=1.
        self.assertEqual([[domestic.id]], self.ids())
        self.assertEqual([[with_squad.id], [no_flag.id]], self.ids("?india=1"))
        self.assertEqual([[talk.id]], self.ids("?india=1&type=talks"))
        self.assertEqual([], self.ids("?type=talks"))
        # The squad's division joins the division filter, each in its own view.
        self.assertEqual([[with_squad.id]], self.ids("?india=1&division=MXD"))
        self.assertEqual([[domestic.id]], self.ids("?division=MXD"))
        year = talk.actual_start.year  # type: ignore[union-attr]
        self.assertEqual([[talk.id]], self.ids(f"?india=1&type=all&year={year}"))
        # Each view's own filters: an event and age group for India, a team and
        # tournament for clubs. A link's values for the other view don't narrow.
        self.assertEqual([[with_squad.id]], self.ids("?india=1&event=WBUC 2025"))
        self.assertEqual([[no_flag.id]], self.ids("?india=1&event=WMUC 2024"))
        self.assertEqual([[with_squad.id]], self.ids("?india=1&age=Open"))
        self.assertEqual([], self.ids("?india=1&event=nope"))
        self.assertEqual(2, self.get(f"?india=1&tournament={self.tournament.event.slug}")["total"])
        self.assertEqual(2, self.get(f"?india=1&team={self.team_1.slug}")["total"])
        self.assertEqual([[domestic.id]], self.ids("?event=WBUC 2025&age=U24"))

        self.assertEqual(2, self.get("/filters")["india"])
        self.assertEqual(1, self.get("/filters?type=talks")["india"])
        # Each view's choices come from its own videos.
        club = self.get("/filters")
        self.assertEqual([("MXD", 1)], [(d["value"], d["count"]) for d in club["divisions"]])
        self.assertEqual(([], []), (club["events"], club["ages"]))
        filters = self.get("/filters?india=1")
        self.assertEqual(2, filters["india"])
        self.assertEqual(([], []), (filters["tournaments"], filters["teams"]))
        self.assertEqual([("MXD", 1)], [(d["value"], d["count"]) for d in filters["divisions"]])
        self.assertEqual(
            [("WBUC 2025", "WBUC 2025", 1), ("WMUC 2024", "WMUC 2024", 1)],
            [(e["value"], e["label"], e["count"]) for e in filters["events"]],
        )
        self.assertEqual(
            [("Open", "Open", 1)], [(a["value"], a["label"], a["count"]) for a in filters["ages"]]
        )

    def test_an_event_is_one_choice_with_or_without_a_squad(self) -> None:
        squad = self.squad()
        with_squad = self.video(hours=2, squad=squad, opponent="Philippines")
        named = self.video(hours=1, event_name="WBUC 2025", opponent="USA")
        self.assertEqual(
            [("WBUC 2025", 2)],
            [(e["value"], e["count"]) for e in self.get("/filters?india=1")["events"]],
        )
        self.assertEqual([[with_squad.id], [named.id]], self.ids("?india=1&event=WBUC 2025"))

    def test_a_hub_match_of_a_squad_files_under_its_event_and_age(self) -> None:
        squad = self.squad()
        game = self.video(self.game(), squad=squad)
        self.assertEqual([[game.id]], self.ids("?india=1&event=WBUC 2025&age=Open"))
        filters = self.get("/filters?india=1")
        self.assertEqual(["WBUC 2025"], [e["value"] for e in filters["events"]])
        self.assertEqual(["Open"], [a["value"] for a in filters["ages"]])

    def test_views_stay_for_a_type_with_no_india_video(self) -> None:
        self.video(opponent="USA")  # A match, not a talk.
        self.assertEqual(0, self.get("/filters?type=talks")["india"])

    def test_india_is_on_only_for_1(self) -> None:
        domestic = self.video(self.game())
        india = self.video(hours=1, opponent="USA")
        for value in ("abc", "true", "0", ""):
            self.assertEqual([[domestic.id]], self.ids(f"?india={value}"), value)
            self.assertEqual(1, self.get(f"/filters?india={value}")["india"], value)
        self.assertEqual([[india.id]], self.ids("?india=1"))

    def test_india_offered_while_only_live(self) -> None:
        self.video(self.game())
        self.assertIsNone(self.get("/filters")["india"])  # No Team India video: no toggle.
        live = self.video(opponent="USA", status=Video.Status.LIVE)
        self.assertEqual(0, self.get("/filters")["india"])  # Counted like total, still offered.
        self.assertEqual([live.id], [c["videos"][0]["id"] for c in self.get("?india=1")["live"]])

    def test_constant_queries_and_no_personal_data(self) -> None:
        self.video(self.game(pool=self.pool))
        squad = self.squad()
        self.video(hours=-1).teams.add(self.team_1)

        def grow() -> None:
            for h in range(4):
                match = self.make_match()
                self.video(match, hours=h)
                self.video(match, hours=h, squad=squad)
                self.video(match, hours=h, status=Video.Status.LIVE)
                self.video(hours=h)
                tagged = self.video(hours=h, event=self.other_tournament().event, squad=squad)
                tagged.teams.add(self.team_1, self.team_2)

        for url in (URL, f"{URL}?team={self.team_1.slug}", f"{URL}/filters"):
            self.assert_constant(url, grow)
            self.assert_no_personal_data(url)
