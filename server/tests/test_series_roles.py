"""A place on a series roster is decided by the role, not by a flag."""

import datetime
from typing import Any

from django.test import TestCase, override_settings

from server.core.models import Guardianship, Player, Team, User
from server.season.models import Season
from server.series.models import Role, Series, SeriesRegistration, SeriesRosterInvitation
from server.series.utils import (
    can_invite_player_to_series_roster,
    change_series_role,
    generate_invitation_token,
    register_player,
)
from server.subscription.models import Subscription, SubscriptionPlan, SubscriptionType
from server.tournament.models import Event, Registration, Tournament
from server.utils import today

from .test_eligibility import make_series
from .test_subscription_model import make_player


class TestSeriesRoles(TestCase):
    def setUp(self) -> None:
        self.season = Season.objects.get(name="Season 2026-2027")
        self.series = make_series(self.season)
        self.series.series_roster_max_players = 1
        self.series.save()
        self.team = Team.objects.create(name="Team A")
        self.other_team = Team.objects.create(name="Team B")

    def member(self, email: str, slug: str) -> Player:
        player = make_player(email)
        Subscription.objects.create(
            player=player,
            season=self.season,
            plan=SubscriptionPlan.objects.get(
                season=self.season, type=SubscriptionType.objects.get(slug=slug)
            ),
            is_active=True,
            waiver_valid=True,
            coc_agreed=True,
            start_date=self.season.start_date,
            end_date=self.season.end_date,
        )
        return player

    def test_a_community_member_may_coach_but_not_play(self) -> None:
        player = self.member("coach@example.com", "community")

        registration, error = register_player(self.series, self.team, player, Role.COACH)
        self.assertIsNone(error)
        self.assertIsNotNone(registration)

        SeriesRegistration.objects.all().delete()
        registration, error = register_player(self.series, self.team, player, Role.DEFAULT)
        self.assertIsNone(registration)
        assert error is not None  # noqa: S101 - narrows the type
        self.assertIn("does not cover playing", error["message"])

    def test_staff_do_not_take_a_player_spot(self) -> None:
        playing = self.member("player@example.com", "regular")
        manager = self.member("manager@example.com", "regular")

        _, error = register_player(self.series, self.team, playing, Role.DEFAULT)
        self.assertIsNone(error)

        # The cap is one player per team, and it is taken.
        _, full = register_player(self.series, self.team, manager, Role.DEFAULT)
        assert full is not None  # noqa: S101 - narrows the type
        self.assertIn("Only 1 players", full["message"])

        _, error = register_player(self.series, self.team, manager, Role.MANAGER)
        self.assertIsNone(error)

    def test_staff_may_take_a_second_team_but_players_may_not(self) -> None:
        player = self.member("both@example.com", "regular")
        self.series.series_roster_max_players = 10
        self.series.save()

        _, error = register_player(self.series, self.team, player, Role.DEFAULT)
        self.assertIsNone(error)

        # Playing for a second team is refused, coaching it is not.
        _, error = register_player(self.series, self.other_team, player, Role.DEFAULT)
        assert error is not None  # noqa: S101 - narrows the type
        self.assertIn("1 club/state team", error["message"])

        _, error = register_player(self.series, self.other_team, player, Role.COACH)
        self.assertIsNone(error)

    def test_a_role_change_is_checked_the_same_way(self) -> None:
        player = self.member("switch@example.com", "community")
        registration, error = register_player(self.series, self.team, player, Role.COACH)
        assert registration is not None  # noqa: S101 - narrows the type

        error = change_series_role(registration, Role.DEFAULT)
        assert error is not None  # noqa: S101 - narrows the type
        self.assertIn("does not cover playing", error["message"])
        registration.refresh_from_db()
        self.assertEqual(Role.COACH, registration.role)

        self.assertIsNone(change_series_role(registration, Role.MANAGER))
        registration.refresh_from_db()
        self.assertEqual(Role.MANAGER, registration.role)

    def test_a_player_can_be_promoted_to_captain_on_their_own_team(self) -> None:
        """The row being edited must not collide with itself: both roles are
        playing roles, so the one-team rule would otherwise refuse it."""
        player = self.member("captain@example.com", "regular")
        registration, _error = register_player(self.series, self.team, player, Role.DEFAULT)
        assert registration is not None  # noqa: S101 - narrows the type

        self.assertIsNone(change_series_role(registration, Role.CAPTAIN))
        registration.refresh_from_db()
        self.assertEqual(Role.CAPTAIN, registration.role)

    def test_a_school_series_still_refuses_a_second_playing_team(self) -> None:
        self.series.category = Series.Category.SCHOOL
        self.series.series_roster_max_players = 10
        self.series.save()
        for team in (self.team, self.other_team):
            team.category = Team.CategoryTypes.SCHOOL
            team.save()
        player = self.member("school@example.com", "regular")

        registration, error = register_player(self.series, self.team, player, Role.DEFAULT)
        assert registration is not None  # noqa: S101 - narrows the type

        second, error = register_player(self.series, self.other_team, player, Role.COACH)
        assert second is not None  # noqa: S101 - narrows the type
        error = change_series_role(second, Role.DEFAULT)
        assert error is not None  # noqa: S101 - narrows the type
        self.assertIn("1 school team", error["message"])


class TestEventCapOnRoleChange(TestCase):
    """Promoting someone already on an event roster must clear the same
    caps as adding them. Otherwise staff are a way past a full event."""

    def setUp(self) -> None:
        self.season = Season.objects.get(name="Season 2026-2027")
        self.series = make_series(self.season)
        self.series.event_max_players_total = 1
        self.series.save()
        self.team = Team.objects.create(name="Team A")
        self.series.teams.add(self.team)

        self.admin = User.objects.create(username="admin@example.com", email="admin@example.com")
        self.team.admins.add(self.admin)

        self.event = Event.objects.create(
            title="Sectionals",
            start_date="2026-11-01",
            end_date="2026-11-03",
            team_registration_start_date="2026-10-01",
            team_registration_end_date="2026-10-10",
            player_registration_start_date=today() - datetime.timedelta(days=1),
            player_registration_end_date=today() + datetime.timedelta(days=10),
            series=self.series,
        )
        self.tournament = Tournament.objects.create(event=self.event)
        self.tournament.teams.add(self.team)

        self.playing = self.rostered("playing@example.com", Role.DEFAULT, is_playing=True)
        self.staff = self.rostered("staff@example.com", Role.MANAGER, is_playing=False)

        self.client.force_login(self.admin)

    def rostered(self, email: str, role: str, is_playing: bool) -> Registration:
        player = make_player(email)
        Subscription.objects.create(
            player=player,
            season=self.season,
            plan=SubscriptionPlan.objects.get(
                season=self.season, type=SubscriptionType.objects.get(slug="regular")
            ),
            is_active=True,
            waiver_valid=True,
            coc_agreed=True,
            start_date=self.season.start_date,
            end_date=self.season.end_date,
        )
        SeriesRegistration.objects.create(
            series=self.series, team=self.team, player=player, role=role
        )
        return Registration.objects.create(
            event=self.event, team=self.team, player=player, is_playing=is_playing
        )

    def roster_url(self, registration: Registration) -> str:
        return f"/api/tournament/{self.event.id}/team/{self.team.id}/roster/{registration.id}"

    def test_a_promotion_cannot_over_fill_a_full_event(self) -> None:
        # Staff first take a playing spot on the series roster...
        series_registration = SeriesRegistration.objects.get(player=self.staff.player)
        self.assertIsNone(change_series_role(series_registration, Role.DEFAULT))

        # ... then try to carry it onto an event whose one spot is taken.
        response = self.client.put(
            self.roster_url(self.staff),
            data={"role": Role.DEFAULT, "is_playing": True},
            content_type="application/json",
        )
        self.assertEqual(400, response.status_code)
        self.assertIn("1 total players", response.json()["message"])
        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_playing)

    def test_a_promotion_within_the_cap_is_allowed(self) -> None:
        self.series.event_max_players_total = 2
        self.series.save()
        series_registration = SeriesRegistration.objects.get(player=self.staff.player)
        self.assertIsNone(change_series_role(series_registration, Role.DEFAULT))

        response = self.client.put(
            self.roster_url(self.staff),
            data={"role": Role.DEFAULT, "is_playing": True},
            content_type="application/json",
        )
        self.assertEqual(200, response.status_code)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_playing)

    def test_a_promotion_in_the_late_window_is_allowed(self) -> None:
        # The page says rostering is open until the late fee ends.
        self.series.event_max_players_total = 2
        self.series.save()
        Event.objects.filter(pk=self.event.pk).update(
            player_registration_end_date=today() - datetime.timedelta(days=1),
            player_late_penalty_end_date=today() + datetime.timedelta(days=3),
        )
        series_registration = SeriesRegistration.objects.get(player=self.staff.player)
        self.assertIsNone(change_series_role(series_registration, Role.DEFAULT))

        response = self.client.put(
            self.roster_url(self.staff),
            data={"role": Role.DEFAULT, "is_playing": True},
            content_type="application/json",
        )
        self.assertEqual(200, response.status_code, response.content)

    def test_a_place_paid_at_the_non_player_fee_cannot_be_promoted_here(self) -> None:
        self.series.event_max_players_total = 2
        self.series.save()
        Event.objects.filter(pk=self.event.pk).update(player_fee=100000, non_player_fee=30000)
        series_registration = SeriesRegistration.objects.get(player=self.staff.player)
        self.assertIsNone(change_series_role(series_registration, Role.DEFAULT))

        response = self.client.put(
            self.roster_url(self.staff),
            data={"role": Role.DEFAULT, "is_playing": True},
            content_type="application/json",
        )
        self.assertEqual(400, response.status_code)
        self.assertIn("player fee", response.json()["message"])
        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_playing)


class TestSeriesRoleEndpoint(TestCase):
    """PUT /series/{slug}/team/{slug}/roster/{id}/role, as a team admin would."""

    def setUp(self) -> None:
        self.season = Season.objects.get(name="Season 2026-2027")
        self.series = make_series(self.season)
        self.series.series_roster_max_players = 1
        self.series.save()
        self.team = Team.objects.create(name="Team A")
        self.series.teams.add(self.team)
        self.admin = User.objects.create(username="admin@example.com", email="admin@example.com")
        self.team.admins.add(self.admin)
        self.client.force_login(self.admin)

    def rostered(self, email: str, slug: str, role: str) -> SeriesRegistration:
        player = make_player(email)
        Subscription.objects.create(
            player=player,
            season=self.season,
            plan=SubscriptionPlan.objects.get(season=self.season, type__slug=slug),
            is_active=True,
            waiver_valid=True,
            coc_agreed=True,
            start_date=self.season.start_date,
            end_date=self.season.end_date,
        )
        registration, error = register_player(self.series, self.team, player, role)
        assert registration is not None, error  # noqa: S101 - narrows the type
        return registration

    def put_role(
        self, registration: SeriesRegistration, role: str, series: str = "", team: str = ""
    ) -> Any:
        url = (
            f"/api/series/{series or self.series.slug}/team/{team or self.team.slug}"
            f"/roster/{registration.id}/role"
        )
        return self.client.put(url, data={"role": role}, content_type="application/json")

    def assert_role(self, registration: SeriesRegistration, role: str) -> None:
        registration.refresh_from_db()
        self.assertEqual(role, registration.role)

    def test_a_team_admin_can_change_a_role(self) -> None:
        registration = self.rostered("cap@example.com", "regular", Role.DEFAULT)
        response = self.put_role(registration, Role.CAPTAIN)
        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual(Role.CAPTAIN, response.json()["role"])
        self.assert_role(registration, Role.CAPTAIN)

    def test_someone_who_is_not_a_team_admin_is_refused(self) -> None:
        registration = self.rostered("cap@example.com", "regular", Role.DEFAULT)
        self.client.force_login(User.objects.create(username="nosy", email="nosy@example.com"))
        response = self.put_role(registration, Role.CAPTAIN)
        self.assertEqual(401, response.status_code)
        self.assert_role(registration, Role.DEFAULT)

    def test_an_invalid_role_is_refused(self) -> None:
        registration = self.rostered("cap@example.com", "regular", Role.DEFAULT)
        response = self.put_role(registration, "BOSS")
        self.assertEqual(400, response.status_code)
        self.assertEqual("Invalid role", response.json()["message"])
        self.assert_role(registration, Role.DEFAULT)

    def test_an_unknown_series_team_or_registration_is_refused(self) -> None:
        registration = self.rostered("cap@example.com", "regular", Role.DEFAULT)
        for response in (
            self.put_role(registration, Role.CAPTAIN, series="nope"),
            self.put_role(registration, Role.CAPTAIN, team="nope"),
        ):
            self.assertEqual(400, response.status_code)
            self.assertEqual("Series/Team does not exist", response.json()["message"])

        # A registration on another team's roster is not this team's to change.
        other = Team.objects.create(name="Team B")
        other.admins.add(self.admin)
        response = self.put_role(registration, Role.CAPTAIN, team=str(other.slug))
        self.assertEqual(400, response.status_code)
        self.assertEqual("Registration does not exist", response.json()["message"])
        self.assert_role(registration, Role.DEFAULT)

    def test_a_promotion_the_subscription_does_not_cover_is_refused(self) -> None:
        registration = self.rostered("coach@example.com", "community", Role.COACH)
        response = self.put_role(registration, Role.DEFAULT)
        self.assertEqual(400, response.status_code)
        self.assertIn("does not cover playing", response.json()["message"])
        self.assert_role(registration, Role.COACH)

    def test_a_promotion_past_the_roster_cap_is_refused(self) -> None:
        self.rostered("player@example.com", "regular", Role.DEFAULT)
        manager = self.rostered("manager@example.com", "regular", Role.MANAGER)
        response = self.put_role(manager, Role.DEFAULT)
        self.assertEqual(400, response.status_code)
        self.assertIn("Only 1 players", response.json()["message"])
        self.assert_role(manager, Role.MANAGER)

    def test_an_invitation_with_an_invalid_role_is_refused(self) -> None:
        player = make_player("invitee@example.com")
        response = self.client.post(
            f"/api/series/{self.series.slug}/team/{self.team.slug}/invitation",
            data={"to_player_id": player.id, "expires_on": None, "role": "BOSS"},
            content_type="application/json",
        )
        self.assertEqual(400, response.status_code)
        self.assertEqual("Invalid role", response.json()["message"])
        self.assertFalse(SeriesRosterInvitation.objects.exists())


class InvitationCase(TestCase):
    def setUp(self) -> None:
        self.season = Season.objects.get(name="Season 2026-2027")
        self.series = make_series(self.season)
        self.team = Team.objects.create(name="Team A")
        self.series.teams.add(self.team)
        self.admin = User.objects.create(username="admin@example.com", email="admin@example.com")
        self.co_admin = User.objects.create(username="co@example.com", email="co@example.com")
        self.team.admins.add(self.admin, self.co_admin)
        self.ward = make_player("ward@example.com")
        Subscription.objects.create(
            player=self.ward,
            season=self.season,
            plan=SubscriptionPlan.objects.get(season=self.season, type__slug="regular"),
            is_active=True,
            waiver_valid=True,
            coc_agreed=True,
            start_date=self.season.start_date,
            end_date=self.season.end_date,
        )
        self.invitation = SeriesRosterInvitation.objects.create(
            series=self.series, team=self.team, from_user=self.admin, to_player=self.ward
        )

    def revoke(self) -> Any:
        return self.client.delete(f"/api/series/invitation/{self.invitation.id}")

    def respond(self, action: str) -> Any:
        return self.client.put(f"/api/series/invitation/{self.invitation.id}/{action}")

    def sent(self) -> Any:
        return self.client.get(
            f"/api/series/{self.series.slug}/team/{self.team.slug}/invitations-sent"
        )


class TestSeriesInvitationPermissions(InvitationCase):
    def test_a_co_admin_sees_invitations_another_admin_sent(self) -> None:
        self.client.force_login(self.co_admin)
        self.assertEqual([self.invitation.id], [i["id"] for i in self.sent().json()])

    def test_a_co_admin_can_revoke_another_admins_invitation(self) -> None:
        self.client.force_login(self.co_admin)
        self.assertEqual(200, self.revoke().status_code)
        self.invitation.refresh_from_db()
        self.assertEqual(SeriesRosterInvitation.Status.REVOKED, self.invitation.status)

    def test_an_admin_of_another_team_cannot_revoke(self) -> None:
        other = Team.objects.create(name="Team B")
        outsider = User.objects.create(username="out@example.com", email="out@example.com")
        other.admins.add(outsider)
        self.client.force_login(outsider)
        self.assertEqual(401, self.revoke().status_code)
        self.invitation.refresh_from_db()
        self.assertEqual(SeriesRosterInvitation.Status.PENDING, self.invitation.status)

    def test_a_guardian_can_accept_for_their_ward(self) -> None:
        guardian = User.objects.create(username="mum@example.com", email="mum@example.com")
        Player.objects.filter(pk=self.ward.pk).update(
            date_of_birth=today() - datetime.timedelta(days=15 * 365)
        )
        Guardianship.objects.create(user=guardian, player=self.ward, relation="MO")
        self.client.force_login(guardian)
        response = self.respond("accept")
        self.assertEqual(200, response.status_code, response.content)
        self.invitation.refresh_from_db()
        self.assertEqual(SeriesRosterInvitation.Status.ACCEPTED, self.invitation.status)

    def test_a_guardian_can_decline_for_their_ward(self) -> None:
        guardian = User.objects.create(username="mum@example.com", email="mum@example.com")
        Player.objects.filter(pk=self.ward.pk).update(
            date_of_birth=today() - datetime.timedelta(days=15 * 365)
        )
        Guardianship.objects.create(user=guardian, player=self.ward, relation="MO")
        self.client.force_login(guardian)
        self.assertEqual(200, self.respond("decline").status_code)
        self.invitation.refresh_from_db()
        self.assertEqual(SeriesRosterInvitation.Status.DECLINED, self.invitation.status)

    def test_a_stranger_or_staff_cannot_answer_for_a_player(self) -> None:
        staff = User.objects.create(username="s@example.com", email="s@example.com", is_staff=True)
        for user in (self.admin, staff):
            self.client.force_login(user)
            self.assertEqual(401, self.respond("accept").status_code)
            self.assertEqual(401, self.respond("decline").status_code)
        self.invitation.refresh_from_db()
        self.assertEqual(SeriesRosterInvitation.Status.PENDING, self.invitation.status)

    def test_the_player_can_still_accept(self) -> None:
        self.client.force_login(self.ward.user)
        self.assertEqual(200, self.respond("accept").status_code)

    def test_an_answered_invitation_says_how_without_saying_you(self) -> None:
        self.client.force_login(self.guardian_of_ward())
        self.invitation.rsvp_date = datetime.date(2026, 9, 1)
        for status, action, message in (
            (
                SeriesRosterInvitation.Status.ACCEPTED,
                "accept",
                "This invitation was already accepted on 2026-09-01",
            ),
            (
                SeriesRosterInvitation.Status.DECLINED,
                "decline",
                "This invitation was already declined on 2026-09-01",
            ),
        ):
            self.invitation.status = status
            self.invitation.save()
            response = self.respond(action)
            self.assertEqual(400, response.status_code)
            self.assertEqual(message, response.json()["message"])

    def test_someone_else_is_told_who_can_answer(self) -> None:
        self.client.force_login(self.admin)
        response = self.respond("accept")
        self.assertEqual(
            "Only the invited player or their guardian can answer this invitation",
            response.json()["message"],
        )

    def test_a_missing_invitation_says_so(self) -> None:
        self.client.force_login(self.ward.user)
        missing = self.invitation.id + 1000
        for response in (
            self.client.put(f"/api/series/invitation/{missing}/accept"),
            self.client.put(f"/api/series/invitation/{missing}/decline"),
            self.client.delete(f"/api/series/invitation/{missing}"),
        ):
            self.assertEqual(400, response.status_code)
            self.assertIn("does not exist", response.json()["message"])

    def guardian_of_ward(self) -> User:
        guardian = User.objects.create(username="mum@example.com", email="mum@example.com")
        Player.objects.filter(pk=self.ward.pk).update(
            date_of_birth=today() - datetime.timedelta(days=15 * 365)
        )
        Guardianship.objects.create(user=guardian, player=self.ward, relation="MO")
        return guardian

    def test_a_guardian_of_another_player_is_refused(self) -> None:
        other = make_player("other@example.com")
        guardian = User.objects.create(username="dad@example.com", email="dad@example.com")
        Guardianship.objects.create(user=guardian, player=other, relation="FA")
        self.client.force_login(guardian)
        self.assertEqual(401, self.respond("accept").status_code)
        self.assertEqual(401, self.respond("decline").status_code)

    def test_an_accepted_invitation_cannot_be_revoked(self) -> None:
        self.client.force_login(self.ward.user)
        self.respond("accept")
        self.client.force_login(self.admin)
        response = self.revoke()
        self.assertEqual(400, response.status_code)
        self.invitation.refresh_from_db()
        self.assertEqual(SeriesRosterInvitation.Status.ACCEPTED, self.invitation.status)

    def test_a_revoked_invitation_says_so_on_accept_and_decline(self) -> None:
        self.client.force_login(self.admin)
        self.revoke()
        self.client.force_login(self.ward.user)
        for action in ("accept", "decline"):
            response = self.respond(action)
            self.assertEqual(400, response.status_code)
            self.assertEqual("This invitation has been revoked", response.json()["message"])

    def test_an_invitation_past_its_date_cannot_be_answered(self) -> None:
        self.invitation.expires_on = today() - datetime.timedelta(days=1)
        self.invitation.save()
        self.client.force_login(self.ward.user)
        for action in ("accept", "decline"):
            response = self.respond(action)
            self.assertEqual(400, response.status_code)
            self.assertEqual(
                "This invitation has expired. Ask the team admin to invite you again.",
                response.json()["message"],
            )
        self.invitation.refresh_from_db()
        self.assertEqual(SeriesRosterInvitation.Status.PENDING, self.invitation.status)

    @override_settings(EMAIL_SECRET_KEY="secret")  # noqa: S106
    def test_the_email_links_refuse_an_invitation_past_its_date_too(self) -> None:
        self.invitation.expires_on = today() - datetime.timedelta(days=1)
        self.invitation.save()
        token = generate_invitation_token(self.invitation.id)
        for action in ("accept", "decline"):
            response = self.client.get(f"/api/series/invitation/{action}", {"token": token})
            self.assertEqual(400, response.status_code)
            self.assertIn("has expired", response.json()["message"])

    @override_settings(EMAIL_SECRET_KEY="secret")  # noqa: S106
    def test_the_details_link_shows_the_invitation_without_changing_it(self) -> None:
        token = generate_invitation_token(self.invitation.id)
        response = self.client.get("/api/series/invitation/details", {"token": token})
        self.assertEqual(200, response.status_code)
        body = response.json()
        self.assertEqual("Pending", body["status"])
        self.assertEqual(self.team.name, body["team"]["name"])
        self.assertEqual(self.admin.id, body["from_user"]["id"])
        self.assertEqual(self.series.name, body["series_name"])
        self.invitation.refresh_from_db()
        self.assertEqual(SeriesRosterInvitation.Status.PENDING, self.invitation.status)

    @override_settings(EMAIL_SECRET_KEY="secret")  # noqa: S106
    def test_the_details_link_reports_a_pending_invitation_past_its_date_as_expired(self) -> None:
        self.invitation.expires_on = today() - datetime.timedelta(days=1)
        self.invitation.save()
        token = generate_invitation_token(self.invitation.id)
        response = self.client.get("/api/series/invitation/details", {"token": token})
        self.assertEqual("Expired", response.json()["status"])

    def test_the_details_link_refuses_a_bad_token(self) -> None:
        response = self.client.get("/api/series/invitation/details", {"token": "nope"})
        self.assertEqual(400, response.status_code)

    def test_the_last_day_still_counts(self) -> None:
        self.invitation.expires_on = today()
        self.invitation.save()
        self.client.force_login(self.ward.user)
        self.assertEqual(200, self.respond("decline").status_code)

    def test_a_guardian_without_a_player_sees_their_wards_pending_invitations(self) -> None:
        self.client.force_login(self.guardian_of_ward())
        response = self.client.get(f"/api/series/{self.series.slug}/invitations-received")
        self.assertEqual([self.invitation.id], [i["id"] for i in response.json()])

    def test_a_guardian_who_plays_sees_their_ward_rows_too(self) -> None:
        guardian = self.guardian_of_ward()
        Player.objects.create(user=guardian, date_of_birth="1980-01-01")
        self.client.force_login(guardian)
        for url in (
            f"/api/series/{self.series.slug}/invitations-received",
            f"/api/series/{self.series.slug}/team/{self.team.slug}/invitations-received",
        ):
            rows = self.client.get(url).json()
            self.assertEqual([self.invitation.id], [i["id"] for i in rows])
            self.assertEqual(self.ward.id, rows[0]["to_player"]["id"])

        self.invitation.status = SeriesRosterInvitation.Status.DECLINED
        self.invitation.save()
        url = f"/api/series/{self.series.slug}/invitations-received"
        self.assertEqual([], self.client.get(url).json())


class TestLapsedInvitations(InvitationCase):
    """A pending invitation past its expiry date is no longer live."""

    def lapse(self) -> None:
        SeriesRosterInvitation.objects.filter(pk=self.invitation.pk).update(
            expires_on=today() - datetime.timedelta(days=1)
        )

    def test_a_lapsed_invitation_does_not_block_inviting_the_player_again(self) -> None:
        self.assertFalse(can_invite_player_to_series_roster(self.series, self.team, self.ward)[0])
        self.lapse()
        self.assertTrue(can_invite_player_to_series_roster(self.series, self.team, self.ward)[0])

    def test_a_lapsed_invitation_does_not_count_toward_the_roster_cap(self) -> None:
        Series.objects.filter(pk=self.series.pk).update(series_roster_max_players=1)
        self.series.refresh_from_db()
        other = make_player("other@example.com")
        self.assertFalse(can_invite_player_to_series_roster(self.series, self.team, other)[0])
        self.lapse()
        self.assertTrue(can_invite_player_to_series_roster(self.series, self.team, other)[0])

    def test_the_invitation_lists_report_a_lapsed_one_as_expired(self) -> None:
        self.lapse()
        self.client.force_login(self.admin)
        self.assertEqual(["Expired"], [i["status"] for i in self.sent().json()])
        self.client.force_login(self.ward.user)
        got = self.client.get(f"/api/series/{self.series.slug}/invitations-received").json()
        self.assertEqual(["Expired"], [i["status"] for i in got])
