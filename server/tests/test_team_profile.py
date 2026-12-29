import datetime
import json
from typing import Any
from unittest import mock

from django.utils.timezone import now

from server.core.models import Player, Team, User
from server.season.models import Season
from server.tests.base import create_event
from server.tests.test_tournament_api_perf import TournamentApiTestCase
from server.tournament.models import (
    Event,
    Match,
    MatchEvent,
    MatchStats,
    Registration,
    SpiritScore,
    Tournament,
)
from server.utils import today
from server.videos.models import Video, VideoLink


class TestTeamProfileApi(TournamentApiTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.t = Team.objects.create(name="Subject", city="Pune", state_ut="MH", category="Club")
        self.rival = Team.objects.create(name="Rival")
        self.tournament.teams.add(self.t)
        self.tournament.status = Tournament.Status.COMPLETED
        self.tournament.save()

    def get(self, slug: str | None = None) -> dict[str, Any]:
        response = self.client.get(f"/api/team-profile/{slug or self.t.slug}")
        self.assertEqual(response.status_code, 200, response.content)
        result: dict[str, Any] = response.json()
        return result

    def make_tournament(self, status: str = "COM", days: int = 0, teams: bool = True) -> Tournament:
        self.n += 1
        event = create_event(f"Other {self.n}")
        event.start_date += datetime.timedelta(days=days)
        event.save()
        tournament = Tournament.objects.create(event=event, status=status)
        if teams:
            tournament.teams.add(self.t)
        return tournament

    def play(
        self,
        score: tuple[int, int],
        opponent: Team | None = None,
        tournament: Tournament | None = None,
        home: bool = True,
        status: str = "COM",
        minutes: int | None = None,
        **spirit: SpiritScore | None,
    ) -> Match:
        self.n += 1
        opponent = opponent or self.rival
        a, b = (self.t, opponent) if home else (opponent, self.t)
        return Match.objects.create(
            tournament=tournament or self.tournament,
            sequence_number=1,
            status=status,
            time=now() + datetime.timedelta(minutes=self.n if minutes is None else minutes),
            team_1=a,
            team_2=b,
            score_team_1=score[0] if home else score[1],
            score_team_2=score[1] if home else score[0],
            placeholder_seed_1=1,
            placeholder_seed_2=2,
            **spirit,
        )

    def test_unknown_slug_404(self) -> None:
        response = self.client.get("/api/team-profile/nobody")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["message"], "Team not found")

    def test_duplicate_slug_takes_lowest_id(self) -> None:
        twin = Team.objects.create(name="Twin")
        Team.objects.filter(pk=twin.pk).update(slug=self.t.slug)
        self.assertEqual(self.get()["id"], self.t.id)

    def test_team_fields(self) -> None:
        self.t.admins.add(self.player.user)
        data = self.get()
        self.assertEqual(
            {k: data[k] for k in ("name", "category", "city", "state", "image", "image_url")},
            {
                "name": "Subject",
                "category": "Club",
                "city": "Pune",
                "state": "Maharashtra",
                "image": None,
                "image_url": None,
            },
        )
        self.assertEqual(
            data["admins"], [{"full_name": "John Williamson", "slug": self.player.slug}]
        )

    def test_admin_without_player_has_no_slug(self) -> None:
        self.t.admins.add(User.objects.create(username="x", first_name="No", last_name="Player"))
        self.assertEqual(self.get()["admins"], [{"full_name": "No Player", "slug": None}])

    def test_tournaments_newest_first_without_drafts(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(start_date=today())
        older, newer = self.make_tournament(), self.make_tournament()
        self.in_season(older, -50)
        self.in_season(newer, 50)
        self.make_tournament(status="DFT", days=99)
        self.make_tournament(days=98, teams=False)
        slugs = [x["slug"] for x in self.get()["tournaments"]]
        self.assertEqual(slugs, [newer.event.slug, self.event.slug, older.event.slug])

    def test_bare_tournament_has_no_record(self) -> None:
        row = self.get()["tournaments"][0]
        self.assertIsNone(row["record"])
        self.assertEqual(row["division"], "Mixed")
        self.assertEqual(row["slug"], self.event.slug)

    def test_division_label(self) -> None:
        self.event.type = "WMN"
        self.event.save()
        self.assertEqual(self.get()["tournaments"][0]["division"], "Womens")

    def test_placement_and_spirit_rank_only_when_completed(self) -> None:
        self.tournament.current_seeding = {"1": self.rival.id, "2": self.t.id}
        self.tournament.spirit_ranking = [
            {"team_id": self.t.id, "rank": 3, "points": 9.5},
            {"team_id": self.rival.id, "rank": 1, "points": 12},
        ]
        self.tournament.save()
        row = self.get()["tournaments"][0]
        self.assertEqual((row["placement"], row["spirit_rank"]), (2, 3))
        self.tournament.status = Tournament.Status.LIVE
        self.tournament.save()
        row = self.get()["tournaments"][0]
        self.assertEqual((row["placement"], row["spirit_rank"]), (None, None))

    def test_non_numeric_seeding_key_gives_no_placement(self) -> None:
        self.tournament.current_seeding = {"x": self.t.id}
        self.tournament.save()
        self.assertIsNone(self.get()["tournaments"][0]["placement"])

    def test_record_counts_only_completed_with_both_teams(self) -> None:
        self.play((15, 10))
        self.play((9, 15), home=False)
        self.play((12, 12))
        self.play((15, 1), status="SCH")
        draft = self.make_tournament(status="DFT")
        self.play((15, 0), tournament=draft)
        half = self.play((15, 0))
        half.team_2 = None
        half.save()
        data = self.get()
        self.assertEqual(data["record"], {"played": 3, "wins": 1, "losses": 1, "draws": 1})
        self.assertEqual(data["tournaments"][0]["record"], {"wins": 1, "losses": 1, "draws": 1})

    def test_no_matches_no_record(self) -> None:
        data = self.get()
        self.assertIsNone(data["record"])
        self.assertIsNone(data["spirit"])
        self.assertEqual(data["form"], [])

    def test_spirit_is_mean_of_received_totals(self) -> None:
        def score(total: int) -> SpiritScore:
            s = self.spirit()
            s.total = total
            s.save()
            return s

        self.play((15, 10), spirit_score_team_1=score(10), spirit_score_team_2=score(1))
        self.play((15, 10), home=False, spirit_score_team_1=score(1), spirit_score_team_2=score(13))
        self.play((15, 10))
        self.assertEqual(self.get()["spirit"], 11.5)

    def test_form_newest_first_max_five_from_this_side(self) -> None:
        for i in range(6):
            self.play((10 + i, 5), minutes=i * 10 + 1000)
        self.play((3, 9), home=False, minutes=5000)
        form = self.get()["form"]
        self.assertEqual(len(form), 5)
        self.assertEqual(
            (form[0]["result"], form[0]["score_for"], form[0]["score_against"]), ("L", 3, 9)
        )
        self.assertEqual(form[1]["score_for"], 15)
        self.assertEqual(form[0]["opponent"]["id"], self.rival.id)
        self.assertEqual(form[0]["tournament_slug"], self.event.slug)
        self.assertEqual(form[0]["tournament_title"], self.event.title)

    def test_form_date_in_ist_else_event_start(self) -> None:
        match = self.play((15, 10))
        Match.objects.filter(pk=match.pk).update(
            time=datetime.datetime(2026, 3, 1, 20, 0, tzinfo=datetime.UTC)
        )
        self.assertEqual(self.get()["form"][0]["date"], "2026-03-02")
        Match.objects.filter(pk=match.pk).update(time=None)
        self.assertEqual(self.get()["form"][0]["date"], self.event.start_date.isoformat())

    def test_rivals(self) -> None:
        a = Team.objects.create(name="Alpha")
        b = Team.objects.create(name="Beta")
        once = Team.objects.create(name="Once")
        for _ in range(2):
            self.play((15, 10), opponent=b)
            self.play((15, 10), opponent=a, home=False)
        self.play((5, 10), opponent=a)
        self.play((5, 10), opponent=once)
        self.play((15, 10), opponent=self.rival)
        self.play((5, 10), opponent=self.rival)
        rivals = self.get()["rivals"]
        self.assertEqual(
            [(r["team"]["name"], r["played"], r["wins"], r["losses"]) for r in rivals],
            [("Alpha", 3, 2, 1), ("Beta", 2, 2, 0), ("Rival", 2, 1, 1)],
        )

    def test_rivals_max_five(self) -> None:
        for i in range(7):
            other = Team.objects.create(name=f"R{i}")
            self.play((1, 0), opponent=other)
            self.play((1, 0), opponent=other)
        self.assertEqual(len(self.get()["rivals"]), 5)

    def current_season(self) -> Season:
        return Season.objects.get(pk=Season.containing(today()).pk)  # type: ignore[union-attr]

    def register(self, tournament: Tournament, name: str, role: str) -> Registration:
        self.n += 1
        user = User.objects.create(username=f"r{self.n}", first_name=name, last_name="Z")
        player = Player.objects.create(user=user, date_of_birth="2000-01-01")
        return Registration.objects.create(
            event=tournament.event, team=self.t, player=player, role=role
        )

    def in_season(self, tournament: Tournament, offset: int = 0) -> None:
        tournament.event.start_date = today() + datetime.timedelta(days=offset)
        tournament.event.save()

    def test_no_rosters_without_season_or_registrations(self) -> None:
        self.assertEqual(self.get()["rosters"], [])
        t = self.make_tournament()
        self.register(t, "P", "DFLT")
        with mock.patch.object(Season, "containing", return_value=None):
            self.assertEqual(self.get()["rosters"], [])
        self.in_season(t)
        self.assertEqual(len(self.get()["rosters"]), 1)

    def test_roster_ordered_by_role_then_name(self) -> None:
        season = self.current_season()
        t = self.make_tournament()
        self.in_season(t, 2)
        for name, role in [
            ("Zed", "DFLT"),
            ("Amy", "DFLT"),
            ("Mia", "MNGR"),
            ("Coa", "COACH"),
            ("Ace", "ACOACH"),
            ("Spi", "SCAP"),
            ("Cap", "CAP"),
        ]:
            self.register(t, name, role)
        roster = self.get()["rosters"][0]
        self.assertEqual(roster["season"], season.label)
        self.assertEqual(roster["tournament_slug"], t.event.slug)
        self.assertEqual(roster["division"], "Mixed")
        self.assertEqual(roster["start_date"], t.event.start_date.isoformat())
        self.assertEqual(
            [(p["full_name"], p["role"]) for p in roster["players"]],
            [
                ("Cap Z", "CAP"),
                ("Spi Z", "SCAP"),
                ("Amy Z", "DFLT"),
                ("Zed Z", "DFLT"),
                ("Coa Z", "COACH"),
                ("Ace Z", "ACOACH"),
                ("Mia Z", "MNGR"),
            ],
        )

    def test_roster_uses_newest_non_draft_tournament_in_season(self) -> None:
        self.current_season()
        old = self.make_tournament()
        self.in_season(old, -3)
        new = self.make_tournament()
        self.in_season(new, 3)
        draft = self.make_tournament(status="DFT")
        self.in_season(draft, 4)
        outside = self.make_tournament()
        self.in_season(outside, 900)
        for t in (old, new, draft, outside):
            self.register(t, "P", "DFLT")
        rosters = self.get()["rosters"]
        self.assertEqual([r["tournament_slug"] for r in rosters], [new.event.slug])

    def test_one_roster_per_division_newest_first(self) -> None:
        self.current_season()
        plan = [("MXD", -5, "a"), ("MXD", -2, "b"), ("OPN", -1, "c"), ("WMN", -3, "d")]
        made = {}
        for division, offset, name in plan:
            t = self.make_tournament()
            t.event.type = division
            self.in_season(t, offset)
            self.register(t, name, "DFLT")
            made[name] = t
        rosters = self.get()["rosters"]
        self.assertEqual(
            [(r["division"], r["tournament_slug"]) for r in rosters],
            [
                ("Opens", made["c"].event.slug),
                ("Mixed", made["b"].event.slug),
                ("Womens", made["d"].event.slug),
            ],
        )
        self.assertEqual([p["full_name"] for p in rosters[1]["players"]], ["b Z"])
        Registration.objects.filter(event=made["b"].event).update(is_playing=False)
        self.assertEqual([p["is_playing"] for p in self.get()["rosters"][1]["players"]], [False])

    def nationals(
        self,
        days_ago: int,
        ranks: dict[Team, int],
        status: str = "COM",
        skill: str | None = None,
        division: str = "MXD",
        title: str | None = None,
        **tags: Any,
    ) -> Tournament:
        self.n += 1
        event = create_event(title or f"Nationals {self.n}")
        event.start_date = today() - datetime.timedelta(days=days_ago)
        event.end_date = event.start_date + datetime.timedelta(days=2)
        event.stage, event.type, event.skill_division = "Nationals", division, skill
        event.level = tags.pop("level", "Club")
        for field, value in tags.items():
            setattr(event, field, value)
        event.save()
        return Tournament.objects.create(
            event=event,
            status=status,
            current_seeding={str(pos): team.id for team, pos in ranks.items()},
        )

    def rankings(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = self.get()["rankings"]
        return result

    def test_ranking_fields(self) -> None:
        t = self.nationals(10, {self.rival: 1, self.t: 4}, title="National Cup")
        self.assertEqual(
            self.rankings(),
            [
                {
                    "rank": 4,
                    "division": "Mixed",
                    "label": "Mixed",
                    "tier": None,
                    "tournament_slug": t.event.slug,
                    "tournament_title": "National Cup",
                    "year": t.event.start_date.year,
                }
            ],
        )

    def test_split_edition_gives_tier(self) -> None:
        self.nationals(10, {self.t: 2}, skill="Elite")
        self.nationals(9, {self.rival: 1}, skill="Challenger")
        self.assertEqual([(r["rank"], r["tier"]) for r in self.rankings()], [(2, "Elite")])

    def test_team_only_in_challenger_gets_challenger_tier(self) -> None:
        self.nationals(10, {self.rival: 1}, skill="Elite")
        self.nationals(9, {self.t: 1}, skill="Challenger")
        self.assertEqual([r["tier"] for r in self.rankings()], ["Challenger"])

    def test_single_tier_edition_has_no_tier(self) -> None:
        self.nationals(10, {self.t: 1}, skill="Elite")
        self.assertIsNone(self.rankings()[0]["tier"])

    def test_only_latest_edition_counts(self) -> None:
        self.nationals(500, {self.t: 1})
        self.nationals(100, {self.t: 5})
        self.assertEqual([r["rank"] for r in self.rankings()], [5])
        self.nationals(20, {self.rival: 1})
        self.assertEqual(self.rankings(), [])

    def test_thirty_day_grouping(self) -> None:
        self.nationals(41, {self.t: 2}, skill="Elite")
        self.nationals(10, {self.rival: 1}, skill="Challenger")
        self.assertEqual(self.rankings(), [])
        self.nationals(35, {self.t: 3}, skill="Elite")
        self.assertEqual([(r["rank"], r["tier"]) for r in self.rankings()], [(3, "Elite")])

    def test_recency_cutoff(self) -> None:
        self.nationals(549, {self.t: 1})
        self.assertEqual(self.rankings(), [])
        self.nationals(548, {self.t: 2}, division="OPN")
        self.assertEqual([r["rank"] for r in self.rankings()], [2])

    def test_label_qualifiers(self) -> None:
        self.nationals(10, {self.t: 1}, division="OPN", surface="Beach")
        self.nationals(10, {self.t: 1}, division="MXD", age="Masters")
        self.nationals(10, {self.t: 1}, division="WMN", is_adaptive=True)
        self.nationals(10, {self.t: 1}, division="WMN", age="U18", surface="Beach")
        self.nationals(10, {self.t: 1}, division="OPN", age="Open", surface="Grass")
        self.assertEqual(
            [r["label"] for r in self.rankings()],
            ["Masters Mixed", "Beach Opens", "Opens", "Beach U18 Womens", "Wheelchair Womens"],
        )

    def test_null_tags_group_with_defaults(self) -> None:
        self.nationals(17, {self.rival: 1}, skill="Elite", age=None, surface=None)
        self.nationals(10, {self.t: 2}, skill="Challenger", age="Open", surface="Grass")
        self.assertEqual([(r["rank"], r["tier"]) for r in self.rankings()], [(2, "Challenger")])

    def test_non_numeric_seeding_key_is_skipped(self) -> None:
        t = self.nationals(10, {self.t: 1})
        t.current_seeding = {"x": self.t.id, "2": self.t.id}
        t.save()
        self.assertEqual([r["rank"] for r in self.rankings()], [2])

    def test_one_badge_per_category_keeps_best_rank(self) -> None:
        self.nationals(12, {self.t: 4})
        self.nationals(10, {self.t: 2})
        self.assertEqual([r["rank"] for r in self.rankings()], [2])

    def test_tier_event_just_outside_recency_still_groups(self) -> None:
        self.nationals(560, {self.rival: 1}, skill="Elite")
        self.nationals(540, {self.t: 1}, skill="Challenger")
        self.assertEqual([r["tier"] for r in self.rankings()], ["Challenger"])

    def test_ranking_order(self) -> None:
        self.nationals(10, {self.t: 3}, division="WMN")
        self.nationals(10, {self.t: 3}, division="OPN")
        self.nationals(10, {self.t: 1}, division="WMN", surface="Beach")
        self.nationals(10, {self.t: 3}, division="MXD")
        self.assertEqual(
            [(r["rank"], r["division"]) for r in self.rankings()],
            [(1, "Womens"), (3, "Mixed"), (3, "Opens"), (3, "Womens")],
        )

    def test_unfinished_and_non_nationals_ignored(self) -> None:
        self.nationals(10, {self.t: 1}, status="DFT")
        self.nationals(10, {self.t: 1}, status="SCH")
        self.nationals(10, {self.t: 1}, status="LIV")
        other = self.nationals(10, {self.t: 1})
        other.event.stage = "Regionals"
        other.event.save()
        self.assertEqual(self.rankings(), [])

    def stats(self, match: Match) -> MatchStats:
        return MatchStats.objects.create(
            match=match,
            tournament=match.tournament,
            initial_possession=self.t,
            current_possession=self.rival,
        )

    def add_event(
        self, stats: MatchStats, kind: str, team: Team | None = None, **who: Player | None
    ) -> None:
        MatchEvent.objects.create(stats=stats, team=team or self.t, type=kind, **who)

    def named(self, first: str) -> Player:
        self.n += 1
        user = User.objects.create(username=f"n{self.n}", first_name=first, last_name="L")
        return Player.objects.create(user=user, date_of_birth="2000-01-01")

    def test_leaders(self) -> None:
        amy, bob, cat, dan, eve = (self.named(n) for n in ("Amy", "Bob", "Cat", "Dan", "Eve"))
        stats = self.stats(self.play((15, 10)))
        for scorer, assister, times in [(amy, bob, 3), (cat, amy, 3), (bob, cat, 1), (dan, eve, 1)]:
            for _ in range(times):
                self.add_event(stats, "SC", scored_by=scorer, assisted_by=assister)
        self.add_event(stats, "BL", block_by=eve)
        self.add_event(stats, "SC", team=self.rival, scored_by=eve, assisted_by=eve)
        self.add_event(stats, "SC", scored_by=None)
        leaders = self.get()["leaders"]
        goals = [(x["player"]["full_name"], x["value"]) for x in leaders["goals"]]
        self.assertEqual(goals, [("Amy L", 3), ("Cat L", 3), ("Bob L", 1)])
        assists = [(x["player"]["full_name"], x["value"]) for x in leaders["assists"]]
        self.assertEqual(assists, [("Amy L", 3), ("Bob L", 3), ("Cat L", 1)])
        self.assertEqual(
            [(x["player"]["slug"], x["value"]) for x in leaders["blocks"]], [(eve.slug, 1)]
        )
        self.assertEqual(leaders["mvp"], [])

    def test_leaders_ignore_draft_tournaments(self) -> None:
        draft = self.make_tournament(status="DFT")
        stats = self.stats(self.play((15, 10), tournament=draft))
        self.add_event(stats, "SC", scored_by=self.named("Amy"))
        self.assertEqual(self.get()["leaders"]["goals"], [])

    def test_mvp_msp_come_from_this_sides_received_scores(self) -> None:
        ours, theirs = self.named("Ours"), self.named("Theirs")

        def nominated(mvp: Player, msp: Player) -> SpiritScore:
            s = self.spirit()
            s.mvp_v2, s.msp_v2 = mvp, msp
            s.save()
            return s

        self.play(
            (15, 10),
            spirit_score_team_1=nominated(ours, ours),
            spirit_score_team_2=nominated(theirs, theirs),
        )
        self.play(
            (15, 10),
            home=False,
            spirit_score_team_1=nominated(theirs, theirs),
            spirit_score_team_2=nominated(ours, ours),
        )
        leaders = self.get()["leaders"]
        for key in ("mvp", "msp"):
            self.assertEqual(
                [(x["player"]["slug"], x["value"]) for x in leaders[key]], [(ours.slug, 2)]
            )

    def test_leader_with_deleted_player_is_skipped(self) -> None:
        gone = self.named("Gone")
        s = self.spirit()
        s.mvp_v2 = gone
        s.save()
        self.play((15, 10), spirit_score_team_1=s)
        gone.delete()
        self.assertEqual(self.get()["leaders"]["mvp"], [])

    def test_no_personal_data(self) -> None:
        self.t.admins.add(self.make_player().user)
        self.register(self.tournament, "Pii", "CAP")
        self.play((15, 10), spirit_score_team_1=self.spirit(), spirit_score_team_2=self.spirit())
        self.assert_no_personal_data(f"/api/team-profile/{self.t.slug}")
        body = json.dumps(self.get())
        self.assertNotIn("player1@example.com", body)
        self.assertNotIn("username", body)

    def test_queries_dont_grow(self) -> None:
        self.current_season()
        url = f"/api/team-profile/{self.t.slug}"
        self.in_season(self.tournament)
        self.register(self.tournament, "A", "CAP")
        stats = self.stats(self.play((15, 10), spirit_score_team_1=self.spirit()))
        self.add_event(stats, "SC", scored_by=self.named("S"), assisted_by=self.named("T"))

        def grow() -> None:
            self.nationals(5, {self.t: 2}, division="OPN")
            for _ in range(3):
                other = Team.objects.create(name=f"Other {self.n}")
                t = self.make_tournament()
                self.register(t, "B", "DFLT")
                for _ in range(2):
                    s = self.stats(
                        self.play(
                            (15, 10),
                            opponent=other,
                            tournament=t,
                            spirit_score_team_2=self.spirit(),
                        )
                    )
                    self.add_event(s, "BL", block_by=self.named("Blk"))
                    self.film(s.match, status="completed", duration_s=3600)
                tagged = Video.objects.create(youtube_id=f"t{self.n:010d}", event=t.event)
                tagged.teams.add(self.t)

        self.assert_constant(url, grow)

    def test_slugless_player_and_case_insensitive_ties(self) -> None:
        lower, upper = self.named("bob"), self.named("Zed")
        Player.objects.filter(pk=lower.pk).update(slug=None)
        stats = self.stats(self.play((15, 10)))
        for p in (upper, lower):
            self.add_event(stats, "SC", scored_by=p)
        goals = self.get()["leaders"]["goals"]
        self.assertEqual([x["player"]["slug"] for x in goals], [None, upper.slug])

    def film(self, match: Match, **fields: Any) -> Video:
        self.n += 1
        video = Video.objects.create(youtube_id=f"v{self.n:010d}", title=f"V{self.n}", **fields)
        VideoLink.objects.create(video=video, match=match, source="auto")
        return video

    def test_videos_by_match_newest_first(self) -> None:
        start = now()
        old = self.play((15, 10), minutes=10)
        old.pool = self.pool
        old.save()
        first = self.film(old, status="completed", duration_s=3600, actual_start=start)
        second = self.film(
            old,
            status="completed",
            duration_s=3600,
            actual_start=start + datetime.timedelta(hours=1),
        )
        self.film(old, hidden=True)
        new = self.play((9, 15), home=False, minutes=500, status="SCH")
        new.name = "Finals"
        new.save()
        live = self.film(new, status="live", actual_start=start)
        draft = self.make_tournament(status="DFT")
        self.film(self.play((15, 0), tournament=draft))
        stranger = Team.objects.create(name="Stranger")
        theirs = self.play((15, 0))
        theirs.team_1 = stranger
        theirs.save()
        self.film(theirs)

        videos = self.get()["videos"]
        self.assertEqual(
            [[v["id"] for v in m["videos"]] for m in videos],
            [[live.id], [first.id, second.id]],
        )
        latest, earlier = videos
        self.assertEqual(latest["opponent"]["id"], self.rival.id)
        self.assertEqual(latest["stage"], "Finals")
        self.assertIsNone(latest["score_for"])
        self.assertEqual(latest["videos"][0]["status"], "live")
        self.assertEqual((earlier["stage"], earlier["score_for"]), ("Pool A", 15))
        self.assertEqual(earlier["score_against"], 10)
        self.assertEqual(earlier["tournament_slug"], self.event.slug)
        self.assertEqual(earlier["tournament_title"], self.event.title)
        self.assertEqual(earlier["videos"][0]["watch_url"], first.watch_url)
        VideoLink.objects.filter(video=first).update(start_s=600)
        self.assertEqual(
            self.get()["videos"][1]["videos"][0]["watch_url"], f"{first.watch_url}&t=600s"
        )

    def test_video_stage_names_the_bracket(self) -> None:
        match = self.play((15, 10))
        match.bracket = self.bracket
        match.save()
        self.film(match, status="completed", duration_s=3600)
        self.assertEqual(self.get()["videos"][0]["stage"], "Bracket 1\u20138")

    def test_tagged_videos_without_a_match(self) -> None:
        start = now()
        linked = self.film(self.play((15, 10)), actual_start=start)
        old = Video.objects.create(
            youtube_id="old0000001",
            title="Pitch 2: Gujarat VS Uttar Pradesh",
            event=self.event,
            kind="match",
            published_at=start - datetime.timedelta(days=900),
        )
        kupa = Video.objects.create(
            youtube_id="kupa000001",
            title="KUPA Wild Five | Finals",
            event_name="KUPA Wild Five 2023",
            published_at=start - datetime.timedelta(days=1000),
        )
        hidden = Video.objects.create(youtube_id="hidden0001", hidden=True)
        theirs = self.make_tournament(teams=False)
        elsewhere = Video.objects.create(
            youtube_id="else000001",
            event=theirs.event,
            published_at=start - datetime.timedelta(days=1100),
        )
        draft = self.make_tournament(status="DFT", teams=False)
        in_draft = Video.objects.create(youtube_id="draft00001", tournament=draft)
        draft_event = Video.objects.create(youtube_id="draft00002", event=draft.event)
        for video in (linked, old, kupa, elsewhere, hidden, in_draft, draft_event):
            video.teams.add(self.t)
        Video.objects.create(youtube_id="stranger01")  # not the team's

        videos = self.get()["videos"]
        self.assertEqual(
            [[v["id"] for v in m["videos"]] for m in videos],
            [[linked.id], [old.id], [kupa.id], [elsewhere.id]],
        )
        self.assertIsNone(videos[0]["title"])
        _, tagged, other, not_played = videos
        self.assertEqual(tagged["title"], old.title)
        self.assertEqual(tagged["tournament_title"], self.event.title)
        # The team played this tournament: the video goes in its history card.
        self.assertEqual(tagged["tournament_slug"], self.event.slug)
        # A Hub tournament the team didn't play has no card for it.
        self.assertIsNone(not_played["tournament_slug"])
        self.assertIsNone(tagged["opponent"])
        self.assertEqual(other["tournament_title"], "KUPA Wild Five 2023")

    def test_no_videos(self) -> None:
        self.play((15, 10))
        self.assertEqual(self.get()["videos"], [])
