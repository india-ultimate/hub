import datetime
import json
import random
from typing import Any
from unittest.mock import MagicMock, patch

import requests
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from server.accreditation.models import Accreditation
from server.core.cities import city_label, clean_team_city, normalise_city, state_code_for
from server.core.models import Player, Team
from server.election.models import Election, RankedVote
from server.home import facts
from server.home.champions import latest_champions
from server.home.facts import fact_batch, final_between, wrapped_year
from server.home.leaders import build_leaders
from server.home.teams import facets as team_facet_counts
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
from server.wrapped.stats import get_player_matches, player_year_stats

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


class TestWrappedStatsQueries(TestCase):
    def season(self, matches: int, tag: str, tournaments: int = 1) -> tuple[dict[str, Any], int]:
        player = make_player(f"p{tag}@example.com", "Pat")
        other = make_player(f"o{tag}@example.com", "Oli")
        team = Team.objects.create(name=f"Team {tag}")
        opponent = Team.objects.create(name=f"Opp {tag}")
        event = Event.objects.create(
            title=f"Cup {tag}",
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
        for extra in range(tournaments - 1):
            more = Event.objects.create(
                title=f"Cup {tag} {extra}",
                start_date=datetime.date(2024, 7, 1),
                end_date=datetime.date(2024, 7, 3),
                team_registration_start_date=datetime.date(2024, 5, 1),
                team_registration_end_date=datetime.date(2024, 5, 15),
                player_registration_start_date=datetime.date(2024, 5, 16),
                player_registration_end_date=datetime.date(2024, 5, 30),
            )
            Tournament.objects.create(event=more).teams.add(team)
            Registration.objects.create(event=more, team=team, player=player)

        def sheet(mvp: Player, msp: Player) -> SpiritScore:
            return SpiritScore.objects.create(
                rules=5,
                fouls=5,
                fair=5,
                positive=5,
                communication=5,
                total=25,
                mvp_v2=mvp,
                msp_v2=msp,
            )

        for n in range(matches):
            match = Match.objects.create(
                tournament=tournament,
                team_1=team,
                team_2=opponent,
                time=datetime.datetime(2024, 6, 1, 8 + n, tzinfo=datetime.UTC),
                status=Match.Status.COMPLETED,
                placeholder_seed_1=1,
                placeholder_seed_2=2,
                sequence_number=n + 1,
                spirit_score_team_1=sheet(player, other),
                spirit_score_team_2=sheet(player, player),
                self_spirit_score_team_1=sheet(other, player),
                self_spirit_score_team_2=sheet(other, other),
            )
            stat = MatchStats.objects.create(
                match=match,
                tournament=tournament,
                initial_possession=team,
                current_possession=team,
                status=MatchStats.Status.COMPLETED,
            )
            for scorer, assister in [(player, other), (other, player)]:
                MatchEvent.objects.create(
                    stats=stat,
                    team=team,
                    type=MatchEvent.EventType.SCORE,
                    scored_by=scorer,
                    assisted_by=assister,
                    started_on=MatchEvent.Mode.OFFENSE,
                )
        with CaptureQueriesContext(connection) as queries:
            result = player_year_stats(player, 2024)
        return result, len(queries)

    def test_query_count_does_not_grow_with_matches(self) -> None:
        few, few_queries = self.season(2, "a")
        many, many_queries = self.season(6, "b")
        self.assertEqual((2, 2), (few["match_mvps"], few["match_msps"]))
        self.assertEqual((6, 6), (many["match_mvps"], many["match_msps"]))
        self.assertEqual(6, many["total_scores"])
        self.assertEqual(few_queries, many_queries)

    def test_query_count_does_not_grow_with_registrations(self) -> None:
        _, one = self.season(2, "c", tournaments=1)
        three_result, three = self.season(2, "d", tournaments=3)
        self.assertEqual(3, three_result["tournaments_played"])
        self.assertEqual(one, three)

    def test_matches_follow_the_team_registered_for_each_tournament(self) -> None:
        player = make_player("switch@example.com", "Sam")
        first, second, rival = (Team.objects.create(name=f"Switch {n}") for n in "ABC")
        played = []
        for month, team, other in [(6, first, second), (7, second, first)]:
            event = Event.objects.create(
                title=f"Switch Cup {month}",
                start_date=datetime.date(2024, month, 1),
                end_date=datetime.date(2024, month, 3),
                team_registration_start_date=datetime.date(2024, 5, 1),
                team_registration_end_date=datetime.date(2024, 5, 15),
                player_registration_start_date=datetime.date(2024, 5, 16),
                player_registration_end_date=datetime.date(2024, 5, 30),
            )
            tournament = Tournament.objects.create(event=event)
            tournament.teams.add(first, second, rival)
            Registration.objects.create(event=event, team=team, player=player)
            for n, side in enumerate([team, other]):
                match = Match.objects.create(
                    tournament=tournament,
                    team_1=rival,
                    team_2=side,
                    time=datetime.datetime(2024, month, 1, 8 + n, tzinfo=datetime.UTC),
                    status=Match.Status.COMPLETED,
                    placeholder_seed_1=1,
                    placeholder_seed_2=2,
                    sequence_number=n + 1,
                )
                if side == team:
                    played.append(match.id)
        self.assertEqual(played, [m.id for m in get_player_matches(player, 2024)])


class TestWrappedStatsYearBoundary(TestCase):
    def test_a_game_after_midnight_ist_counts_in_the_new_year(self) -> None:
        player = make_player("boundary@example.com", "Boundary")
        team = Team.objects.create(name="Boundary Team")
        opponent = Team.objects.create(name="Boundary Opponent")
        event = Event.objects.create(
            title="New Year Cup",
            start_date=datetime.date(2024, 12, 31),
            end_date=datetime.date(2025, 1, 1),
            team_registration_start_date=datetime.date(2024, 11, 1),
            team_registration_end_date=datetime.date(2024, 11, 15),
            player_registration_start_date=datetime.date(2024, 11, 16),
            player_registration_end_date=datetime.date(2024, 11, 30),
        )
        tournament = Tournament.objects.create(event=event)
        tournament.teams.add(team, opponent)
        Registration.objects.create(event=event, team=team, player=player)
        Match.objects.create(
            tournament=tournament,
            team_1=team,
            team_2=opponent,
            time=datetime.datetime(2024, 12, 31, 20, 0, tzinfo=datetime.UTC),
            status=Match.Status.COMPLETED,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
            sequence_number=1,
        )

        self.assertEqual(player_year_stats(player, 2024)["total_games"], 0)
        self.assertEqual(player_year_stats(player, 2025)["total_games"], 1)


class TestCities(SimpleTestCase):
    def test_normalise_city(self) -> None:
        self.assertEqual(normalise_city(" Banglore "), "bengaluru")
        self.assertEqual(normalise_city("New  Delhi"), "delhi")
        self.assertEqual(normalise_city("Pune, Mumbai"), "pune")
        self.assertEqual(normalise_city("Pune/Mumbai"), "pune")
        self.assertEqual(normalise_city("Chandigarh"), "chandigarh")
        self.assertEqual(normalise_city("Puducherry"), "puducherry")
        self.assertEqual(normalise_city("Pondicherry"), "puducherry")
        self.assertEqual(normalise_city("Delhi"), "delhi")
        self.assertIsNone(normalise_city("Karnataka"))
        self.assertIsNone(normalise_city("pan india"))
        self.assertIsNone(normalise_city("  "))
        self.assertIsNone(normalise_city(None))

    def test_placeholders_are_no_city(self) -> None:
        for given in [
            "N/A",
            "na",
            "NA ",
            "None",
            "-",
            "Pick up team",
            "Pickup",
            "TBD",
            "aaa",
            "xx",
        ]:
            with self.subTest(given=given):
                self.assertIsNone(normalise_city(given))

    def test_brackets_are_dropped(self) -> None:
        self.assertEqual(normalise_city("Basugaon ( BTR)"), "basugaon")
        self.assertEqual(normalise_city("Kokrajhar (BTR), Assam"), "kokrajhar")
        self.assertEqual(normalise_city("Basugaon (BTR, Assam)"), "basugaon")

    def test_city_label(self) -> None:
        self.assertEqual(city_label("bengaluru"), "Bengaluru")

    def test_state_code_for(self) -> None:
        self.assertEqual(state_code_for("karnataka"), "KA")
        self.assertEqual(state_code_for("Delhi"), "DL")
        self.assertIsNone(state_code_for("Yadgir"))


class TestTeamCityCleaning(TestCase):
    def test_clean_team_city(self) -> None:
        for given, expected in [
            (("Banglore", None), ("Bengaluru", None)),
            (("karnataka", None), (None, "KA")),
            (("karnataka", "GA"), (None, "GA")),
            (("Pan India", "KA"), (None, "KA")),
            (("Chandigarh", None), ("Chandigarh", None)),
            (("Pune, Mumbai", None), ("Pune", None)),
            (("Cochin", None), ("Kochi", None)),
            (("Bhopal - Harda", None), ("Bhopal", None)),
            (("Hyderabad-Secunderabad", None), ("Hyderabad-Secunderabad", None)),
            ((None, None), (None, None)),
        ]:
            with self.subTest(given=given):
                self.assertEqual(expected, clean_team_city(*given))

    def test_team_save_cleans_city(self) -> None:
        team = Team.objects.create(name="X", city="bombay ")
        self.assertEqual("Mumbai", team.city)

    def test_update_team_api_cleans_city(self) -> None:
        user = get_user_model().objects.create(username="a@x.com", email="a@x.com")
        team = Team.objects.create(name="Y", city="Pune", state_ut="HR")
        team.admins.add(user)
        self.client.force_login(user)
        body = {"team_details": json.dumps({"id": str(team.id), "city": "gurgaon"})}
        self.assertEqual(200, self.client.post("/api/teams/edit", body).status_code)
        team.refresh_from_db()
        self.assertEqual("Gurugram", team.city)

    @override_settings(
        CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    )
    def test_team_cities_endpoint(self) -> None:
        cache.clear()
        Team.objects.create(name="A", city="Pune")
        Team.objects.create(name="B", city="Mumbai")
        Team.objects.create(name="C", city="pune")
        Team.objects.create(name="D")
        response = self.client.get("/api/teams/cities")
        self.assertEqual(["Mumbai", "Pune"], response.json())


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


class GameFixtures(TestCase):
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


class TestFamilies(GameFixtures):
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

    def test_spotlight_with_string_seeding_ids_keeps_winner_first(self) -> None:
        teams = self.finished("Cup", False)
        tournament = Tournament.objects.get(event__title="Cup")
        tournament.current_seeding = {"1": str(teams[0].id), "2": str(teams[1].id)}
        tournament.save()
        self.game(tournament, teams[0], teams[1], (15, 11), name="Final")
        (got,) = self.only("spotlight")
        self.assertEqual(got["detail"], "Cup1 won, 15\u201311 over Cup2.")

    def test_spotlight_skips_two_team_tournaments(self) -> None:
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

    def test_spirit_year_follows_the_ist_new_year(self) -> None:
        a, b = self.teams("A", "B")
        tournament = self.tournament("S", 2026)
        just_in = datetime.datetime(2025, 12, 31, 19, 30, tzinfo=datetime.UTC)
        just_out = datetime.datetime(2026, 12, 31, 19, 30, tzinfo=datetime.UTC)
        for when in (just_in, just_out):
            for _ in range(10):
                self.game(tournament, a, b, when=when, spirit=(12, 8))
        with patch("server.home.facts.today", return_value=datetime.date(2026, 11, 24)):
            (got,) = self.only("spirit")
            self.assertEqual((got["value"], got["detail"]), ("12.0", "A, the best this year."))
        Match.objects.filter(time=just_in).delete()
        with patch("server.home.facts.today", return_value=datetime.date(2026, 11, 24)):
            self.assertEqual(self.only("spirit"), [])

    def test_on_this_day_follows_the_ist_date(self) -> None:
        a, b = self.teams("A", "B")
        tournament = self.tournament("Nationals", 2023)
        after_midnight = datetime.datetime(2023, 11, 23, 20, 0, tzinfo=datetime.UTC)
        self.game(tournament, a, b, (15, 14), after_midnight, name="Final")
        with patch("server.home.facts.today", return_value=datetime.date(2026, 11, 24)):
            (got,) = self.only("on_this_day")
            self.assertEqual(got["label"], "on this day in 2023")
        with patch("server.home.facts.today", return_value=datetime.date(2026, 11, 23)):
            self.assertEqual(self.only("on_this_day"), [])

    def test_on_this_day_year_follows_the_ist_year(self) -> None:
        a, b = self.teams("A", "B")
        tournament = self.tournament("Nationals", 2023)
        new_year_ist = datetime.datetime(2023, 12, 31, 20, 0, tzinfo=datetime.UTC)
        self.game(tournament, a, b, (15, 14), new_year_ist, name="Final")
        with patch("server.home.facts.today", return_value=datetime.date(2026, 1, 1)):
            (got,) = self.only("on_this_day")
        self.assertEqual(got["label"], "on this day in 2024")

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

    def count_queries(self) -> int:
        with CaptureQueriesContext(connection) as queries:
            latest_champions()
        return len(queries)

    def test_champion_queries_do_not_grow_with_the_hub(self) -> None:
        for day in (2, 3, 4):
            tournament, (first, second, *_) = self.finished(f"T{day}", day)
            self.final(tournament, first, second, (15, 11))
        small = self.count_queries()
        for day in range(5, 12):
            tournament, (first, second, *_) = self.finished(f"T{day}", day)
            self.final(tournament, first, second, (15, 11))
        self.assertEqual(small, self.count_queries())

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


def github_reply(payload: object, ok: bool = True) -> MagicMock:
    reply = MagicMock()
    reply.json.return_value = payload
    if not ok:
        reply.raise_for_status.side_effect = requests.HTTPError("403")
    return reply


def listed(login: str, kind: str = "User") -> dict[str, str]:
    return {
        "login": login,
        "type": kind,
        "url": f"https://api.github.com/users/{login}",
        "avatar_url": f"https://avatars/{login}",
        "html_url": f"https://github.com/{login}",
    }


def github_get(url: str, timeout: int) -> MagicMock:
    if url.endswith("per_page=100"):
        return github_reply([listed("ann"), listed("claude"), listed("ci[bot]", "Bot")])
    login = url.rsplit("/", 1)[1]
    return github_reply(
        {
            "login": login,
            "name": "Ann A",
            "avatar_url": f"https://avatars/{login}",
            "html_url": f"https://github.com/{login}",
            "email": "x@example.com",
            "id": 7,
        }
    )


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class TestContributors(SimpleTestCase):
    def setUp(self) -> None:
        cache.clear()

    def get(self) -> list[dict[str, object]]:
        return self.client.get("/api/home/contributors").json()

    def test_filters_bots_and_ai_agents(self) -> None:
        with patch("server.home.contributors.requests.get", side_effect=github_get):
            self.assertEqual([c["login"] for c in self.get()], ["ann"])

    def test_keeps_only_public_fields(self) -> None:
        with patch("server.home.contributors.requests.get", side_effect=github_get):
            (person,) = self.get()
        self.assertEqual(set(person), {"login", "name", "avatar_url", "html_url"})

    def test_github_down_serves_last_list(self) -> None:
        with patch("server.home.contributors.requests.get", side_effect=github_get):
            first = self.get()
        cache.delete("home:contributors")
        with patch("server.home.contributors.requests.get", side_effect=requests.ConnectionError()):
            self.assertEqual(self.get(), first)
        self.assertIsNone(cache.get("home:contributors"))

    def test_github_down_with_nothing_cached_is_empty(self) -> None:
        with patch(
            "server.home.contributors.requests.get", return_value=github_reply({}, ok=False)
        ):
            self.assertEqual(self.get(), [])
        self.assertEqual(cache.get("home:contributors"), [])

    def test_non_list_payload_is_empty(self) -> None:
        with patch(
            "server.home.contributors.requests.get",
            return_value=github_reply({"message": "rate limited"}),
        ):
            self.assertEqual(self.get(), [])

    def test_failure_with_nothing_cached_is_remembered_for_a_minute(self) -> None:
        with (
            patch("server.home.contributors.requests.get", side_effect=requests.ConnectionError()),
            patch.object(cache, "set", wraps=cache.set) as spy,
        ):
            self.assertEqual(self.get(), [])
            self.assertEqual(self.get(), [])
        spy.assert_called_once_with("home:contributors", [], 60)

    def test_failed_profile_keeps_contributor_without_name(self) -> None:
        def get(url: str, timeout: int) -> MagicMock:
            if url.endswith("per_page=100"):
                return github_reply([listed("ann"), listed("bob")])
            if url.endswith("/bob"):
                return github_reply({}, ok=False)
            return github_get(url, timeout)

        with patch("server.home.contributors.requests.get", side_effect=get):
            people = self.get()
        self.assertEqual(
            [(c["login"], c["name"]) for c in people], [("ann", "Ann A"), ("bob", None)]
        )
        self.assertEqual(people[1]["avatar_url"], "https://avatars/bob")
        self.assertEqual(cache.get("home:contributors:last"), people)

    def test_incomplete_fetch_keeps_a_complete_last_list(self) -> None:
        with patch("server.home.contributors.requests.get", side_effect=github_get):
            complete = self.get()
        cache.delete_many(["home:contributors", "home:contributors:lock"])

        def get(url: str, timeout: int) -> MagicMock:
            if url.endswith("per_page=100"):
                return github_reply([listed("ann"), listed("bob")])
            if url.endswith("/ann"):
                return github_reply({}, ok=False)
            return github_get(url, timeout)

        with patch("server.home.contributors.requests.get", side_effect=get):
            self.assertEqual(len(self.get()), 2)
        self.assertEqual(cache.get("home:contributors:last"), complete)

    def test_cached_for_a_day(self) -> None:
        with patch("server.home.contributors.requests.get", side_effect=github_get) as get:
            self.get()
            calls = get.call_count
            self.get()
        self.assertEqual(get.call_count, calls)


class TestLeaders(GameFixtures):
    def setUp(self) -> None:
        super().setUp()
        cache.clear()

    def stats_for(self, match: Match, team: Team) -> MatchStats:
        return MatchStats.objects.create(
            match=match,
            tournament=match.tournament,
            initial_possession=team,
            current_possession=team,
            status=MatchStats.Status.COMPLETED,
        )

    def event(self, stats: MatchStats, team: Team, kind: str, **by: Player) -> None:
        MatchEvent.objects.create(
            stats=stats, team=team, type=kind, started_on=MatchEvent.Mode.OFFENSE, **by
        )

    def seed(self) -> tuple[Team, Team, Player, Player]:
        one, two = self.teams("Alpha ", "Beta")
        scorer, helper = make_player("s@example.com", "Sam"), make_player("h@example.com", "Hal")
        tournament = self.tournament("L", 2026)
        in_year = datetime.datetime(2026, 3, 1, 10, tzinfo=datetime.UTC)
        done = self.game(tournament, one, two, when=in_year, spirit=(10, 12))
        stats = self.stats_for(done, one)
        score, block = MatchEvent.EventType.SCORE, MatchEvent.EventType.BLOCK
        self.event(stats, one, score, scored_by=scorer, assisted_by=helper)
        self.event(stats, one, score, scored_by=scorer)
        self.event(stats, two, block, block_by=helper)
        return one, two, scorer, helper

    def test_goal_leaders_count_only_completed_this_year(self) -> None:
        one, two, scorer, _ = self.seed()
        tournament = self.tournament("M", 2026)
        score = MatchEvent.EventType.SCORE
        open_match = self.game(
            tournament, one, two, when=datetime.datetime(2026, 4, 1, tzinfo=datetime.UTC)
        )
        Match.objects.filter(id=open_match.id).update(status=Match.Status.SCHEDULED)
        old = self.game(
            tournament, one, two, when=datetime.datetime(2025, 4, 1, tzinfo=datetime.UTC)
        )
        for match in (open_match, old):
            self.event(self.stats_for(match, one), one, score, scored_by=scorer)
        with patch("server.home.leaders.today", return_value=datetime.date(2026, 6, 1)):
            got = build_leaders()
        (leader,) = got["goals"]
        self.assertEqual((leader["name"], leader["value"]), ("Sam Player", 2))
        self.assertEqual((leader["team_name"], leader["team_slug"]), ("Alpha", one.slug))
        self.assertEqual(got["assists"][0]["value"], 1)
        self.assertEqual(got["blocks"][0]["team_name"], "Beta")

    def test_latest_team_is_by_match_time_with_null_slug(self) -> None:
        one, two = self.teams("Alpha", "Beta")
        Team.objects.filter(id=two.id).update(slug=None)
        scorer = make_player("s@example.com", "Sam")
        tournament = self.tournament("L", 2026)
        score = MatchEvent.EventType.SCORE
        later = self.game(
            tournament, two, one, when=datetime.datetime(2026, 5, 1, tzinfo=datetime.UTC)
        )
        earlier = self.game(
            tournament, one, two, when=datetime.datetime(2026, 3, 1, tzinfo=datetime.UTC)
        )
        self.event(self.stats_for(later, two), two, score, scored_by=scorer)
        self.event(self.stats_for(earlier, one), one, score, scored_by=scorer)
        with patch("server.home.leaders.today", return_value=datetime.date(2026, 6, 1)):
            (leader,) = build_leaders()["goals"]
        self.assertEqual((leader["team_name"], leader["team_slug"]), ("Beta", None))

    def test_spirit_needs_25_games(self) -> None:
        a, b = self.teams("A", "B")
        tournament = self.tournament("S", 2026)
        when = datetime.datetime(2026, 3, 1, 10, tzinfo=datetime.UTC)
        with patch("server.home.leaders.today", return_value=datetime.date(2026, 6, 1)):
            for _ in range(24):
                self.game(tournament, a, b, when=when, spirit=(12, 8))
            self.assertEqual(build_leaders()["spirit"], [])
            self.game(tournament, a, b, when=when, spirit=(12, 8))
            spirit = build_leaders()["spirit"]
        self.assertEqual(
            [(s["name"], s["games"], s["value"]) for s in spirit], [("A", 25, 12.0), ("B", 25, 8.0)]
        )

    def test_spirit_leaves_out_a_tournament_still_being_played(self) -> None:
        a, b, c = self.teams("A", "B", "C")
        done = self.tournament("Done", 2026, Tournament.Status.COMPLETED)
        live = self.tournament("Live", 2026, Tournament.Status.LIVE)
        when = datetime.datetime(2026, 3, 1, 10, tzinfo=datetime.UTC)
        for _ in range(25):
            self.game(done, a, b, when=when, spirit=(12, 8))
            self.game(live, c, b, when=when, spirit=(20, 9))
        with patch("server.home.leaders.today", return_value=datetime.date(2026, 6, 1)):
            spirit = build_leaders()["spirit"]
        self.assertEqual(
            [(s["name"], s["games"], s["value"]) for s in spirit], [("A", 25, 12.0), ("B", 25, 8.0)]
        )
        # The home "best this year" fact reads the same table.
        self.assertEqual(facts.team_spirit_averages(2026, 1)[0][0], a)

    def test_spirit_leader_without_slug_keeps_null_slug(self) -> None:
        a, b = self.teams("A", "B")
        Team.objects.filter(id=a.id).update(slug=None)
        tournament = self.tournament("S", 2026)
        when = datetime.datetime(2026, 3, 1, 10, tzinfo=datetime.UTC)
        for _ in range(25):
            self.game(tournament, a, b, when=when, spirit=(12, 8))
        with patch("server.home.leaders.today", return_value=datetime.date(2026, 6, 1)):
            spirit = build_leaders()["spirit"]
        self.assertEqual([(s["name"], s["slug"]) for s in spirit], [("A", None), ("B", b.slug)])

    def test_top_five_cap_with_name_tie_break(self) -> None:
        one, two = self.teams("A", "B")
        tournament = self.tournament("T", 2026)
        stats = self.stats_for(
            self.game(
                tournament, one, two, when=datetime.datetime(2026, 3, 1, tzinfo=datetime.UTC)
            ),
            one,
        )
        for name in "GFEDCBA":
            self.event(
                stats,
                one,
                MatchEvent.EventType.SCORE,
                scored_by=make_player(f"{name}@example.com", name),
            )
        with patch("server.home.leaders.today", return_value=datetime.date(2026, 6, 1)):
            goals = build_leaders()["goals"]
        self.assertEqual([g["name"] for g in goals], [f"{n} Player" for n in "ABCDE"])

    def test_leaders_empty_year(self) -> None:
        self.seed()
        with patch("server.home.leaders.today", return_value=datetime.date(2030, 1, 1)):
            got = build_leaders()
        self.assertEqual(
            (got["goals"], got["assists"], got["blocks"], got["spirit"]), ([], [], [], [])
        )

    def test_first_of_january_falls_back_to_last_year(self) -> None:
        self.seed()
        with patch("server.home.leaders.today", return_value=datetime.date(2027, 1, 1)):
            got = build_leaders()
        self.assertEqual(got["year"], 2026)
        self.assertEqual(
            got["years"], dict.fromkeys(["goals", "assists", "blocks", "spirit"], 2026)
        )
        self.assertEqual(got["goals"][0]["value"], 2)

    def test_games_that_ended_nil_nil_give_no_leaders(self) -> None:
        self.seed()
        Match.objects.update(score_team_1=0, score_team_2=0)
        with patch("server.home.leaders.today", return_value=datetime.date(2026, 6, 1)):
            got = build_leaders()
        self.assertEqual(
            (got["goals"], got["assists"], got["blocks"], got["spirit"]), ([], [], [], [])
        )

    def test_current_year_game_wins(self) -> None:
        self.seed()
        with patch("server.home.leaders.today", return_value=datetime.date(2026, 12, 1)):
            got = build_leaders()
        self.assertEqual((got["year"], got["goals"][0]["value"]), (2026, 2))

    def test_empty_tab_falls_back_on_its_own(self) -> None:
        self.seed()
        with patch("server.home.leaders.today", return_value=datetime.date(2026, 12, 1)):
            got = build_leaders()
        self.assertEqual(got["years"]["goals"], 2026)
        self.assertEqual(got["spirit"], [])
        self.assertEqual(got["years"]["spirit"], 2025)

    def test_public_home_responses_hold_only_allowed_keys(self) -> None:
        self.seed()
        a, b = self.teams("P", "Q")
        tournament = self.tournament("P", 2026)
        for _ in range(25):
            self.game(
                tournament,
                a,
                b,
                when=datetime.datetime(2026, 3, 1, tzinfo=datetime.UTC),
                spirit=(12, 8),
            )
        crowned = self.tournament("C", 2026, Tournament.Status.COMPLETED)
        places = self.teams("W", "X", "Y", "Z")
        crowned.teams.add(*places)
        crowned.current_seeding = {str(i): t.id for i, t in enumerate(places, 1)}
        crowned.save()
        allowed = {
            "first_year",
            "wrapped_year",
            "mcp_enabled",
            "tiles",
            "facts",
            "value",
            "label",
            "family",
            "detail",
            "link",
            "title",
            "slug",
            "city",
            "end_date",
            "team_count",
            "first",
            "second",
            "third",
            "spirit",
            "final",
            "name",
            "team_name",
            "team_slug",
            "year",
            "years",
            "goals",
            "assists",
            "blocks",
            "games",
            "login",
            "avatar_url",
            "html_url",
        }
        forbidden = {"id", "email", "phone", "gender", "date_of_birth", "player_id", "user"}
        seen: set[str] = set()

        def walk(node: object) -> None:
            if isinstance(node, dict):
                seen.update(node)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        for path in ("stats", "champions", "leaders", "contributors"):
            with (
                patch("server.home.leaders.today", return_value=datetime.date(2026, 6, 1)),
                patch("server.home.contributors.requests.get", side_effect=github_get),
            ):
                body = self.client.get(f"/api/home/{path}").json()
            self.assertTrue(body, path)
            walk(body)
        self.assertLessEqual(seen, allowed)
        self.assertFalse(seen & forbidden)
        self.assertTrue({"goals", "team_slug", "games", "tiles"} <= seen)


class TestHomeSeason(GameFixtures):
    def scorer(self, email: str, goals: int, assists_to: Player | None = None) -> Player:
        player = make_player(email, email.split("@", maxsplit=1)[0])
        team = Team.objects.create(name=f"{player.user.first_name} team")
        other = Team.objects.create(name=f"{player.user.first_name} other")
        tournament = self.tournament(year=today().year)
        stat = MatchStats.objects.create(
            match=Match.objects.create(
                tournament=tournament,
                team_1=team,
                team_2=other,
                time=datetime.datetime(today().year, 1, 1, 10, tzinfo=datetime.UTC),
                status=Match.Status.COMPLETED,
                placeholder_seed_1=1,
                placeholder_seed_2=2,
                sequence_number=1,
            ),
            tournament=tournament,
            initial_possession=team,
            current_possession=team,
            status=MatchStats.Status.COMPLETED,
        )
        tournament.teams.add(team, other)
        Registration.objects.create(event=tournament.event, team=team, player=player)
        for _ in range(goals):
            MatchEvent.objects.create(
                stats=stat,
                team=team,
                type=MatchEvent.EventType.SCORE,
                scored_by=player,
                started_on=MatchEvent.Mode.OFFENSE,
            )
        if assists_to:
            MatchEvent.objects.create(
                stats=stat,
                team=team,
                type=MatchEvent.EventType.SCORE,
                scored_by=assists_to,
                assisted_by=player,
                started_on=MatchEvent.Mode.OFFENSE,
            )
        return player

    def season(self, player: Player) -> dict[str, object]:
        self.client.force_login(player.user)
        response = self.client.get("/api/home/season")
        self.assertEqual(200, response.status_code, response.content)
        return response.json()

    def test_season_is_callers_own(self) -> None:
        one = self.scorer("one@example.com", 3)
        two = self.scorer("two@example.com", 1)
        self.assertEqual(3, self.season(one)["goals"])
        self.assertEqual(1, self.season(two)["goals"])

    def test_season_requires_login(self) -> None:
        self.assertEqual(401, self.client.get("/api/home/season").status_code)

    def test_season_without_profile_404(self) -> None:
        user = User.objects.create(username="np@example.com", email="np@example.com")
        self.client.force_login(user)
        response = self.client.get("/api/home/season")
        self.assertEqual(404, response.status_code)
        self.assertEqual("Player profile not found", response.json()["message"])

    def test_season_links_the_best_tournament_and_target(self) -> None:
        friend = make_player("friend@example.com", "Friend")
        player = self.scorer("pl@example.com", 2, assists_to=friend)
        data = self.season(player)
        self.assertEqual(friend.slug, data["favourite_target"]["slug"])  # type: ignore[index]
        self.assertEqual(
            Event.objects.get(registration__player=player).slug,
            data["best_tournament"]["slug"],  # type: ignore[index]
        )

    def test_season_holds_no_ids(self) -> None:
        friend = make_player("friend@example.com", "Friend")
        player = self.scorer("pl@example.com", 2, assists_to=friend)
        data = self.season(player)
        self.assertEqual("Friend Player", data["favourite_target"]["name"])  # type: ignore[index]
        self.assertEqual(2, data["best_tournament"]["goals"])  # type: ignore[index]

        def keys(node: object) -> set[str]:
            if isinstance(node, dict):
                return set(node) | {k for v in node.values() for k in keys(v)}
            return set()

        self.assertFalse(keys(data) & {"id", "player_id", "team_id", "tournament_id"})


class TestTeamSearch(GameFixtures):
    def setUp(self) -> None:
        super().setUp()
        cache.clear()

    def team(self, name: str, city: str | None = None, **kwargs: str) -> Team:
        return Team.objects.create(name=name, city=city, **kwargs)

    def played(self, team: Team, year: int) -> None:
        tournament = self.tournament(year=year)
        tournament.teams.add(team)

    def search(self, query: str = "") -> list[dict[str, Any]]:
        response = self.client.get(f"/api/teams/search?{query}")
        self.assertEqual(200, response.status_code)
        return response.json()["items"]

    def names(self, query: str = "") -> list[str]:
        return [row["name"] for row in self.search(query)]

    def facets(self, query: str = "") -> dict[str, Any]:
        return self.client.get(f"/api/teams/facets?{query}").json()

    def test_city_alias_matches(self) -> None:
        self.team("A", "Bangalore")
        self.team("B", "Banglore")
        self.team("C", "Pune")
        self.assertEqual(["A", "B"], self.names("city=bengaluru"))

    def test_text_matches_alias_and_state(self) -> None:
        self.team("A", "Bengaluru")
        self.team("B", "Mysuru", state_ut="KA")
        self.team("C", "Pune", state_ut="MH")
        self.assertEqual(["A"], self.names("text=bangalore"))
        self.assertEqual(["B"], self.names("text=karnataka"))

    def test_state_or_pan_india_city_matches_nothing(self) -> None:
        self.team("B", "Mysuru", state_ut="KA")
        for query in ("city=karnataka", "city=pan india"):
            self.assertEqual([], self.names(query))
            self.assertEqual(0, self.facets(query)["total"])

    def test_type_filter(self) -> None:
        self.team("Club One")
        self.team("Uni", category=Team.CategoryTypes.COLLEGE)
        self.assertEqual(["Uni"], self.names("type=College"))

    def test_active_only(self) -> None:
        recent = self.team("Recent")
        old = self.team("Old")
        self.team("Never")
        with patch("server.home.teams.today", return_value=datetime.date(2025, 1, 1)):
            self.played(recent, 2024)
            self.played(old, 2020)
            self.assertEqual(["Recent"], self.names("active=1"))

    def test_active_first_then_never_played_by_name(self) -> None:
        self.team("Aaa")
        self.played(self.team("Zed"), 2022)
        self.played(self.team("Mid"), 2024)
        self.team("Bbb")
        self.assertEqual(["Mid", "Zed", "Aaa", "Bbb"], self.names("text=&type=Club"))
        self.assertEqual(["Aaa", "Bbb", "Mid", "Zed"], self.names())

    def test_last_played_on_search_only(self) -> None:
        team = self.team("Played")
        self.played(team, 2024)
        self.assertEqual("2024-06-03", self.search()[0]["last_played"])
        self.assertNotIn("last_played", self.client.get(f"/api/team/{team.slug}").json())

    def test_facets_counts_types_and_hides_empty(self) -> None:
        self.team("One")
        self.team("Two")
        self.team("Uni", category=Team.CategoryTypes.COLLEGE)
        data = self.facets()
        self.assertEqual(3, data["total"])
        self.assertEqual({"Club": 2, "College": 1}, data["types"])
        self.assertEqual(["Club", "College"], list(data["types"]))

    def test_facets_fallback_to_state(self) -> None:
        player = make_player("yad@example.com", "Yad")
        player.city, player.state_ut = "Yadgir", "KA"
        player.save()
        self.team("Bengaluru FC", "Bangalore", state_ut="KA")
        self.team("Mysore FC", "Mysore", state_ut="KA")
        self.team("Pune FC", "Pune", state_ut="MH")
        data = self.facets("city=yadgir")
        self.assertEqual(0, data["total"])
        self.assertEqual({"code": "KA", "label": "Karnataka", "count": 2}, data["fallback"])
        self.assertIsNone(self.facets("city=bengaluru")["fallback"])

    def test_no_fallback_for_unknown_city(self) -> None:
        self.team("Pune FC", "Pune", state_ut="MH")
        data = self.facets("city=nowhereville")
        self.assertEqual(0, data["total"])
        self.assertIsNone(data["fallback"])

    def test_top_cities_skip_states(self) -> None:
        for name, city in [("a", "Bangalore"), ("b", "Banglore"), ("c", "Pune"),
                           ("d", "Karnataka"), ("e", "Pan India"), ("f", None)]:  # fmt: skip
            self.team(name, city)
        cities = self.facets()["cities"]
        self.assertEqual(
            [{"key": "bengaluru", "label": "Bengaluru", "count": 2},
             {"key": "pune", "label": "Pune", "count": 1}],
            cities,
        )  # fmt: skip

    def test_facets_most_games_this_year(self) -> None:
        one, two, three, four = self.teams("One", "Two", "Three", "Four")
        tournament = self.tournament(year=2026)
        stamp = datetime.datetime(2026, 3, 1, 10, tzinfo=datetime.UTC)
        self.game(tournament, one, two, when=stamp)
        self.game(tournament, one, three, when=stamp)
        self.game(tournament, two, three, when=stamp)
        self.game(tournament, four, one, scores=(0, 0), when=stamp)
        self.game(tournament, four, one, when=datetime.datetime(2025, 3, 1, tzinfo=datetime.UTC))
        with patch("server.home.teams.today", return_value=datetime.date(2026, 11, 24)):
            rows = self.facets()["most_games"]
        self.assertEqual(["One", "Three", "Two"], [r["name"] for r in rows])
        self.assertEqual([2, 2, 2], [r["games"] for r in rows])
        self.assertEqual({"name", "slug", "city", "games"}, set(rows[0]))

    def test_facets_most_games_falls_back_to_last_year(self) -> None:
        one, two = self.teams("One", "Two")
        tournament = self.tournament(year=2026)
        self.game(tournament, one, two, when=datetime.datetime(2026, 3, 1, tzinfo=datetime.UTC))
        with patch("server.home.teams.today", return_value=datetime.date(2027, 1, 1)):
            data = self.facets()
        self.assertEqual(2026, data["year"])
        self.assertEqual(["One", "Two"], [r["name"] for r in data["most_games"]])

    def test_facets_most_games_empty_team_slug_is_null(self) -> None:
        one, two = self.teams("One", "Two")
        Team.objects.filter(id=one.id).update(slug="")
        self.game(
            self.tournament(year=2026),
            one,
            two,
            when=datetime.datetime(2026, 3, 1, tzinfo=datetime.UTC),
        )
        with patch("server.home.teams.today", return_value=datetime.date(2026, 11, 24)):
            rows = self.facets()["most_games"]
        self.assertIn(None, [r["slug"] for r in rows])

    @override_settings(
        CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    )
    def test_facets_with_text_are_not_cached(self) -> None:
        cache.clear()
        self.team("Zed Club", "Pune")
        with patch("server.api.team_facet_counts", wraps=team_facet_counts) as counts:
            self.facets("text=zed")
            self.facets("text=zed")
        self.assertEqual(counts.call_count, 2)
