from django.test import TestCase

from server.season.models import Season
from server.servicerequests.models import (
    ServiceRequest,
    ServiceRequestStatus,
    ServiceRequestType,
)
from server.subscription import catalog, sponsorship
from server.subscription.models import SponsorshipGrant

from .test_subscription_model import make_player


class TestGrants(TestCase):
    def setUp(self) -> None:
        self.s25 = Season.objects.get(name="Season 2025-2026")
        self.s26 = Season.objects.get(name="Season 2026-2027")
        self.player = make_player("i@example.com")

    def test_a_grant_counts_only_for_its_own_season(self) -> None:
        sponsorship.grant(self.player, self.s25)
        self.assertTrue(sponsorship.has_grant(self.player, self.s25))
        self.assertFalse(sponsorship.has_grant(self.player, self.s26))

    def test_granting_twice_changes_nothing(self) -> None:
        first = sponsorship.grant(self.player, self.s26)
        second = sponsorship.grant(self.player, self.s26)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(SponsorshipGrant.objects.count(), 1)

    def test_approving_a_request_grants_its_season(self) -> None:
        user = self.player.user
        request = ServiceRequest.objects.create(
            user=user,
            type=ServiceRequestType.REQUEST_SPONSORED_SUBSCRIPTION,
            message="please",
            season=self.s26,
        )
        request.service_players.add(self.player)

        request.status = ServiceRequestStatus.APPROVED
        request.save()

        self.assertTrue(sponsorship.has_grant(self.player, self.s26))

    def test_resaving_an_approved_request_does_not_grant_twice(self) -> None:
        user = self.player.user
        request = ServiceRequest.objects.create(
            user=user,
            type=ServiceRequestType.REQUEST_SPONSORED_SUBSCRIPTION,
            message="please",
            season=self.s26,
        )
        request.service_players.add(self.player)
        request.status = ServiceRequestStatus.APPROVED
        request.save()
        request.save()

        self.assertEqual(
            SponsorshipGrant.objects.filter(player=self.player, season=self.s26).count(), 1
        )


class TestSeasonWithNoPlans(TestCase):
    def test_a_season_nobody_has_priced_yet_offers_nothing(self) -> None:
        empty = Season.objects.create(
            name="Season 2030-2031", start_date="2030-08-01", end_date="2031-07-31"
        )
        self.assertEqual(list(catalog.plans_for(empty)), [])
        self.assertIsNone(catalog.plan_for(empty, "regular"))


class TestRequestingSponsorship(TestCase):
    def setUp(self) -> None:
        self.player = make_player("j@example.com")
        self.client.force_login(self.player.user)

    def request_for(self, season_id: int | None) -> tuple[int, dict[str, object]]:
        response = self.client.post(
            "/api/service-requests/",
            data={
                "type": ServiceRequestType.REQUEST_SPONSORED_SUBSCRIPTION,
                "message": "please",
                "service_player_ids": [self.player.id],
                "season_id": season_id,
            },
            content_type="application/json",
        )
        return response.status_code, response.json()

    def test_a_request_names_the_season_it_is_for(self) -> None:
        s26 = Season.objects.get(name="Season 2026-2027")
        status, body = self.request_for(s26.id)
        self.assertEqual(status, 200)
        self.assertEqual(body["season"], s26.id)

    def test_a_season_with_no_discounted_tier_on_sale_is_refused(self) -> None:
        # 2025-26's plans are seeded but no longer on sale.
        s25 = Season.objects.get(name="Season 2025-2026")
        self.assertEqual(self.request_for(s25.id)[0], 400)
        self.assertEqual(self.request_for(None)[0], 400)
        self.assertFalse(ServiceRequest.objects.exists())
