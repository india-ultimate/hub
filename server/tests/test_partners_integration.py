"""Partners on the tournament page, in the tournament manager and in their report."""

import datetime
import tempfile
from contextlib import ExitStack
from pathlib import Path

import pytest
from seleniumbase import BaseCase

from server.core.models import User
from server.partners.models import Link, Partner, TournamentPartner, TournamentVisitDay
from server.tests import test_ui
from server.tests.localserver import APP_URL, DJANGO_URL, running_test_server
from server.tests.test_announcement_editor import png
from server.tests.test_payment_accounts import open_event
from server.tournament.models import Event, Tournament
from server.utils import today

DAY = datetime.timedelta(days=1)


def held(title: str = "Nationals 2026-27") -> Tournament:
    start = today() + 20 * DAY
    event = open_event(
        title=title,
        type="WMN",
        start_date=start,
        end_date=start + DAY,
        team_registration_start_date=start - 30 * DAY,
        team_registration_end_date=start - 20 * DAY,
        player_registration_start_date=start - 19 * DAY,
        player_registration_end_date=start - DAY,
    )
    return Tournament.objects.create(event=event, status=Tournament.Status.SCHEDULING)


def partner(name: str, **links: str) -> Partner:
    main = Link.SHOP if links.get("shop_url") else Link.WEBSITE
    return Partner.objects.create(
        name=name, logo="partner_logos/missing.png", main_link=main, **links
    )


@pytest.mark.django_db(transaction=True)
class TestPartnersIntegration(BaseCase):
    sign_in_as = test_ui.TestIntegration.sign_in_as

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def page(self, event: Event) -> None:
        self.open(f"{APP_URL}/tournament/{event.slug}")
        self.wait_for_element("h1")

    def test_strip_and_cards_render_and_link_through_redirect(self) -> None:
        tournament = held()
        star = partner("Star Health", website_url="https://starhealth.in")
        fast = partner(
            "Fast&Up",
            shop_url="https://fastandup.in/shop",
            instagram_url="https://instagram.com/fastandup",
        )
        TournamentPartner.objects.create(
            tournament=tournament,
            partner=star,
            role="Medical partner",
            note="On-site medical team all weekend",
            order=0,
        )
        TournamentPartner.objects.create(
            tournament=tournament, partner=fast, role="Hydration partner", order=1
        )
        self.page(tournament.event)
        strip = '[aria-labelledby="partner-strip-title"]'
        self.assert_element(f'{strip} li:contains("Medical")')
        self.assert_element(f'{strip} img[alt="Star Health"]')
        self.assert_element(f'{strip} a[href="#partners"]:contains("All partners")')
        cards = "section#partners"
        self.assert_element(f'{cards} li:contains("Medical partner")')
        self.assert_element(f'{cards} li:contains("On-site medical team all weekend")')
        self.assert_element(f'{cards} a:contains("Shop")')
        self.assert_element(f'{cards} a:contains("Instagram")')
        links = self.find_elements(f"{strip} a[target], {cards} a[target]")
        self.assertEqual(5, len(links))
        for link in links:
            self.assertIn("/api/partners/go/", link.get_attribute("href"))
            self.assertEqual("_blank", link.get_attribute("target"))
            self.assertIn("sponsored", link.get_attribute("rel"))

    def test_page_without_partners_has_no_partner_section(self) -> None:
        tournament = held()
        self.page(tournament.event)
        self.assert_element_not_present("section#partners")
        self.assert_element_not_present('[aria-labelledby="partner-strip-title"]')

    def test_visit_counted_once_per_day_per_device(self) -> None:
        tournament = held()
        self.open(DJANGO_URL)  # the CSRF cookie Django's index page sets in production
        self.page(tournament.event)
        self.wait_for_ready_state_complete()
        self.page(tournament.event)
        self.wait_for_ready_state_complete()
        self.sleep(1)
        self.assertEqual(1, TournamentVisitDay.objects.get(tournament=tournament).count)

    def manage_as_director(self, tournament: Tournament) -> User:
        director = User.objects.create_user("d@example.com", "d@example.com", "pw")
        tournament.directors.add(director)
        self.sign_in_as(director)
        self.open(f"{APP_URL}/tournament-manager")
        self.select_option_by_text("select#tournaments", tournament.event.title)
        self.wait_for_element_visible("#partners-panel-title", timeout=10)
        return director

    def test_director_adds_catalog_partner_and_sees_it_on_page(self) -> None:
        tournament = held()
        partner("Fast&Up", shop_url="https://fastandup.in/shop")
        self.manage_as_director(tournament)
        self.click('button:contains("+ Add partner")')
        self.type("#partner-search", "Fast")
        self.click('button:contains("Fast&Up")')
        self.type("#new-placement-role", "Hydration partner")
        self.click('button:contains("Add to tournament")')
        self.wait_for_element_visible(
            "#placement-" + str(TournamentPartner.objects.get(tournament=tournament).id) + "-role",
            timeout=10,
        )
        self.page(tournament.event)
        self.assert_element('[aria-labelledby="partner-strip-title"] li:contains("Hydration")')

    def test_director_creates_new_partner_with_logo(self) -> None:
        tournament = held()
        director = self.manage_as_director(tournament)
        logo = Path(tempfile.mkdtemp()) / "logo.png"
        logo.write_bytes(png())
        self.click('button:contains("+ Add partner")')
        self.type("#partner-search", "BLR Physio")
        self.click('button:contains("+ New partner")')
        self.assertEqual("BLR Physio", self.get_value("#partner-name"))
        self.choose_file("#partner-logo", str(logo))
        self.type("#partner-instagram", "https://instagram.com/blrphysio")
        self.click('button:contains("Save partner")')
        self.wait_for_text("Add BLR Physio", timeout=10)
        self.type("#new-placement-role", "Physio partner")
        self.click('button:contains("Add to tournament")')
        self.wait_for_element_not_visible("#new-placement-role", timeout=10)
        created = Partner.objects.get(name="BLR Physio")
        self.assertEqual(director, created.created_by)
        self.assertEqual("instagram", created.main_link)
        placement = TournamentPartner.objects.get(tournament=tournament, partner=created)
        self.assertEqual("Physio partner", placement.role)
