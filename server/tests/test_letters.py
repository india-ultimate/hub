import datetime

from django.core import signing
from django.test import TestCase

from server.core.models import Guardianship, Player, Team, User
from server.letters.render import verify_token
from server.tournament.models import Event, Match, Registration, Tournament
from server.utils import today

from .test_subscription_model import make_player


def make_match(
    tournament: Tournament, status: str, team_1: Team | None, team_2: Team | None = None
) -> None:
    Match.objects.create(
        tournament=tournament,
        team_1=team_1,
        team_2=team_2,
        sequence_number=Match.objects.count() + 1,
        placeholder_seed_1=1,
        placeholder_seed_2=2,
        status=status,
    )


def make_letter(
    player: Player,
    status: str = Tournament.Status.COMPLETED,
    sanctioned: bool | None = True,
    role: str = Registration.Role.DEFAULT,
    in_tournament: bool = True,
) -> Registration:
    event = Event.objects.create(
        title="Nationals 2026",
        location="Pune, Maharashtra",
        start_date=datetime.date(2026, 12, 19),
        end_date=datetime.date(2026, 12, 21),
        team_registration_start_date=datetime.date(2026, 11, 1),
        team_registration_end_date=datetime.date(2026, 11, 10),
        player_registration_start_date=datetime.date(2026, 11, 1),
        player_registration_end_date=datetime.date(2026, 11, 30),
        is_iu_sanctioned=sanctioned,
    )
    team = Team.objects.create(name="Thalassa")
    rivals = [Team.objects.create(name=f"Rival {n}") for n in range(3)]
    tournament = Tournament.objects.create(event=event, status=status)
    tournament.teams.add(*rivals, *([team] if in_tournament else []))
    # After the add: adding teams redraws the seeding.
    tournament.current_seeding = {
        "1": rivals[0].id,
        "2": rivals[1].id,
        "3": team.id,
        "4": rivals[2].id,
    }
    tournament.save()
    make_match(tournament, Match.Status.COMPLETED, team, rivals[0])
    return Registration.objects.create(event=event, team=team, player=player, role=role)


class TestLetters(TestCase):
    def setUp(self) -> None:
        self.player = make_player("asha@example.com")
        self.player.user.first_name, self.player.user.last_name = "Asha", "Iyer"
        self.player.user.save()
        self.letter = make_letter(self.player)

    def page(self, user: User, registration: Registration | None = None) -> int:
        self.client.force_login(user)
        return self.client.get(f"/api/letters/{(registration or self.letter).pk}/page").status_code

    def test_the_player_staff_and_a_minors_guardian_may_see_it_and_no_one_else(self) -> None:
        self.assertEqual(self.page(self.player.user), 200)
        staff = make_player("staff@example.com").user
        staff.is_staff = True
        staff.save()
        self.assertEqual(self.page(staff), 200)
        stranger = make_player("stranger@example.com").user
        self.assertEqual(self.page(stranger), 403)
        self.client.force_login(stranger)
        self.assertEqual(self.client.get(f"/api/letters/{self.letter.pk}/pdf").status_code, 403)

        kid = make_player("kid@example.com")
        kid.date_of_birth = today() - datetime.timedelta(days=15 * 365)
        kid.save()
        parent = make_player("parent@example.com").user
        Guardianship.objects.create(user=parent, player=kid, relation="MO")
        kids_letter = make_letter(kid)
        self.assertEqual(self.page(parent, kids_letter), 200)
        self.client.force_login(parent)
        self.assertEqual(
            [e["id"] for e in self.client.get("/api/letters").json()], [kids_letter.pk]
        )
        # Once the ward is an adult, the guardian no longer sees their letters.
        kid.date_of_birth = datetime.date(2000, 1, 1)
        kid.save()
        self.assertEqual(self.page(parent, kids_letter), 403)

    def test_the_list_holds_my_sanctioned_events_that_are_upcoming_or_done(self) -> None:
        upcoming = make_letter(self.player, status=Tournament.Status.SCHEDULING)
        make_letter(self.player, status=Tournament.Status.DRAFT)
        make_letter(self.player, sanctioned=False)
        make_letter(self.player, sanctioned=None)
        make_letter(make_player("other@example.com"))
        self.client.force_login(self.player.user)
        body = self.client.get("/api/letters").json()
        self.assertEqual(
            {(e["id"], e["status"]) for e in body},
            {(self.letter.pk, "Played"), (upcoming.pk, "Registered")},
        )
        self.assertEqual(body[0]["event"], "Nationals 2026")
        self.assertEqual(body[0]["team"], "Thalassa")
        self.assertEqual(body[0]["start_date"], "2026-12-19")

    def test_a_team_that_is_not_in_the_tournament_has_no_letter(self) -> None:
        # Production has rosters on a team the tournament never took in.
        for status in (Tournament.Status.COMPLETED, Tournament.Status.SCHEDULING):
            outsider = make_letter(self.player, status=status, in_tournament=False)
            self.assertEqual(self.page(self.player.user, outsider), 404)
            response = self.client.get(f"/api/letters/verify/{verify_token(outsider)}")
            self.assertEqual(response.status_code, 404)
        self.client.force_login(self.player.user)
        self.assertEqual(
            [e["id"] for e in self.client.get("/api/letters").json()], [self.letter.pk]
        )

    def test_a_draft_or_unsanctioned_event_has_no_letter(self) -> None:
        for kwargs in ({"status": Tournament.Status.DRAFT}, {"sanctioned": False}):
            registration = make_letter(self.player, **kwargs)
            self.assertEqual(self.page(self.player.user, registration), 404)

    def test_a_played_letter_names_the_team_role_and_final_placing(self) -> None:
        self.letter.role = Registration.Role.CAPTAIN
        self.letter.save()
        self.client.force_login(self.player.user)
        html = self.client.get(f"/api/letters/{self.letter.pk}/page").content.decode()
        self.assertIn("Asha Iyer", html)
        self.assertIn("was on the roster of <b>Thalassa</b> as Captain", html)
        self.assertIn("Nationals 2026", html)
        self.assertIn("Pune, Maharashtra", html)
        self.assertIn("19 December 2026 to 21 December 2026", html)
        self.assertIn("Thalassa finished 3rd of 4 teams.", html)
        self.assertIn("<title>Participation letter, Nationals 2026</title>", html)
        self.assertIn("/verify/", html)

    def match(self, status: str, team_1: Team | None, team_2: Team | None = None) -> None:
        make_match(self.letter.event.tournament, status, team_1, team_2)

    def html(self, path: str) -> str:
        self.client.force_login(self.player.user)
        return self.client.get(f"/api/letters/{path}").content.decode()

    def test_a_placing_needs_every_match_of_the_team_completed(self) -> None:
        rival = Team.objects.get(name="Rival 0")
        self.match(Match.Status.COMPLETED, self.letter.team, rival)
        self.match(Match.Status.SCHEDULED, rival, Team.objects.get(name="Rival 1"))
        # Others' unplayed matches don't hold back this team's placing.
        self.assertIn("finished 3rd of 4 teams", self.html(f"{self.letter.pk}/page"))

        self.match(Match.Status.SCHEDULED, rival, self.letter.team)
        for path in (f"{self.letter.pk}/page", f"verify/{verify_token(self.letter)}"):
            html = self.html(path)
            self.assertIn("was on the roster of", html)
            self.assertNotIn("finished", html)

    def test_a_team_with_no_matches_gets_no_placing(self) -> None:
        # With nothing scored, the seeding is only the draw.
        Match.objects.filter(tournament=self.letter.event.tournament).delete()
        for path in (f"{self.letter.pk}/page", f"verify/{verify_token(self.letter)}"):
            html = self.html(path)
            self.assertIn("was on the roster of", html)
            self.assertNotIn("finished", html)

    def test_an_unplayed_match_in_another_tournament_does_not_count(self) -> None:
        other = make_letter(make_player("other@example.com")).event.tournament
        make_match(other, Match.Status.SCHEDULED, self.letter.team)
        self.assertIn("finished 3rd of 4 teams", self.html(f"{self.letter.pk}/page"))

    def test_a_yet_to_fix_match_with_the_team_on_one_side_is_unplayed(self) -> None:
        self.match(Match.Status.YET_TO_FIX, self.letter.team)
        self.assertNotIn("finished", self.html(f"{self.letter.pk}/page"))

    def test_an_upcoming_letter_says_registered_with_no_placing(self) -> None:
        upcoming = make_letter(self.player, status=Tournament.Status.LIVE)
        self.client.force_login(self.player.user)
        html = self.client.get(f"/api/letters/{upcoming.pk}/page").content.decode()
        self.assertIn("is registered on the roster of <b>Thalassa</b> for", html)
        self.assertNotIn("finished", html)
        self.assertIn("<title>Registration letter, Nationals 2026</title>", html)

    def test_the_pdf_is_a_pdf(self) -> None:
        self.client.force_login(self.player.user)
        response = self.client.get(f"/api/letters/{self.letter.pk}/pdf")
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF"))

    def test_the_verify_page_shows_the_letter_to_anyone(self) -> None:
        response = self.client.get(f"/api/letters/verify/{verify_token(self.letter)}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(response["X-Robots-Tag"], "noindex")
        html = response.content.decode()
        self.assertIn("<title>Letter check, Nationals 2026</title>", html)
        self.assertIn("Compare them with the copy you hold", html)
        self.assertIn("Asha Iyer", html)
        self.assertIn("Thalassa finished 3rd of 4 teams.", html)
        self.assertNotIn("asha@example.com", html)
        self.assertNotIn("2000", html)  # her date of birth

    def test_a_tampered_or_stale_token_cannot_be_verified(self) -> None:
        token = verify_token(self.letter)
        for bad in (
            token[:-1] + ("A" if token[-1] != "A" else "B"),
            signing.Signer(salt="something else").sign_object(self.letter.pk),
            str(self.letter.pk),
        ):
            response = self.client.get(f"/api/letters/verify/{bad}")
            self.assertEqual(response.status_code, 404)
            self.assertIn("can't be verified", response.content.decode())
        self.letter.delete()
        response = self.client.get(f"/api/letters/verify/{token}")
        self.assertEqual(response.status_code, 404)
        self.assertIn("can't be verified", response.content.decode())
