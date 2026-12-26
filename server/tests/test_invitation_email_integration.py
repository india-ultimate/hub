"""The invitation link in the email: a page that asks, and acts only on a click."""

import datetime
import os
from contextlib import ExitStack

import pytest
from django.test import override_settings
from seleniumbase import BaseCase

from server.core.models import Player, Team
from server.series.models import Role, SeriesRegistration, SeriesRosterInvitation
from server.series.utils import generate_invitation_token
from server.subscription.models import Subscription, SubscriptionPlan
from server.tests import test_subscription_integration as subscription_flows
from server.tests import test_ui
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_eligibility import make_series
from server.utils import today

Status = SeriesRosterInvitation.Status


@pytest.mark.django_db(transaction=True)
class TestInvitationEmailIntegration(BaseCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def setUp(self, masterqa_mode: bool = False) -> None:
        super().setUp()
        season = subscription_flows.seed_catalog()
        series = make_series(season)
        self.team = Team.objects.create(name="Goosebumps")
        series.teams.add(self.team)
        admin = test_ui.make_player("admin@example.com", first="Ada", last="Min")
        self.team.admins.add(admin)
        invited = test_ui.make_player("kiran@example.com", first="Kiran", last="Rao")
        Subscription.objects.create(
            player=Player.objects.get(user=invited),
            season=season,
            plan=SubscriptionPlan.objects.get(season=season, type__slug="regular"),
            is_active=True,
            waiver_valid=True,
            coc_agreed=True,
            start_date=season.start_date,
            end_date=season.end_date,
        )
        self.invitation = SeriesRosterInvitation.objects.create(
            series=series,
            team=self.team,
            from_user=admin,
            to_player=Player.objects.get(user=invited),
            role=Role.COACH,
        )

    def link(self, action: str) -> str:
        # The server was started with this key; this process read its settings earlier.
        with override_settings(EMAIL_SECRET_KEY=os.environ["EMAIL_SECRET_KEY"]):
            token = generate_invitation_token(self.invitation.id)
        return f"{APP_URL}/invitation/{action}?token={token}"

    def status(self) -> str:
        self.invitation.refresh_from_db()
        return self.invitation.status

    def test_opening_the_decline_link_changes_nothing_until_a_click(self) -> None:
        self.open(self.link("decline"))
        self.assert_text("Goosebumps", "h2")
        self.assert_text("Ada Min")
        self.assert_element('button:contains("Accept")')
        self.assert_element('button:contains("Decline")')
        self.assertEqual(Status.PENDING, self.status())

        self.click('button:contains("Accept")')
        self.assert_text("Invitation accepted")
        self.assert_element('a:contains("Go to Homepage")')
        self.assert_element_absent('button:contains("Decline")')
        self.assertEqual(Status.ACCEPTED, self.status())
        self.assertTrue(SeriesRegistration.objects.filter(team=self.team, role=Role.COACH).exists())

    def test_declining_from_the_accept_link(self) -> None:
        self.open(self.link("accept"))
        self.click('button:contains("Decline")')
        self.assert_text("Invitation declined")
        self.assertEqual(Status.DECLINED, self.status())

    def test_an_invitation_already_answered_shows_no_buttons(self) -> None:
        self.invitation.status = Status.DECLINED
        self.invitation.save()
        self.open(self.link("accept"))
        self.assert_text("This invitation was declined")
        self.assert_element_absent('button:contains("Accept")')
        self.assert_element_absent('button:contains("Decline")')
        self.assert_element('a:contains("Go to Homepage")')

    def test_the_page_does_not_leave_by_itself(self) -> None:
        self.open(self.link("accept"))
        self.assert_text("Goosebumps", "h2")
        self.assert_text_not_visible("Redirecting")
        self.assert_element('button:contains("Accept")')

    def test_a_link_without_a_token_still_leads_home(self) -> None:
        self.open(f"{APP_URL}/invitation/accept")
        self.assert_text("Invalid invitation link")
        self.assert_element('a:contains("Go to Homepage")')
        self.assert_text_not_visible("Loading your invitation")

    def test_the_card_says_the_series_and_the_role(self) -> None:
        self.open(self.link("accept"))
        self.assert_text("Club series")
        self.assert_text("Coach")

    def test_a_revoked_invitation_shows_no_buttons(self) -> None:
        self.invitation.status = Status.REVOKED
        self.invitation.save()
        self.open(self.link("accept"))
        self.assert_text("This invitation was revoked")
        self.assert_element_absent('button:contains("Accept")')

    def test_a_lapsed_invitation_shows_no_buttons(self) -> None:
        self.invitation.expires_on = today() - datetime.timedelta(days=1)
        self.invitation.save()
        self.open(self.link("accept"))
        self.assert_text("This invitation has expired")
        self.assert_element_absent('button:contains("Decline")')

    def test_a_refused_accept_shows_why_and_keeps_both_buttons(self) -> None:
        # A playing role needs a subscription; take it away so the server says no.
        Subscription.objects.all().delete()
        self.invitation.role = Role.DEFAULT
        self.invitation.save()
        self.open(self.link("accept"))
        self.click('button:contains("Accept")')
        self.assert_text("Subscription missing")
        self.assert_element('button:contains("Accept")')
        self.assert_element('button:contains("Decline")')
        self.assertEqual(Status.PENDING, self.status())
