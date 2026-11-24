import datetime
import random
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from server.accreditation.models import Accreditation
from server.core.models import Player, Team
from server.election.models import Election, RankedVote
from server.home import facts
from server.home.champions import latest_champions
from server.home.cities import city_label, normalise_city, state_code_for
from server.home.facts import fact_batch, final_between, wrapped_year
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
from server.wrapped.models import PlayerWrapped
from server.wrapped.stats import player_year_stats

User = get_user_model()


def make_player(email: str, first_name: str) -> Player:
    user = User.objects.create(
        username=email, email=email, first_name=first_name, last_name="Player"
    )
    return Player.objects.create(
        user=user,
        date_of_birth=datetime.date(1990, 1, 1),
        gender=Player.GenderTypes.MALE,
        match_up=Player.MatchupTypes.MALE,
        city="Test City",
    )


class TestWrappedStats(TestCase):
    def test_player_year_stats_matches_command(self) -> None:
        player = make_player("testplayer@example.com", "Test")
        teammate = make_player("teammate@example.com", "Teammate")
        team = Team.objects.create(name="Test Team")
        opponent = Team.objects.create(name="Opponent Team")
        event = Event.objects.create(
            title="Test Tournament 2024",
            start_date=datetime.date(2024, 6, 1),
            end_date=datetime.date(2024, 6, 3),
            team_registration_start_date=datetime.date(2024, 5, 1),
            team_registration_end_date=datetime.date(2024, 5, 15),
            player_registration_start_date=datetime.date(2024, 5, 16),
            player_registration_end_date=datetime.date(2024, 5, 30),
        )
        tournament = Tournament.objects.create(event=event)
        tournament.teams.add(team, opponent)
        Registration.objects.create(event=event, team=team, player=player)

        stats = []
        for day in (1, 2):
            match = Match.objects.create(
                tournament=tournament,
                team_1=team,
                team_2=opponent,
                time=datetime.datetime(2024, 6, day, 10, 0, 0, tzinfo=datetime.UTC),
                status=Match.Status.COMPLETED,
                placeholder_seed_1=1,
                placeholder_seed_2=2,
                sequence_number=day,
            )
            stats.append(
                MatchStats.objects.create(
                    match=match,
                    tournament=tournament,
                    initial_possession=team,
                    current_possession=team,
                    status=MatchStats.Status.COMPLETED,
                )
            )
            if day == 1:
                match.spirit_score_team_1 = SpiritScore.objects.create(
                    rules=5, fouls=5, fair=5, positive=5, communication=5, total=25, mvp_v2=player
                )
                match.save()

        score = MatchEvent.EventType.SCORE
        offense = MatchEvent.Mode.OFFENSE
        for stat, scorer, assister in [
            (stats[0], player, teammate),
            (stats[0], player, None),
            (stats[0], teammate, player),
            (stats[1], player, teammate),
            (stats[1], teammate, player),
        ]:
            MatchEvent.objects.create(
                stats=stat,
                team=team,
                type=score,
                scored_by=scorer,
                assisted_by=assister,
                started_on=offense,
            )
        MatchEvent.objects.create(
            stats=stats[0],
            team=team,
            type=MatchEvent.EventType.BLOCK,
            block_by=player,
            started_on=MatchEvent.Mode.DEFENSE,
        )

        result = player_year_stats(player, 2024)

        self.assertEqual(result["total_scores"], 3)
        self.assertEqual(result["total_assists"], 2)
        self.assertEqual(result["total_blocks"], 1)
        self.assertEqual(result["match_mvps"], 1)
        self.assertEqual(result["tournaments_played"], 1)
        self.assertEqual(result["total_games"], 2)


class TestCities(SimpleTestCase):
    def test_normalise_city(self) -> None:
        self.assertEqual(normalise_city(" Banglore "), "bengaluru")
        self.assertEqual(normalise_city("New  Delhi"), "delhi")
        self.assertEqual(normalise_city("Pune, Mumbai"), "pune")
        self.assertEqual(normalise_city("Pune/Mumbai"), "pune")
        self.assertEqual(normalise_city("Chandigarh"), "chandigarh")
        self.assertEqual(normalise_city("Puducherry"), "puducherry")
        self.assertEqual(normalise_city("Delhi"), "delhi")
        self.assertIsNone(normalise_city("Karnataka"))
        self.assertIsNone(normalise_city("pan india"))
        self.assertIsNone(normalise_city("  "))
        self.assertIsNone(normalise_city(None))

    def test_city_label(self) -> None:
        self.assertEqual(city_label("bengaluru"), "Bengaluru")

    def test_state_code_for(self) -> None:
        self.assertEqual(state_code_for("karnataka"), "KA")
        self.assertEqual(state_code_for("Delhi"), "DL")
        self.assertIsNone(state_code_for("Yadgir"))


class TestHomeStats(TestCase):
    def make_event(self) -> Event:
        return Event.objects.create(
            title="Nationals 2024",
            start_date=datetime.date(2024, 6, 1),
            end_date=datetime.date(2024, 6, 3),
            team_registration_start_date=datetime.date(2024, 5, 1),
            team_registration_end_date=datetime.date(2024, 5, 15),
            player_registration_start_date=datetime.date(2024, 5, 16),
            player_registration_end_date=datetime.date(2024, 5, 30),
        )

    def test_stats_on_empty_db(self) -> None:
        response = self.client.get("/api/home/stats")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual([tile["value"] for tile in body["tiles"]], [0] * 6)
        self.assertEqual(body["facts"], [])
        self.assertIsNone(body["first_year"])

    def test_tiles_and_first_year(self) -> None:
        for email in ("a@example.com", "b@example.com"):
            player = make_player(email, "P")
            player.state_ut = "KA"
            player.save()
        teams = [
            Team.objects.create(name=f"T{i}", city=city)
            for i, city in enumerate(["Bangalore", "bengaluru", "Karnataka", "Pan India"])
        ]
        event = self.make_event()
        tournament = Tournament.objects.create(event=event)
        for seq, (status, one, two) in enumerate(
            [
                (Match.Status.COMPLETED, 15, 9),
                (Match.Status.YET_TO_FIX, 3, 2),
                (Match.Status.COMPLETED, 0, 0),
            ],
            start=1,
        ):
            Match.objects.create(
                tournament=tournament,
                team_1=teams[0],
                team_2=teams[1],
                time=datetime.datetime(2024, 6, 1, 10, 0, 0, tzinfo=datetime.UTC),
                status=status,
                placeholder_seed_1=1,
                placeholder_seed_2=2,
                sequence_number=seq,
                score_team_1=one,
                score_team_2=two,
            )
        body = self.client.get("/api/home/stats").json()
        self.assertEqual(
            body["tiles"],
            [
                {"value": 2, "label": "players"},
                {"value": 4, "label": "teams"},
                {"value": 1, "label": "city"},
                {"value": 1, "label": "state or UT"},
                {"value": 1, "label": "tournament"},
                {"value": 24, "label": "points played"},
            ],
        )
        self.assertEqual(body["first_year"], 2024)

    def test_tile_labels_are_singular_for_one(self) -> None:
        player = make_player("a@example.com", "P")
        player.state_ut = "KA"
        player.save()
        Team.objects.create(name="T", city="Pune")
        Tournament.objects.create(event=self.make_event())
        labels = [tile["label"] for tile in self.client.get("/api/home/stats").json()["tiles"]]
        self.assertEqual(
            labels,
            ["player", "team", "city", "state or UT", "tournament", "points played"],
        )

    def test_wrapped_year_window(self) -> None:
        player = make_player("w@example.com", "W")
        PlayerWrapped.objects.create(player=player, year=2026)
        for day, expected in [
            (datetime.date(2026, 12, 5), 2026),
            (datetime.date(2027, 1, 10), 2026),
            (datetime.date(2026, 11, 5), None),
        ]:
            with patch("server.home.facts.today", return_value=day):
                self.assertEqual(wrapped_year(), expected)
        PlayerWrapped.objects.all().delete()
        with patch("server.home.facts.today", return_value=datetime.date(2026, 12, 5)):
            self.assertIsNone(wrapped_year())

    def test_fact_batch_drops_empty_and_caps(self) -> None:
        def fact(value: str) -> dict[str, str]:
            return {"family": "f", "value": value, "label": "l", "detail": "d"}

        def family(rng: random.Random) -> list[dict[str, str]]:
            return [fact("0"), fact(""), *[fact(str(n)) for n in range(1, 6)]]

        with patch("server.home.facts.FAMILIES", [family]):
            self.assertEqual(len(fact_batch(random.Random(1), size=3)), 3)  # noqa: S311
            values = {f["value"] for f in fact_batch(random.Random(1))}  # noqa: S311
        self.assertEqual(values, {"1", "2", "3", "4", "5"})


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class TestHomeStatsCache(TestCase):
    def setUp(self) -> None:
        cache.clear()

    def test_second_request_reuses_cached_payload(self) -> None:
        first = self.client.get("/api/home/stats").json()
        make_player("late@example.com", "Late")
        second = self.client.get("/api/home/stats").json()
        self.assertEqual(first["tiles"][0], {"value": 0, "label": "players"})
        self.assertEqual(second, first)


class TestFamilies(TestCase):
    def setUp(self) -> None:
        self.rng = random.Random(1)  # noqa: S311
        self.count = 0

    def tournament(
        self, title: str = "Nationals", year: int = 2024, status: str = Tournament.Status.DRAFT
    ) -> Tournament:
        event = Event.objects.create(
            title=title,
            start_date=datetime.date(year, 6, 1),
            end_date=datetime.date(year, 6, 3),
            team_registration_start_date=datetime.date(year, 5, 1),
            team_registration_end_date=datetime.date(year, 5, 15),
            player_registration_start_date=datetime.date(year, 5, 16),
            player_registration_end_date=datetime.date(year, 5, 30),
        )
        return Tournament.objects.create(event=event, status=status)

    def game(
        self,
        tournament: Tournament,
        one: Team,
        two: Team,
        scores: tuple[int, int] = (15, 10),
        when: datetime.datetime | None = None,
        name: str | None = None,
        spirit: tuple[int, int] | None = None,
    ) -> Match:
        self.count += 1
        match = Match(
            tournament=tournament,
            team_1=one,
            team_2=two,
            status=Match.Status.COMPLETED,
            time=when or datetime.datetime(2024, 6, 1, 10, 0, tzinfo=datetime.UTC),
            name=name,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
            sequence_number=self.count,
            score_team_1=scores[0],
            score_team_2=scores[1],
        )
        if spirit:
            match.spirit_score_team_1 = self.spirit_score(spirit[0])
            match.spirit_score_team_2 = self.spirit_score(spirit[1])
        match.save()
        return match

    def spirit_score(self, total: int) -> SpiritScore:
        return SpiritScore.objects.create(
            rules=2, fouls=2, fair=2, positive=2, communication=2, total=total
        )

    def teams(self, *names: str) -> list[Team]:
        return [Team.objects.create(name=name) for name in names]

    def only(self, family: str) -> list[dict[str, str | None]]:
        return getattr(facts, family)(self.rng)

    def test_family_community(self) -> None:
        woman = make_player("w@example.com", "W")
        woman.gender = Player.GenderTypes.FEMALE
        woman.save()
        make_player("m@example.com", "M")
        Accreditation.objects.create(player=woman, level="STD", date=today(), certificate="c.pdf")
        election = Election.objects.create(
            title="E",
            description="d",
            start_date=datetime.datetime.now(datetime.UTC),
            end_date=datetime.datetime.now(datetime.UTC),
        )
        RankedVote.objects.create(election=election, voter_hash="a")
        got = [(f["value"], f["label"], f["detail"]) for f in self.only("community")]
        self.assertEqual(
            got,
            [
                ("2", "players on Hub", ""),
                ("50%", "of players are women", "Of 2 players on Hub."),
                ("1", "accredited player", "Players with a current WFDF accreditation."),
                ("1", "vote cast", "Across 1 India Ultimate election run on Hub."),
            ],
        )

    def test_community_facts_are_singular_for_one(self) -> None:
        make_player("m@example.com", "M")
        election = Election.objects.create(
            title="E",
            description="d",
            start_date=datetime.datetime.now(datetime.UTC),
            end_date=datetime.datetime.now(datetime.UTC),
        )
        RankedVote.objects.create(election=election, voter_hash="a")
        got = [(f["label"], f["detail"]) for f in self.only("community")]
        self.assertIn(("player on Hub", ""), got)
        self.assertIn(("vote cast", "Across 1 India Ultimate election run on Hub."), got)

    def test_one_game_fact_is_singular(self) -> None:
        a, b = self.teams("A", "B")
        self.game(self.tournament("Old Cup", 2019), a, b)
        (got,) = self.only("first")
        self.assertEqual(got["detail"], "Old Cup. Its only game was scheduled and scored here.")

    def test_women_share_is_only_a_number(self) -> None:
        make_player("m@example.com", "M")
        for item in self.only("community"):
            self.assertEqual(set(item), {"family", "value", "label", "detail", "link"})
            self.assertNotIn("M Player", f"{item}")

    def test_family_first(self) -> None:
        a, b = self.teams("A", "B")
        tournament = self.tournament("Old Cup", 2019)
        self.game(tournament, a, b)
        self.game(tournament, a, b)
        self.tournament("Later", 2022)
        self.assertEqual(
            self.only("first"),
            [
                {
                    "family": "first",
                    "value": "2019",
                    "label": "first tournament run on Hub",
                    "detail": "Old Cup. All 2 games scheduled and scored here.",
                    "link": f"/tournament/{tournament.event.slug}",
                }
            ],
        )

    def test_family_universe(self) -> None:
        a, b = self.teams("Alpha ", "Beta")
        tournament = self.tournament()
        self.game(tournament, a, b, (13, 12), datetime.datetime(2024, 6, 1, tzinfo=datetime.UTC))
        self.game(tournament, a, b, (12, 13), datetime.datetime(2024, 6, 2, tzinfo=datetime.UTC))
        (got,) = self.only("universe")
        self.assertEqual(
            (got["value"], got["label"], got["detail"]),
            ("2", "universe-point games", "The latest: Beta 13\u201312 Alpha, Nationals."),
        )

    def test_universe_needs_winner_on_13(self) -> None:
        a, b = self.teams("A", "B")
        tournament = self.tournament()
        self.game(tournament, a, b, (15, 14))
        self.game(tournament, a, b, (6, 5))
        (got,) = self.only("universe")
        self.assertEqual(got["value"], "1")

    def test_family_rivalry(self) -> None:
        a, b, c = self.teams("A", "B", "C")
        tournament = self.tournament()
        for _ in range(3):
            self.game(tournament, b, a)
        self.game(tournament, a, c)
        with patch.object(self.rng, "randrange", return_value=0):
            (top,) = self.only("rivalry")
        self.assertEqual(
            (top["value"], top["label"], top["detail"]),
            ("3", "meetings", "A v B. No two teams have met more."),
        )
        with patch.object(self.rng, "randrange", return_value=1):
            (second,) = self.only("rivalry")
        self.assertEqual(
            (second["value"], second["detail"]), ("1", "A v C, one of the most-played matchups.")
        )

    def test_rivalry_ties_break_by_name(self) -> None:
        a, b, c, d = self.teams("A", "B", "C", "D")
        tournament = self.tournament()
        for _ in range(2):
            self.game(tournament, d, c)
            self.game(tournament, b, a)
        with patch.object(self.rng, "randrange", return_value=0):
            (top,) = self.only("rivalry")
        self.assertEqual(top["detail"], "A v B. No two teams have met more.")

    def test_family_biggest(self) -> None:
        a, b, c = self.teams("A", "B", "C")
        self.tournament("Small").teams.add(a)
        big = self.tournament("Big")
        big.teams.add(a, b, c)
        (got,) = self.only("biggest")
        self.assertEqual(
            (got["value"], got["label"], got["detail"], got["link"]),
            (
                "3",
                "teams at one tournament",
                "Big, the biggest field yet.",
                f"/tournament/{big.event.slug}",
            ),
        )

    def test_family_busiest(self) -> None:
        a, b = self.teams("A", "B")
        tournament = self.tournament()
        late = datetime.datetime(2024, 6, 1, 20, 0, tzinfo=datetime.UTC)  # 2 Jun in India
        for _ in range(2):
            self.game(tournament, a, b, when=late)
        self.game(tournament, a, b, when=datetime.datetime(2024, 6, 1, 5, 0, tzinfo=datetime.UTC))
        (got,) = self.only("busiest")
        self.assertEqual(
            (got["value"], got["label"], got["detail"]),
            ("2", "games in one day", "2 Jun 2024, the busiest day yet."),
        )

    def test_family_regulars(self) -> None:
        a, b = self.teams("Alpha ", "B")
        for title in ("One", "Two"):
            self.tournament(title).teams.add(a, b)
        self.tournament("Three").teams.add(a)
        (got,) = self.only("regulars")
        self.assertEqual(
            (got["value"], got["label"], got["detail"]),
            ("3", "tournaments", "Alpha. More than any other team."),
        )

    def finished(self, title: str, with_final: bool) -> list[Team]:
        teams = self.teams(*(f"{title}{n}" for n in "1234"))
        tournament = self.tournament(title, status=Tournament.Status.COMPLETED)
        tournament.teams.add(*teams)
        tournament.current_seeding = {"1": teams[0].id, "2": teams[1].id}
        tournament.save()
        if with_final:
            self.game(tournament, teams[1], teams[0], (11, 15), name="Final")
        return teams

    def test_family_spotlight(self) -> None:
        self.finished("Cup", True)
        self.finished("Bowl", False)
        got = {f["label"]: f["detail"] for f in self.only("spotlight")}
        self.assertEqual(
            got,
            {
                "teams at Cup": "Cup1 won, 15\u201311 over Cup2.",
                "teams at Bowl": "Bowl1 won.",
            },
        )

    def test_spotlight_skips_two_team_tournaments(self) -> None:
    def test_spotlight_with_string_seeding_ids_keeps_winner_first(self) -> None:
        teams = self.finished("Cup", False)
        tournament = Tournament.objects.get(event__title="Cup")
        tournament.current_seeding = {"1": str(teams[0].id), "2": str(teams[1].id)}
        tournament.save()
        self.game(tournament, teams[0], teams[1], (15, 11), name="Final")
        (got,) = self.only("spotlight")
        self.assertEqual(got["detail"], "Cup1 won, 15\u201311 over Cup2.")

        a, b = self.teams("A", "B")
        tournament = self.tournament(status=Tournament.Status.COMPLETED)
        tournament.teams.add(a, b)
        self.assertEqual(self.only("spotlight"), [])

    def test_family_city(self) -> None:
        for city, n in [("Pune", 3), ("Mumbai", 4), ("Bangalore", 5), ("Goa", 2)]:
            for i in range(n):
                Team.objects.create(name=f"{city}{i}", city=city)
        got = {f["label"]: (f["value"], f["detail"]) for f in self.only("city")}
        self.assertEqual(
            got,
            {
                "teams in Bengaluru": ("5", "The most of any city on Hub."),
                "teams in Mumbai": ("4", "Second only to Bengaluru."),
                "teams in Pune": ("3", "3rd most of any city on Hub."),
            },
        )

    def test_family_this_year(self) -> None:
        a, b, c = self.teams("A", "B", "C")
        tournament = self.tournament(year=2026)
        when = datetime.datetime(2026, 3, 1, 10, tzinfo=datetime.UTC)
        self.game(tournament, a, b, when=when)
        self.game(tournament, a, c, when=when)
        self.game(tournament, a, c)
        with patch("server.home.facts.today", return_value=datetime.date(2026, 11, 24)):
            (got,) = self.only("this_year")
        self.assertEqual(
            (got["value"], got["label"], got["detail"]),
            ("2", "games in 2026", "3 teams so far, and counting."),
        )

    def spirit_games(self, one: Team, two: Team, totals: tuple[int, int], n: int) -> None:
        tournament = self.tournament(f"S{one.name}{two.name}", 2026)
        when = datetime.datetime(2026, 3, 1, 10, tzinfo=datetime.UTC)
        for _ in range(n):
            self.game(tournament, one, two, when=when, spirit=totals)

    def test_family_spirit(self) -> None:
        a, b, c = self.teams("Alpha ", "B", "C")
        self.spirit_games(a, b, (12, 8), 10)
        self.spirit_games(c, b, (20, 9), 9)
        with patch("server.home.facts.today", return_value=datetime.date(2026, 11, 24)):
            (got,) = self.only("spirit")
        self.assertEqual(
            (got["value"], got["label"], got["detail"]),
            ("12.0", "Spirit average", "Alpha, the best this year."),
        )

    def test_spirit_ignores_zero_totals(self) -> None:
        a, b = self.teams("A", "B")
        self.spirit_games(a, b, (10, 0), 10)
        with patch("server.home.facts.today", return_value=datetime.date(2026, 11, 24)):
            (got,) = self.only("spirit")
        self.assertEqual(got["detail"], "A, the best this year.")
        self.assertEqual(got["value"], "10.0")

    def test_family_on_this_day(self) -> None:
        a, b = self.teams("Alpha ", "Beta")
        tournament = self.tournament("Nationals", 2023)
        when = datetime.datetime(2023, 11, 24, 10, tzinfo=datetime.UTC)
        self.game(tournament, a, b, (15, 12), when, name="Semifinal")
        self.game(tournament, a, b, (14, 15), when, name="Final")
        with patch("server.home.facts.today", return_value=datetime.date(2026, 11, 24)):
            (got,) = self.only("on_this_day")
        self.assertEqual(
            (got["value"], got["label"], got["detail"]),
            (
                "15\u201314",
                "on this day in 2023",
                "Beta beat Alpha in the Nationals final.",
            ),
        )

    def test_on_this_day_empty_without_a_final(self) -> None:
        a, b = self.teams("A", "B")
        when = datetime.datetime(2023, 11, 24, 10, tzinfo=datetime.UTC)
        self.game(self.tournament(), a, b, when=when, name="Pool A")
        with patch("server.home.facts.today", return_value=datetime.date(2026, 11, 24)):
            self.assertEqual(self.only("on_this_day"), [])

    def test_final_between(self) -> None:
        a, b, c = self.teams("A", "B", "C")
        tournament = self.tournament()
        self.game(tournament, a, c, name="Final")
        final = self.game(tournament, b, a, name="Final")
        self.assertEqual(final_between(tournament, a.id, b.id), final)
        self.assertIsNone(final_between(tournament, b.id, c.id))

    def test_every_family_is_empty_on_empty_db(self) -> None:
        for family in facts.FAMILIES:
            if family is not facts.community:
                self.assertEqual(family(self.rng), [], family.__name__)
        self.assertEqual(len(facts.FAMILIES), 12)

    def test_no_women_share_without_women(self) -> None:
        make_player("m@example.com", "M")
        self.assertNotIn("of players are women", [f["label"] for f in self.only("community")])

    def test_universe_counts_games_without_a_time(self) -> None:
        a, b = self.teams("A", "B")
        game = self.game(self.tournament(), a, b, (13, 12))
        Match.objects.filter(id=game.id).update(time=None)
        (got,) = self.only("universe")
        self.assertEqual(got["value"], "1")
        self.assertEqual(got["detail"], "Won by a single point at 13\u201312 or later.")

    def test_spirit_threshold_counts_games_played(self) -> None:
        a, b = self.teams("A", "B")
        tournament = self.tournament("T", 2026)
        when = datetime.datetime(2026, 3, 1, 10, tzinfo=datetime.UTC)
        for n in range(10):
            self.game(tournament, a, b, when=when, spirit=None if n else (14, 9))
        with patch("server.home.facts.today", return_value=datetime.date(2026, 11, 24)):
            (got,) = self.only("spirit")
        self.assertEqual(got["value"], "14.0")

    def test_new_year_uses_india_date(self) -> None:
        a, b = self.teams("A", "B")
        tournament = self.tournament(year=2026)
        self.game(
            tournament, a, b, when=datetime.datetime(2025, 12, 31, 19, 30, tzinfo=datetime.UTC)
        )
        with patch("server.home.facts.today", return_value=datetime.date(2026, 3, 1)):
            (got,) = self.only("this_year")
        self.assertEqual(got["value"], "1")


class TestChampions(TestCase):
    def finished(
        self, title: str, day: int, names: tuple[str, ...] = ("A", "B", "C", "D")
    ) -> tuple[Tournament, list[Team]]:
        event = Event.objects.create(
            title=title,
            location="Pune, Maharashtra",
            start_date=datetime.date(2024, 6, 1),
            end_date=datetime.date(2024, 6, day),
            team_registration_start_date=datetime.date(2024, 5, 1),
            team_registration_end_date=datetime.date(2024, 5, 15),
            player_registration_start_date=datetime.date(2024, 5, 16),
            player_registration_end_date=datetime.date(2024, 5, 30),
        )
        teams = [Team.objects.create(name=f"{n}{title}") for n in names]
        tournament = Tournament.objects.create(
            event=event,
            status=Tournament.Status.COMPLETED,
            current_seeding={str(i): t.id for i, t in enumerate(teams, 1)},
        )
        tournament.teams.add(*teams)
        return tournament, teams

    def final(self, tournament: Tournament, one: Team, two: Team, scores: tuple[int, int]) -> None:
        Match.objects.create(
            tournament=tournament,
            team_1=one,
            team_2=two,
            name="Final",
            status=Match.Status.COMPLETED,
            time=datetime.datetime(2024, 6, 3, 10, tzinfo=datetime.UTC),
            placeholder_seed_1=1,
            placeholder_seed_2=2,
            sequence_number=1,
            score_team_1=scores[0],
            score_team_2=scores[1],
        )

    def test_champions_empty(self) -> None:
        self.assertEqual(latest_champions(), [])

    def test_latest_three_finished_newest_first(self) -> None:
        for day in (2, 5, 3, 4):
            self.finished(f"T{day}", day)
        got = latest_champions()
        self.assertEqual([c["title"] for c in got], ["T5", "T4", "T3"])
        self.assertEqual(got[0]["city"], "Pune")
        self.assertEqual(got[0]["team_count"], 4)

    def test_two_team_tournament_skipped(self) -> None:
        self.finished("Small", 3, ("A", "B"))
        self.assertEqual(latest_champions(), [])

    def test_final_is_winner_first(self) -> None:
        tournament, (one, two, *_) = self.finished("T", 3)
        self.final(tournament, one, two, (10, 11))
        (got,) = latest_champions()
        self.assertEqual(got["final"], [11, 10])

    def test_round_robin_has_no_final(self) -> None:
        self.finished("T", 3)
        (got,) = latest_champions()
        self.assertIsNone(got["final"])
        self.assertEqual(got["second"]["name"], "BT")

    def test_names_trimmed(self) -> None:
        _, (one, *_) = self.finished("T", 3)
        Team.objects.filter(id=one.id).update(name="Gk Psychos ")
        (got,) = latest_champions()
        self.assertEqual(got["first"]["name"], "Gk Psychos")

    def test_missing_places_and_spirit(self) -> None:
        tournament, teams = self.finished("T", 3)
        tournament.current_seeding = {"1": teams[0].id, "3": 999999}
        tournament.spirit_ranking = [{"rank": 1, "team_id": teams[3].id}]
        tournament.save()
        (got,) = latest_champions()
        self.assertIsNone(got["second"])
        self.assertIsNone(got["third"])
        self.assertEqual(got["spirit"]["name"], "DT")

    def test_skips_newest_without_champion_and_still_fills(self) -> None:
        for day in (2, 3, 4):
            self.finished(f"T{day}", day)
        empty, _ = self.finished("Empty", 5)
        Tournament.objects.filter(id=empty.id).update(current_seeding={})
        self.assertEqual([c["title"] for c in latest_champions()], ["T4", "T3", "T2"])

    def test_malformed_json_gives_none(self) -> None:
        tournament, teams = self.finished("T", 3)
        tournament.current_seeding = {"1": teams[0].id, "2": "abc", "3": None}
        tournament.spirit_ranking = ["oops"]
        tournament.save()
        (got,) = latest_champions()
        self.assertIsNone(got["second"])
        self.assertIsNone(got["third"])
        self.assertIsNone(got["spirit"])

    def test_route_is_public_with_iso_date(self) -> None:
        self.finished("T", 3)
        response = self.client.get("/api/home/champions")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["end_date"], "2024-06-03")
