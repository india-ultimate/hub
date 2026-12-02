"""Partners shown on tournament pages, and the visits and clicks they get."""

import csv
import datetime
import tempfile
from io import StringIO
from typing import Any, cast
from unittest import mock
from urllib.parse import parse_qs, urlparse

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import QuerySet
from django.test import TestCase, override_settings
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
from server.season.models import Season
from server.tests.base import ApiBaseTestCase, create_event, create_tournament
from server.tests.test_announcement_editor import png
from server.tests.test_cache_no_flush import FlowMixin
from server.tests.test_cache_store import LOCMEM, CacheTestCase
from server.tests.test_subscription_admin import ADMIN_STORAGES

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

    def test_slug_survives_a_race(self) -> None:
        make_partner("Star Health")
        # A twin request took "star-health" between this save's check and its insert.
        with mock.patch.object(QuerySet, "exists", autospec=True, side_effect=[False, True, False]):
            self.assertEqual("star-health-2", make_partner("Star Health").slug)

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

    def test_share_link_changes_refresh_nothing(self) -> None:
        partner = make_partner()
        TournamentPartner.objects.create(tournament=self.tournament, partner=partner, role="X")
        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)
        url = f"/api/partners/{partner.slug}/share"
        for flow in (lambda: self.client.post(url), lambda: self.client.delete(url)):
            self.assertEqual(([], set()), self.run_flow(flow))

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

    @override_settings(CACHES=LOCMEM)
    def test_one_address_counts_a_limited_number_of_times(self) -> None:
        cache.clear()
        with mock.patch.object(counts, "PER_ADDRESS", 2):
            for _ in range(3):
                self.visit()
                self.go()
            self.visit(REMOTE_ADDR="10.0.0.9")
            self.go(REMOTE_ADDR="10.0.0.9")
        self.assertEqual(3, self.visits())
        self.assertEqual(3, self.clicks())

    def test_counting_works_without_a_cache(self) -> None:
        self.visit()
        self.go()
        self.assertEqual((1, 1), (self.visits(), self.clicks()))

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


@override_settings(STORAGES=ADMIN_STORAGES, MEDIA_ROOT=tempfile.mkdtemp())
class TestManagePartners(PartnerCase):
    def setUp(self) -> None:
        super().setUp()
        self.tournament.directors.add(self.user)
        self.client.force_login(self.user)
        self.other = create_tournament(create_event("South Regionals 2026"))
        self.staff = User.objects.create(username="staff@x.com", email="staff@x.com", is_staff=True)

    def send(self, method: str, url: str, data: Any = None) -> Any:
        return getattr(self.client, method)(url, data or {}, content_type="application/json")

    def create(self, **fields: Any) -> Any:
        data = {
            "name": "BLR Physio Co.",
            "instagram_url": "https://instagram.com/blrphysio",
            "main_link": "instagram",
            "logo": SimpleUploadedFile("logo.png", png(), content_type="image/png"),
            **fields,
        }
        return self.client.post("/api/partners/catalog", data)

    def manage(self, tournament_id: int | None = None) -> Any:
        return self.client.get(f"/api/partners/tournament/{tournament_id or self.tournament.id}")

    def add(self, partner: Partner, role: str = "Physio partner", note: str = "") -> Any:
        return self.send(
            "post",
            f"/api/partners/tournament/{self.tournament.id}",
            {"partner_id": partner.id, "role": role, "note": note},
        )

    def public_names(self) -> list[str]:
        r = self.client.get(f"/api/tournament?slug={self.tournament.event.slug}")
        return [p["name"] for p in r.json()["partners"]]

    def test_director_creates_catalog_partner_with_logo(self) -> None:
        r = self.create()
        self.assertEqual(200, r.status_code, r.content)
        partner = Partner.objects.get(name="BLR Physio Co.")
        self.assertEqual(self.user, partner.created_by)
        self.assertTrue(partner.logo.name.startswith("partner_logos/"))
        self.assertTrue(r.json()["editable"])

    def test_logo_must_be_image(self) -> None:
        r = self.create(logo=SimpleUploadedFile("logo.txt", b"hi", content_type="text/plain"))
        self.assertEqual(400, r.status_code)
        self.assertEqual("The logo must be an image.", r.json()["message"])

    def test_create_rejects_javascript_url(self) -> None:
        r = self.create(instagram_url="javascript:alert(1)")
        self.assertEqual(400, r.status_code)
        self.assertFalse(Partner.objects.filter(name="BLR Physio Co.").exists())

    def test_non_director_cannot_use_catalog(self) -> None:
        self.tournament.directors.remove(self.user)
        self.assertEqual(403, self.client.get("/api/partners/catalog?text=fast").status_code)
        self.assertEqual(403, self.create().status_code)

    def test_catalog_search(self) -> None:
        make_partner("Fast Physio", website_url="https://fp.in")
        r = self.client.get("/api/partners/catalog?text=fast")
        self.assertEqual(200, r.status_code)
        found = {p["name"]: p for p in r.json()}
        self.assertEqual({"Fast&Up", "Fast Physio"}, set(found))
        self.assertEqual(1, found["Fast&Up"]["used_at"])
        self.assertEqual(0, found["Fast Physio"]["used_at"])

    def test_director_adds_and_reorders_and_removes(self) -> None:
        star = make_partner("Star Health", website_url="https://starhealth.in")
        r = self.add(star, "Medical partner", "On-site medical team")
        self.assertEqual(200, r.status_code, r.content)
        self.assertEqual(["Fast&Up", "Star Health"], self.public_names())
        star_id = TournamentPartner.objects.get(partner=star).id
        r = self.send(
            "post",
            f"/api/partners/tournament/{self.tournament.id}/order",
            {"ids": [star_id, self.placement.id]},
        )
        self.assertEqual(200, r.status_code, r.content)
        self.assertEqual(["Star Health", "Fast&Up"], self.public_names())
        r = self.send("put", f"/api/partners/placement/{star_id}", {"role": "Medical"})
        self.assertEqual(200, r.status_code, r.content)
        self.assertEqual(204, self.send("delete", f"/api/partners/placement/{star_id}").status_code)
        self.assertEqual(["Fast&Up"], self.public_names())

    def test_reorder_needs_exactly_the_live_ids(self) -> None:
        r = self.send(
            "post", f"/api/partners/tournament/{self.tournament.id}/order", {"ids": [999999]}
        )
        self.assertEqual(400, r.status_code)

    def test_duplicate_add_is_refused(self) -> None:
        r = self.add(self.partner, "Hydration partner")
        self.assertEqual(400, r.status_code)
        self.assertEqual("Already a partner of this tournament", r.json()["message"])

    def test_re_adding_revives_with_old_clicks(self) -> None:
        PartnerClickDay.objects.create(
            placement=self.placement, link="shop", date=counts.today(), count=3
        )
        self.send("delete", f"/api/partners/placement/{self.placement.id}")
        self.assertEqual([], self.public_names())
        self.assertEqual(200, self.add(self.partner, "Hydration partner").status_code)
        (row,) = self.manage().json()["placements"]
        self.assertEqual(self.placement.id, row["id"])
        self.assertEqual(3, row["clicks"]["shop"])

    def test_director_cannot_touch_other_tournament(self) -> None:
        theirs = TournamentPartner.objects.create(
            tournament=self.other, partner=self.partner, role="Hydration"
        )
        self.assertEqual(403, self.manage(self.other.id).status_code)
        r = self.send(
            "post",
            f"/api/partners/tournament/{self.other.id}",
            {"partner_id": self.partner.id, "role": "X"},
        )
        self.assertEqual(403, r.status_code)
        self.assertEqual(
            403, self.send("put", f"/api/partners/placement/{theirs.id}", {"role": "Y"}).status_code
        )
        self.assertEqual(
            403, self.send("delete", f"/api/partners/placement/{theirs.id}").status_code
        )

    def test_director_cannot_edit_or_remove_iu_row(self) -> None:
        self.placement.added_by_iu = True
        self.placement.save()
        url = f"/api/partners/placement/{self.placement.id}"
        self.assertEqual(403, self.send("put", url, {"role": "Changed"}).status_code)
        self.assertEqual(403, self.send("delete", url).status_code)
        (row,) = self.manage().json()["placements"]
        self.assertFalse(row["editable"])

    def test_staff_add_is_marked_iu(self) -> None:
        self.client.force_login(self.staff)
        star = make_partner("Star Health", website_url="https://starhealth.in")
        self.assertEqual(200, self.add(star, "Medical partner").status_code)
        self.assertTrue(TournamentPartner.objects.get(partner=star).added_by_iu)

    def test_creator_loses_edit_once_iu_places_partner(self) -> None:
        self.create()
        partner = Partner.objects.get(name="BLR Physio Co.")
        url = f"/api/partners/catalog/{partner.id}"
        self.assertEqual(200, self.client.post(url, {"name": "BLR Physio"}).status_code)
        TournamentPartner.objects.create(
            tournament=self.other, partner=partner, role="Physio", added_by_iu=True
        )
        self.assertEqual(403, self.client.post(url, {"name": "Changed"}).status_code)
        self.assertEqual(
            403,
            self.client.post(f"/api/partners/catalog/{self.partner.id}", {"name": "X"}).status_code,
        )

    def test_creator_loses_edit_once_another_director_places_partner(self) -> None:
        self.create()
        partner = Partner.objects.get(name="BLR Physio Co.")
        TournamentPartner.objects.create(tournament=self.other, partner=partner, role="Physio")
        url = f"/api/partners/catalog/{partner.id}"
        self.assertEqual(403, self.client.post(url, {"name": "Changed"}).status_code)
        (row,) = self.client.get("/api/partners/catalog?text=BLR").json()
        self.assertFalse(row["editable"])
        self.client.force_login(self.staff)
        self.assertEqual(200, self.client.post(url, {"name": "Changed"}).status_code)

    def test_totals(self) -> None:
        TournamentVisitDay.objects.create(
            tournament=self.tournament, date=counts.today(), count=200
        )
        PartnerClickDay.objects.create(
            placement=self.placement, link="shop", date=counts.today(), count=9
        )
        self.assertEqual(
            {"visits": 200, "clicks": 9, "rate": 0.045}, self.manage().json()["totals"]
        )
        TournamentVisitDay.objects.all().delete()
        self.assertEqual(0, self.manage().json()["totals"]["rate"])

    def test_role_required_and_limits(self) -> None:
        star = make_partner("Star Health", website_url="https://starhealth.in")
        self.assertEqual(400, self.add(star, "").status_code)
        self.assertEqual(400, self.add(star, "x" * 41).status_code)
        self.assertEqual(400, self.add(star, "Medical", "n" * 81).status_code)
        self.assertEqual(200, self.add(star, "x" * 40, "n" * 80).status_code)


class TestPartnerReport(PartnerCase):
    """A is directed by D (self.user); P (Fast&Up) is on A and B; Q only on B."""

    def setUp(self) -> None:
        super().setUp()
        self.a, self.p = self.tournament, self.partner
        self.a.directors.add(self.user)
        self.b = create_tournament(create_event("South Regionals 2026"))
        self.q = make_partner("Star Health", website_url="https://starhealth.in")
        self.p_on_b = TournamentPartner.objects.create(
            tournament=self.b, partner=self.p, role="Hydration partner"
        )
        self.q_on_b = TournamentPartner.objects.create(
            tournament=self.b, partner=self.q, role="Medical partner"
        )
        self.day = counts.today()
        for tournament, visits in ((self.a, 100), (self.b, 300)):
            TournamentVisitDay.objects.create(tournament=tournament, date=self.day, count=visits)
        for placement, link, n in (
            (self.placement, "shop", 4),
            (self.placement, "instagram", 1),
            (self.p_on_b, "shop", 6),
            (self.q_on_b, "website", 9),
        ):
            PartnerClickDay.objects.create(placement=placement, link=link, date=self.day, count=n)
        self.staff = User.objects.create(username="staff@x.com", email="staff@x.com", is_staff=True)
        self.stranger = User.objects.create(username="s@x.com", email="s@x.com")
        self.client.force_login(self.user)

    def report(self, user: User | None = None, **params: Any) -> dict[str, Any]:
        if user is not None:
            self.client.force_login(user)
        r = self.client.get("/api/partners/report", {"period": "all", **params})
        self.assertEqual(200, r.status_code, r.content)
        return cast(dict[str, Any], r.json())

    def shared(self, token: str, **params: Any) -> Any:
        self.client.logout()
        return self.client.get(f"/api/partners/shared/{token}", {"period": "all", **params})

    def make_link(self, partner: Partner, user: User | None = None, *, new: bool = False) -> Any:
        if user is not None:
            self.client.force_login(user)
        return self.client.post(f"/api/partners/{partner.slug}/share{'?new=true' if new else ''}")

    def csv_rows(self, url: str, **params: Any) -> list[dict[str, str]]:
        r = self.client.get(url, {"period": "all", **params})
        self.assertEqual(200, r.status_code)
        return list(csv.DictReader(StringIO(r.content.decode())))

    def test_staff_sees_all_rows(self) -> None:
        rows = self.report(self.staff)["rows"]
        self.assertEqual(3, len(rows))

    def test_director_sees_only_own_tournament(self) -> None:
        data = self.report()
        self.assertEqual([self.a.id], [r["tournament_id"] for r in data["rows"]])
        self.assertEqual(
            [{"id": self.a.id, "title": self.a.event.title}], data["choices"]["tournaments"]
        )
        self.assertEqual([{"slug": self.p.slug, "name": self.p.name}], data["choices"]["partners"])
        self.assertEqual(
            {
                "events": 1,
                "visits": 100,
                "clicks": 5,
                "rate": 0.05,
                "visits_change": None,
                "clicks_change": None,
            },
            data["totals"],
        )

    def test_page_visits_are_not_summed_across_partners(self) -> None:
        totals = self.report(self.staff)["totals"]
        self.assertEqual(400, totals["visits"])
        self.assertEqual(20, totals["clicks"])

    def test_one_partner_across_events(self) -> None:
        data = self.report(self.staff, partner=self.p.slug)
        self.assertEqual({self.a.id, self.b.id}, {r["tournament_id"] for r in data["rows"]})
        self.assertEqual({"website": 0, "shop": 10, "instagram": 1}, data["links"])
        self.assertEqual("Fast&Up", data["header"]["name"])
        self.assertEqual(["Hydration partner"], data["header"]["roles"])
        self.assertEqual(2, data["header"]["events"])

    def test_stranger_sees_nothing(self) -> None:
        data = self.report(self.stranger)
        self.assertEqual([], data["rows"])
        self.assertEqual({"partners": [], "tournaments": []}, data["choices"])

    def test_invisible_filter_gives_empty_rows(self) -> None:
        self.assertEqual([], self.report(partner=self.q.slug)["rows"])
        self.assertEqual([], self.report(tournament=self.b.id)["rows"])
        self.assertIsNone(self.report(partner=self.q.slug)["share"])

    def test_bad_period_is_400(self) -> None:
        self.assertEqual(400, self.client.get("/api/partners/report", {"period": "x"}).status_code)

    def test_csv_obeys_visibility(self) -> None:
        rows = self.csv_rows("/api/partners/report.csv")
        self.assertEqual({self.a.event.title}, {r["event"] for r in rows})
        self.assertEqual("4", rows[0]["shop_clicks"])
        self.assertEqual("100", rows[0]["visits"])

    def test_csv_is_formula_safe(self) -> None:
        self.placement.role = '=HYPERLINK("x")'
        self.placement.save()
        (row,) = self.csv_rows("/api/partners/report.csv")
        self.assertEqual('\'=HYPERLINK("x")', row["role"])

    def test_period_filters_and_change(self) -> None:
        season = Season.containing(self.day)
        assert season is not None  # noqa: S101 - the fixtures cover today
        last = season.start_date - datetime.timedelta(days=10)
        TournamentVisitDay.objects.create(tournament=self.a, date=last, count=50)
        PartnerClickDay.objects.create(placement=self.placement, link="shop", date=last, count=10)
        Season.objects.create(
            name="Earlier season",
            start_date=season.start_date - datetime.timedelta(days=365),
            end_date=season.start_date - datetime.timedelta(days=1),
        )
        totals = self.report(partner=self.p.slug, period="season")["totals"]
        self.assertEqual(100, totals["visits"])
        self.assertEqual(1.0, totals["visits_change"])
        self.assertEqual(-0.5, totals["clicks_change"])
        self.assertIsNone(self.report(period="season")["totals"]["visits_change"])
        self.assertEqual(150, self.report(partner=self.p.slug)["totals"]["visits"])

    def test_removed_placement_still_reported(self) -> None:
        self.placement.removed_at = now()
        self.placement.save()
        self.assertEqual(1, len(self.report()["rows"]))

    def test_share_link_shows_only_its_partner_everywhere(self) -> None:
        url = self.make_link(self.p, self.staff).json()["url"]
        token = url.rsplit("/", 1)[1]
        self.assertTrue(url.startswith("/partners/shared/"))
        self.assertGreaterEqual(len(token), 30)
        r = self.shared(token)
        self.assertEqual(200, r.status_code, r.content)
        data = r.json()
        self.assertEqual({self.a.id, self.b.id}, {row["tournament_id"] for row in data["rows"]})
        self.assertEqual({"Fast&Up"}, {row["partner"] for row in data["rows"]})
        self.assertIsNone(data["choices"])
        self.assertIsNone(data["share"])
        self.assertEqual("no-store", r["Cache-Control"])
        self.assertEqual("noindex", r["X-Robots-Tag"])
        self.assertEqual("no-referrer", r["Referrer-Policy"])

    def test_report_shows_share_link_state(self) -> None:
        none = {"url": None, "can_make": True}
        self.assertEqual(none, self.report(self.staff, partner=self.p.slug)["share"])
        url = self.make_link(self.p, self.staff).json()["url"]
        self.assertEqual({"url": url, "can_make": True}, self.report(partner=self.p.slug)["share"])
        self.assertIsNone(self.report()["share"])

    def test_director_shares_only_partners_wholly_theirs(self) -> None:
        own = make_partner("DiscHub", website_url="https://dischub.in")
        TournamentPartner.objects.create(tournament=self.a, partner=own, role="Disc partner")
        self.assertEqual(200, self.make_link(own).status_code)
        self.assertIsNotNone(self.report(partner=own.slug)["share"])
        self.assertEqual(403, self.make_link(self.q).status_code)
        self.assertEqual(403, self.make_link(own, self.stranger).status_code)
        # On another tournament too, even one it has left: the link would show that one.
        self.assertEqual(403, self.make_link(self.p, self.user).status_code)
        self.assertIsNone(self.report(partner=self.p.slug)["share"])
        # A link someone made still shows, and its director can turn it off.
        url = self.make_link(self.p, self.staff).json()["url"]
        share = self.report(self.user, partner=self.p.slug)["share"]
        self.assertEqual({"url": url, "can_make": False}, share)
        self.assertEqual(403, self.make_link(self.p, self.user, new=True).status_code)
        self.assertEqual(204, self.client.delete(f"/api/partners/{self.p.slug}/share").status_code)
        self.client.force_login(self.stranger)
        self.assertEqual(403, self.client.delete(f"/api/partners/{own.slug}/share").status_code)
        TournamentPartner.objects.create(
            tournament=self.b, partner=own, role="Disc partner", removed_at=now()
        )
        self.assertEqual(403, self.make_link(own, self.user).status_code)
        self.assertEqual(200, self.make_link(self.p, self.staff).status_code)

    def test_unknown_partner_cannot_be_told_from_a_forbidden_one(self) -> None:
        self.client.force_login(self.stranger)
        for slug in (self.p.slug, "no-such-partner"):
            self.assertEqual(403, self.client.post(f"/api/partners/{slug}/share").status_code)

    def test_new_link_kills_old_and_turn_off_kills_all(self) -> None:
        old = self.make_link(self.p, self.staff).json()["url"].rsplit("/", 1)[1]
        self.assertEqual(old, self.make_link(self.p).json()["url"].rsplit("/", 1)[1])
        new = self.make_link(self.p, new=True).json()["url"].rsplit("/", 1)[1]
        self.assertEqual(404, self.shared(old).status_code)
        self.assertEqual(200, self.shared(new).status_code)
        self.client.force_login(self.staff)
        self.assertEqual(204, self.client.delete(f"/api/partners/{self.p.slug}/share").status_code)
        self.assertEqual(404, self.shared(new).status_code)
        self.assertEqual(404, self.shared("").status_code)

    def test_shared_csv_obeys_token(self) -> None:
        token = self.make_link(self.p, self.staff).json()["url"].rsplit("/", 1)[1]
        self.client.logout()
        rows = self.csv_rows(f"/api/partners/shared/{token}.csv")
        self.assertEqual({"Fast&Up"}, {r["partner"] for r in rows})
        self.assertEqual(2, len(rows))
        self.assertEqual(404, self.client.get("/api/partners/shared/nope.csv").status_code)

    def test_me_says_who_can_see_partner_reports(self) -> None:
        def me(user: User) -> bool:
            self.client.force_login(user)
            return bool(self.client.get("/api/me").json()["can_see_partner_reports"])

        self.assertTrue(me(self.user))
        self.assertTrue(me(self.staff))
        self.assertFalse(me(self.stranger))
