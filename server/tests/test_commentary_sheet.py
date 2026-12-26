"""The commentary sheet: a CSV of every playing player's commentary info, for directors and staff."""

import csv
import io
from http import HTTPStatus

from django.db import connection
from django.test.utils import CaptureQueriesContext

from server.core.models import CommentaryInfo, Player, Team, User
from server.tests.base import ApiBaseTestCase
from server.tournament.models import Registration

HEADER = [
    "Team",
    "Player",
    "Jersey",
    "Match up",
    "How they started",
    "What drew them in",
    "Favourite role",
    "Favourite moment",
    "Interests",
    "Fun fact",
]


class TestCommentarySheet(ApiBaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.url = f"/api/tournament/{self.event.slug}/commentary.csv"
        self.n = 0
        type(self.tournament).objects.filter(pk=self.tournament.pk).update(
            use_uc_registrations=False
        )
        self.tournament.refresh_from_db()

    def make_user(self, first_name: str | None = None, is_staff: bool = False) -> User:
        self.n += 1
        return User.objects.create(
            username=f"p{self.n}@example.com",
            email=f"p{self.n}@example.com",
            first_name=first_name or f"First{self.n}",
            last_name="Last",
            is_staff=is_staff,
        )

    def register(
        self,
        team: Team,
        first_name: str,
        info: dict[str, object] | None = None,
        is_playing: bool = True,
        match_up: str = "",
    ) -> Player:
        player = Player.objects.create(
            user=self.make_user(first_name=first_name),
            date_of_birth="1995-01-01",
            match_up=match_up,
        )
        Registration.objects.create(
            event=self.event, team=team, player=player, is_playing=is_playing
        )
        if info is not None:
            CommentaryInfo.objects.create(
                **{
                    "player": player,
                    "jersey_number": 7,
                    "ultimate_origin": "Origin",
                    "ultimate_attraction": "Attraction",
                    "ultimate_fav_role": "Handler",
                    "ultimate_fav_exp": "Layout",
                    "interests": "Chess",
                    "fun_fact": "Fact",
                    **info,
                }
            )
        return player

    def get_rows(self, user: User | None = None) -> list[list[str]]:
        if user:
            self.client.force_login(user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, HTTPStatus.OK, response.content)
        self.assertEqual(
            response["Content-Disposition"],
            f'attachment; filename="{self.event.slug}-commentary.csv"',
        )
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        # The BOM makes Excel on Windows read the file as UTF-8.
        self.assertTrue(response.content.startswith(b"\xef\xbb\xbf"))
        return list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))

    def staff(self) -> User:
        return self.make_user(is_staff=True)

    def test_staff_gets_sorted_rows(self) -> None:
        self.register(self.teams[1], "Zed", {})
        self.register(self.teams[0], "Bo", {}, match_up="M")
        self.register(self.teams[0], "Al", {}, match_up="F")
        rows = self.get_rows(self.staff())
        self.assertEqual(rows[0], HEADER)
        self.assertEqual(
            [(r[0], r[1].split()[0]) for r in rows[1:]],
            [("Team 1", "Al"), ("Team 1", "Bo"), ("Team 2", "Zed")],
        )
        self.assertEqual(
            rows[1][2:],
            ["7", "Female-matching", "Origin", "Attraction", "Handler", "Layout", "Chess", "Fact"],
        )
        self.assertEqual(rows[2][3], "Male-matching")
        self.assertEqual(rows[3][3], "")

    def test_director_of_this_tournament_gets_it(self) -> None:
        director = self.make_user()
        self.tournament.directors.add(director)
        self.register(self.teams[0], "Al", {})
        rows = self.get_rows(director)
        self.assertEqual([r[1].split()[0] for r in rows[1:]], ["Al"])

    def test_everyone_else_is_refused(self) -> None:
        elsewhere = self.make_user()
        other = Team.objects.create(name="Other")
        other_tournament = type(self.tournament).objects.create(
            event=type(self.event).objects.create(
                title="Other Cup",
                start_date=self.event.start_date,
                end_date=self.event.end_date,
                team_registration_start_date=self.event.team_registration_start_date,
                team_registration_end_date=self.event.team_registration_end_date,
                player_registration_start_date=self.event.player_registration_start_date,
                player_registration_end_date=self.event.player_registration_end_date,
                team_partial_registration_end_date=self.event.team_partial_registration_end_date,
                team_late_penalty_end_date=self.event.team_late_penalty_end_date,
                player_late_penalty_end_date=self.event.player_late_penalty_end_date,
                location="Elsewhere",
                type=self.event.type,
            )
        )
        other_tournament.directors.add(elsewhere)
        team_admin = self.make_user()
        other.admins.add(team_admin)
        self.register(other, "Pat")
        volunteer = self.make_user()
        self.tournament.volunteers.add(volunteer)
        self.register(self.teams[0], "Quinn")
        rostered = Player.objects.get(user__first_name="Quinn").user
        for user in (elsewhere, team_admin, volunteer, rostered, self.user):
            self.client.force_login(user)
            response = self.client.get(self.url)
            self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
            self.assertIn("message", response.json())
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, HTTPStatus.UNAUTHORIZED)

    def test_unknown_slug_is_404(self) -> None:
        self.client.force_login(self.staff())
        self.assertEqual(
            self.client.get("/api/tournament/nope/commentary.csv").status_code, HTTPStatus.NOT_FOUND
        )

    def test_player_without_info_gets_blank_row(self) -> None:
        self.register(self.teams[0], "Al")
        rows = self.get_rows(self.staff())
        self.assertEqual(rows[1][2:], [""] * 8)

    def test_non_playing_are_left_out(self) -> None:
        self.register(self.teams[0], "Al", is_playing=False)
        self.assertEqual(self.get_rows(self.staff()), [HEADER])

    def test_formula_is_escaped(self) -> None:
        self.register(self.teams[0], "Al", {"fun_fact": "=HYPERLINK(1)"})
        rows = self.get_rows(self.staff())
        self.assertEqual(rows[1][9], "'=HYPERLINK(1)")

    def test_names_starting_with_a_formula_are_escaped(self) -> None:
        team = Team.objects.create(name="=Team")
        self.register(team, "+Al", {})
        rows = self.get_rows(self.staff())
        self.assertEqual(rows[1][:2], ["'=Team", "'+Al Last"])

    def test_uc_registrations_give_only_the_header(self) -> None:
        self.register(self.teams[0], "Al", {})
        type(self.tournament).objects.filter(pk=self.tournament.pk).update(
            use_uc_registrations=True
        )
        self.assertEqual(self.get_rows(self.staff()), [HEADER])

    def test_query_count_is_constant(self) -> None:
        self.client.force_login(self.staff())
        self.register(self.teams[0], "Al", {})

        def count() -> int:
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(self.client.get(self.url).status_code, HTTPStatus.OK)
            return len(queries.captured_queries)

        before = count()
        for i in range(5):
            self.register(self.teams[i], f"Extra{i}", {} if i % 2 else None)
        self.assertEqual(before, count())
