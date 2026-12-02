"""Partners shown on tournament pages, and the visits and clicks they get."""

from typing import Any

from django.core.exceptions import ValidationError
from django.test import TestCase

from server.cache import net
from server.cache.invalidation import watched_models
from server.core.models import User
from server.duplicates.players.merge import merge_accounts
from server.partners.models import (
    Link,
    Partner,
    PartnerClickDay,
    TournamentPartner,
    TournamentVisitDay,
)
from server.tests.test_cache_no_flush import FlowMixin
from server.tests.test_cache_store import CacheTestCase


def make_partner(name: str = "Fast&Up", **fields: Any) -> Partner:
    fields.setdefault("logo", "partner_logos/logo.png")
    if not any(fields.get(f) for f in ("website_url", "shop_url", "instagram_url")):
        fields["shop_url"] = "https://fastandup.in/shop?ref=hub"
        fields["instagram_url"] = "https://instagram.com/fastandup"
    fields.setdefault("main_link", Link.SHOP if fields.get("shop_url") else Link.WEBSITE)
    return Partner.objects.create(name=name, **fields)


class TestPartnerModels(TestCase):
    def test_clean_requires_a_link(self) -> None:
        partner = Partner(name="X", logo="partner_logos/x.png", main_link=Link.WEBSITE)
        with self.assertRaises(ValidationError):
            partner.full_clean()

    def test_clean_requires_main_link_filled(self) -> None:
        partner = Partner(
            name="X", logo="partner_logos/x.png", shop_url="https://x.in", main_link=Link.INSTAGRAM
        )
        with self.assertRaises(ValidationError):
            partner.full_clean()

    def test_clean_rejects_non_http(self) -> None:
        for url in ("javascript:alert(1)", "ftp://x.in/file"):
            partner = Partner(
                name="X", logo="partner_logos/x.png", website_url=url, main_link=Link.WEBSITE
            )
            with self.assertRaises(ValidationError, msg=url):
                partner.full_clean()

    def test_links_order(self) -> None:
        partner = make_partner(
            website_url="https://starhealth.in",
            instagram_url="https://instagram.com/starhealth",
            main_link=Link.INSTAGRAM,
        )
        self.assertEqual(["instagram", "website"], partner.links())
        self.assertEqual("https://starhealth.in", partner.url("website"))

    def test_short_role(self) -> None:
        for role, short in (
            ("Medical partner", "Medical"),
            ("Hydration Partner", "Hydration"),
            ("Partner", "Partner"),
            ("Physio", "Physio"),
        ):
            self.assertEqual(short, TournamentPartner(role=role).short_role, role)

    def test_slug_unique(self) -> None:
        self.assertEqual("star-health", make_partner("Star Health").slug)
        self.assertEqual("star-health-2", make_partner("Star Health").slug)

    def test_counters_not_watched(self) -> None:
        for model in (TournamentVisitDay, PartnerClickDay):
            self.assertNotIn(model._meta.db_table, net.watched_tables())

    def test_partner_tables_watched(self) -> None:
        self.assertIn(Partner, watched_models())
        self.assertIn(TournamentPartner, watched_models())

    def test_account_merge_moves_partner_creator(self) -> None:
        primary = User.objects.create(username="a@x.com", email="a@x.com")
        duplicate = User.objects.create(username="b@x.com", email="b@x.com")
        partner = make_partner(created_by=duplicate)
        merge_accounts(primary, [duplicate], dry_run=False)
        partner.refresh_from_db()
        self.assertEqual(primary, partner.created_by)


class TestPartnerCache(FlowMixin, CacheTestCase):
    def assert_fresh_without_flush(self, write: Any) -> None:
        url = self.pages["query id"]
        self.client.get(url)
        self.assertEqual(0, self.get_counting(url)[1])
        epochs, _ = self.run_flow(write)
        self.assertEqual([], epochs)
        self.assertGreater(self.get_counting(url)[1], 0)

    def test_placement_edit_refreshes_tournament_page(self) -> None:
        partner = make_partner()
        self.assert_fresh_without_flush(
            lambda: TournamentPartner.objects.create(
                tournament=self.tournament, partner=partner, role="Hydration partner"
            )
        )

    def test_partner_edit_refreshes_pages_it_is_on(self) -> None:
        partner = make_partner()
        TournamentPartner.objects.create(
            tournament=self.tournament, partner=partner, role="Hydration"
        )

        def rename() -> None:
            partner.name = "Fast and Up"
            partner.save()

        self.assert_fresh_without_flush(rename)
