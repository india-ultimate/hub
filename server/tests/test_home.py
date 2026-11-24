import datetime
import random
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from server.core.models import Player, Team
from server.home.cities import city_label, normalise_city, state_code_for
from server.home.facts import fact_batch, wrapped_year
from server.tournament.models import (
    Event,
    Match,
    MatchEvent,
    MatchStats,
    Registration,
    SpiritScore,
    Tournament,
)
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
                {"value": 1, "label": "cities"},
                {"value": 1, "label": "states & UTs"},
                {"value": 1, "label": "tournaments"},
                {"value": 24, "label": "points played"},
            ],
        )
        self.assertEqual(body["first_year"], 2024)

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
