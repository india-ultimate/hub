"""Partners shown on tournament pages, and the visits and clicks they get."""

from typing import Any, cast
from unittest import mock
from urllib.parse import parse_qs, urlparse

from django.core.exceptions import ValidationError
from django.db.models import QuerySet
from django.test import TestCase
from django.utils.timezone import now

from server.cache import net, store
from server.cache.invalidation import watched_models
from server.core.models import User
from server.duplicates.players.merge import merge_accounts
from server.partners import counts
from server.partners.models import (
    Link,
    Partner,
    PartnerClickDay,
    TournamentPartner,
    TournamentVisitDay,
)
from server.tests.base import ApiBaseTestCase
from server.tests.test_cache_no_flush import FlowMixin
from server.tests.test_cache_store import CacheTestCase

PHONE = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36"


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
        partners = self.client.get(self.pages["query id"]).json()["partners"]
        self.assertEqual(["Fast and Up"], [p["name"] for p in partners])


class PartnerCase(ApiBaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.partner = make_partner()
        self.placement = TournamentPartner.objects.create(
            tournament=self.tournament, partner=self.partner, role="Hydration partner"
        )
        self.client.defaults["HTTP_USER_AGENT"] = PHONE

    def clicks(self, link: str = "shop") -> int:
        row = PartnerClickDay.objects.filter(placement=self.placement, link=link).first()
        return row.count if row else 0

    def visits(self) -> int:
        row = TournamentVisitDay.objects.filter(tournament=self.tournament).first()
        return row.count if row else 0

    def visit(self, tournament_id: int | None = None, **headers: Any) -> Any:
        return self.client.post(
            "/api/partners/visit",
            {"tournament_id": tournament_id or self.tournament.id},
            content_type="application/json",
            **headers,
        )

    def go(self, link: str = "shop", placement_id: int | None = None, **headers: Any) -> Any:
        return self.client.get(
            f"/api/partners/go/{placement_id or self.placement.id}/{link}", **headers
        )


class TestPartnerCounting(PartnerCase):
    def test_visit_counts_once_per_call_per_day(self) -> None:
        self.assertEqual(204, self.visit().status_code)
        self.assertEqual(204, self.visit().status_code)
        self.assertEqual(2, self.visits())
        self.assertEqual(counts.today(), TournamentVisitDay.objects.get().date)

    def test_visit_unknown_tournament_404(self) -> None:
        self.assertEqual(404, self.visit(999999).status_code)

    def test_visit_by_bot_not_counted(self) -> None:
        self.assertEqual(204, self.visit(HTTP_USER_AGENT="Googlebot/2.1").status_code)
        self.assertEqual(0, self.visits())

    def test_go_redirects_with_utm(self) -> None:
        r = self.go()
        self.assertEqual(302, r.status_code)
        query = parse_qs(urlparse(r["Location"]).query)
        self.assertTrue(r["Location"].startswith("https://fastandup.in/shop?"))
        self.assertEqual(["hub"], query["ref"])
        self.assertEqual(["indiaultimate_hub"], query["utm_source"])
        self.assertEqual(["partner"], query["utm_medium"])
        self.assertEqual([self.tournament.event.slug], query["utm_campaign"])
        self.assertEqual("no-store", r["Cache-Control"])
        self.assertEqual(1, self.clicks())

    def test_go_keeps_existing_utm(self) -> None:
        self.partner.shop_url = "https://fastandup.in/?utm_source=insta"
        self.partner.save()
        query = parse_qs(urlparse(self.go()["Location"]).query)
        self.assertEqual(["insta"], query["utm_source"])
        self.assertEqual(["partner"], query["utm_medium"])

    def test_go_head_and_prefetch_not_counted(self) -> None:
        self.assertEqual(
            302, self.client.head(f"/api/partners/go/{self.placement.id}/shop").status_code
        )
        self.assertEqual(302, self.go(HTTP_SEC_PURPOSE="prefetch").status_code)
        self.assertEqual(302, self.go(HTTP_PURPOSE="prefetch").status_code)
        self.assertEqual(0, self.clicks())

    def test_go_unknown_link_404(self) -> None:
        self.partner.instagram_url = ""
        self.partner.save()
        self.assertEqual(404, self.go("instagram").status_code)
        self.assertEqual(404, self.go("tiktok").status_code)
        self.assertEqual(404, self.go(placement_id=999999).status_code)

    def test_go_removed_placement_redirects_without_counting(self) -> None:
        self.placement.removed_at = now()
        self.placement.save()
        self.assertEqual(302, self.go().status_code)
        self.assertEqual(0, self.clicks())

    def test_go_is_never_cached(self) -> None:
        self.go()
        self.go()
        self.assertEqual(2, self.clicks())

    def test_counting_does_not_bump_epochs(self) -> None:
        with (
            mock.patch.object(store, "bump_epoch") as epoch,
            mock.patch.object(store, "bump") as bump,
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.visit()
            self.go()
        epoch.assert_not_called()
        bump.assert_not_called()

    def test_bump_survives_a_race(self) -> None:
        TournamentVisitDay.objects.create(tournament=self.tournament, date=counts.today())
        real_update = QuerySet.update
        calls: list[int] = []

        def unseen_first(rows: Any, **fields: Any) -> int:
            calls.append(1)
            return 0 if len(calls) == 1 else real_update(rows, **fields)

        with mock.patch.object(QuerySet, "update", autospec=True, side_effect=unseen_first):
            counts.bump(TournamentVisitDay, tournament_id=self.tournament.id, date=counts.today())
        self.assertEqual(1, self.visits())


class TestPublicPartners(PartnerCase):
    def page(self) -> dict[str, Any]:
        r = self.client.get(f"/api/tournament?slug={self.tournament.event.slug}")
        self.assertEqual(200, r.status_code, r.content)
        return cast(dict[str, Any], r.json())

    def test_tournament_response_lists_live_partners_in_order(self) -> None:
        star = make_partner("Star Health", website_url="https://starhealth.in")
        gone = make_partner("Gone Co", website_url="https://gone.in")
        self.placement.order = 2
        self.placement.save()
        TournamentPartner.objects.create(
            tournament=self.tournament, partner=star, role="Medical partner", order=1
        )
        TournamentPartner.objects.create(
            tournament=self.tournament, partner=gone, role="Discs", removed_at=now()
        )
        partners = self.page()["partners"]
        self.assertEqual(["Star Health", "Fast&Up"], [p["name"] for p in partners])
        self.assertEqual("Medical", partners[0]["short_role"])

    def test_public_partner_keys_are_exact(self) -> None:
        (partner,) = self.page()["partners"]
        self.assertEqual(
            {"id", "role", "short_role", "note", "name", "logo", "main", "links"}, set(partner)
        )
        for link in partner["links"]:
            self.assertEqual({"kind", "href"}, set(link))
        go = f"/api/partners/go/{self.placement.id}"
        self.assertEqual(f"{go}/shop", partner["main"])
        self.assertEqual(
            [
                {"kind": "shop", "href": f"{go}/shop"},
                {"kind": "instagram", "href": f"{go}/instagram"},
            ],
            partner["links"],
        )
        self.assertIn("partner_logos/logo", partner["logo"])

    def test_public_response_has_no_raw_urls(self) -> None:
        r = self.client.get(f"/api/tournament?slug={self.tournament.event.slug}")
        self.assertNotIn(b"fastandup.in", r.content)
        self.assertNotIn(b"instagram.com", r.content)

    def test_no_partners_is_empty_list(self) -> None:
        self.placement.delete()
        self.assertEqual([], self.page()["partners"])
