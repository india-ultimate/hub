"""Partners on the tournament page, in the tournament manager and in their report."""

import datetime
import io
import os
import tempfile
from contextlib import ExitStack
from pathlib import Path

import pytest
from django.core.files.base import ContentFile
from PIL import Image, ImageDraw, ImageFont
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.partners.models import Link, Partner, TournamentPartner, TournamentVisitDay
from server.tests import test_ui
from server.tests.localserver import APP_URL, DJANGO_URL, running_test_server
from server.tests.test_announcement_editor import png
from server.tests.test_payment_accounts import open_event
from server.tournament.models import Event, Tournament
from server.utils import today

DAY = datetime.timedelta(days=1)
SHOTS = os.environ.get("PARTNER_SHOTS", "")
ROW = '[aria-labelledby="partner-row-title"]'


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


def logo(name: str, colour: str) -> ContentFile[bytes]:
    image = Image.new("RGB", (300, 80), "white")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 4, 72, 76), radius=16, fill=colour)
    draw.text(
        (84, 12), name.split(maxsplit=1)[0], fill=colour, font=ImageFont.load_default(size=48)
    )
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return ContentFile(buffer.getvalue(), name=f"{name}.png")


def placed(tournament: Tournament, *names: str) -> None:
    colours = ["#0f766e", "#b45309", "#1d4ed8", "#be123c", "#4d7c0f", "#7c3aed"]
    for order, name in enumerate(names):
        p = partner(name, website_url=f"https://example.com/{order}")
        p.logo.save(f"{order}.png", logo(name, colours[order % len(colours)]))
        TournamentPartner.objects.create(
            tournament=tournament, partner=p, role="Partner", order=order
        )


@pytest.mark.django_db(transaction=True)
class TestPartnersIntegration(BaseCase):
    sign_in_as = test_ui.TestIntegration.sign_in_as
    slow_requests = test_ui.TestIntegration.slow_requests

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def setUp(self) -> None:
        super().setUp()
        if self.browser == "chrome":
            # Visits from a "HeadlessChrome" user agent count as a bot's.
            agent = self.execute_script("return navigator.userAgent")
            self.driver.execute_cdp_cmd(
                "Network.setUserAgentOverride", {"userAgent": agent.replace("Headless", "")}
            )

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
        self.assert_element(
            f'{strip} a[aria-label="Star Health, Medical partner (opens in a new tab)"]'
        )
        self.assert_element(f'{strip} img[alt="Star Health"]')
        self.assert_element_not_present(f'{strip} li:contains("Medical")')  # Logos only.
        self.assert_element(f'{strip} a[href="#partners"]:contains("All partners")')
        cards = "section#partners"
        self.assert_element(f'{cards} li:contains("Medical partner")')
        self.assert_element(f'{cards} li:contains("On-site medical team all weekend")')
        self.assert_element(f'{cards} a:contains("Shop")')
        self.assert_element(f'{cards} a:contains("Instagram")')
        self.click(f'{strip} a[href="#partners"]')
        self.assertTrue(self.get_current_url().endswith(f"/tournament/{tournament.event.slug}"))
        self.assertTrue(
            self.execute_script(
                "const r = document.getElementById('partners').getBoundingClientRect();"
                "return r.top >= 0 && r.top < innerHeight;"
            )
        )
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

    def manage_as_director(self, tournament: Tournament, failing: str = "") -> User:
        director = User.objects.create_user("d@example.com", "d@example.com", "pw")
        tournament.directors.add(director)
        self.sign_in_as(director)
        if failing:
            self.slow_requests(failing, 0, status=500)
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
        self.wait_for_element_visible('[id^="placement-"][id$="-role"]', timeout=10)
        placement = TournamentPartner.objects.get(tournament=tournament)
        self.assert_element_visible(f"#placement-{placement.id}-role")
        self.page(tournament.event)
        self.assert_element(
            '[aria-labelledby="partner-strip-title"] a[aria-label^="Fast&Up, Hydration partner"]'
        )

    def test_moving_a_partner_keeps_focus_on_its_button(self) -> None:
        tournament = held()
        first, second = (
            TournamentPartner.objects.create(
                tournament=tournament,
                partner=partner(name, website_url="https://x.in"),
                role="Partner",
                order=i,
            )
            for i, name in enumerate(("Star Health", "Fast&Up"))
        )
        self.manage_as_director(tournament)
        self.wait_for_element_visible(f'[data-move="{first.id}:1"]', timeout=10)
        self.click(f'[data-move="{first.id}:1"]')
        # The buttons are also disabled while the move saves: wait until "up" is back
        self.wait_for_element_present(f'[data-move="{first.id}:1"][disabled]', timeout=10)
        self.wait_for_element_present(f'[data-move="{first.id}:-1"]:not([disabled])', timeout=10)
        self.assertEqual(
            [second.id, first.id],
            list(
                TournamentPartner.objects.filter(tournament=tournament).values_list("id", flat=True)
            ),
        )
        self.assertEqual(
            f"{first.id}:-1", self.execute_script("return document.activeElement.dataset.move")
        )

    def test_panel_says_when_it_could_not_load(self) -> None:
        tournament = held()
        self.manage_as_director(tournament, failing=f"/api/partners/tournament/{tournament.id}")
        self.wait_for_text("Couldn't load this tournament's partners.", timeout=10)
        self.assert_element('button:contains("Try again")')

    def test_catalog_search_says_when_it_failed(self) -> None:
        tournament = held()
        self.manage_as_director(tournament, failing="/api/partners/catalog")
        self.click('button:contains("+ Add partner")')
        self.type("#partner-search", "Fast")
        self.wait_for_text("Couldn't search the partners.", timeout=10)

    def test_a_row_picks_up_a_save_made_elsewhere(self) -> None:
        tournament = held()
        first, second = (
            TournamentPartner.objects.create(
                tournament=tournament,
                partner=partner(name, website_url="https://x.in"),
                role="Partner",
                order=i,
            )
            for i, name in enumerate(("Star Health", "Fast&Up"))
        )
        self.manage_as_director(tournament)
        role = f"#placement-{first.id}-role"
        self.wait_for_element_visible(role, timeout=10)
        TournamentPartner.objects.filter(pk=first.pk).update(role="Medical partner")
        self.click(f'[data-move="{second.id}:-1"]')  # Any change refetches the panel.
        self.wait_for_element_present(f'[data-move="{second.id}:-1"][disabled]', timeout=10)
        for _ in range(20):
            if self.get_value(role) == "Medical partner":
                break
            self.sleep(0.25)
        self.assertEqual("Medical partner", self.get_value(role))

    def test_director_creates_new_partner_with_logo(self) -> None:
        tournament = held()
        director = self.manage_as_director(tournament)
        logo = Path(tempfile.mkdtemp()) / "logo.png"
        logo.write_bytes(png())
        self.click('button:contains("+ Add partner")')
        self.type("#partner-search", "BLR Physio")
        self.click('button:contains("+ New partner")')
        self.assertEqual("BLR Physio", self.get_value("#partner-new-name"))
        self.choose_file("#partner-new-logo", str(logo))
        self.type("#partner-new-instagram", "https://instagram.com/blrphysio")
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

    def two_events(self) -> tuple[Tournament, Tournament, Partner, Partner]:
        a, b = held("Nationals 2026-27"), held("South Regionals 2026")
        fast = partner("Fast&Up", shop_url="https://fastandup.in/shop")
        star = partner("Star Health", website_url="https://starhealth.in")
        TournamentPartner.objects.create(tournament=a, partner=fast, role="Hydration partner")
        TournamentPartner.objects.create(tournament=b, partner=fast, role="Hydration partner")
        TournamentPartner.objects.create(tournament=b, partner=star, role="Medical partner")
        for tournament, visits in ((a, 120), (b, 300)):
            TournamentVisitDay.objects.create(tournament=tournament, date=today(), count=visits)
        return a, b, fast, star

    def test_director_sees_own_report_and_csv_link_carries_filters(self) -> None:
        a, _, fast, _ = self.two_events()
        director = User.objects.create_user("d@example.com", "d@example.com", "pw")
        a.directors.add(director)
        self.sign_in_as(director)
        self.open(f"{APP_URL}/partners?period=all")
        self.wait_for_text("Partner reports", "h1", timeout=10)
        self.assert_element(f'td:contains("{a.event.title}")')
        self.assert_element_not_present(
            'td:contains("South Regionals"), li:contains("South Regionals")'
        )
        self.open(f"{APP_URL}/partners?period=all&tournament={a.id}")
        self.wait_for_text(a.event.title, "td", timeout=10)
        self.assertEqual(str(a.id), self.get_value("select#tournament-filter"))
        self.select_option_by_text("select#partner-filter", "Fast&Up")
        self.wait_for_text("Fast&Up", "h1", timeout=10)
        href = self.get_attribute('a:contains("Export CSV")', "href")
        self.assertIn(f"partner={fast.slug}", href)
        self.assertIn("period=all", href)
        self.assert_text("How we count")

    def test_share_link_opens_without_login(self) -> None:
        _, b, fast, _ = self.two_events()
        staff = User.objects.create_user("s@example.com", "s@example.com", "pw", is_staff=True)
        self.sign_in_as(staff)
        self.open(f"{APP_URL}/partners?period=all&partner={fast.slug}")
        self.click('button:contains("Make a share link")')
        self.wait_for_element_visible("input#share-link", timeout=10)
        old = self.get_value("input#share-link")
        self.assertIn("/partners/shared/", old)
        self.delete_all_cookies()
        self.open(old)
        self.wait_for_text("Fast&Up", "h1", timeout=10)
        self.assert_element(f'td:contains("{b.event.title}")')
        self.assert_element_not_present(
            'td:contains("Medical partner"), li:contains("Medical partner")'
        )
        self.assert_element_not_present("select#partner-filter")
        self.sign_in_as(staff)
        self.open(f"{APP_URL}/partners?period=all&partner={fast.slug}")
        self.click('button:contains("Make a new link")')
        self.click('button:contains("Yes, make a new link")')
        self.wait_for_element_visible("input#share-link", timeout=10)
        for _ in range(20):
            if self.get_value("input#share-link") != old:
                break
            self.sleep(0.5)
        self.assertNotEqual(old, self.get_value("input#share-link"))
        self.delete_all_cookies()
        self.open(old)
        self.wait_for_text("This link no longer works", timeout=10)

    def shot(self, name: str) -> None:
        if SHOTS:
            self.driver.save_screenshot(f"{SHOTS}/{name}.png")

    def test_subpages_show_a_quiet_partner_row(self) -> None:
        tournament = held()
        placed(tournament, "Star Health", "Fast&Up")
        slug = tournament.event.slug
        for page in ["schedule", "standings", "leaderboard", "rules"]:
            self.open(f"{APP_URL}/tournament/{slug}/{page}")
            self.wait_for_element(f'{ROW} img[alt="Star Health"]')
            self.assert_element(f'{ROW} img[alt="Fast&Up"]')
        logos = self.find_elements(f"{ROW} a[target]")
        self.assertEqual(2, len(logos))
        for link in logos:
            self.assertIn("/api/partners/go/", link.get_attribute("href"))
            self.assertIn("sponsored", link.get_attribute("rel"))
        self.set_window_size(390, 844)
        self.open(f"{APP_URL}/tournament/{slug}/schedule")
        self.wait_for_element(f'{ROW} img[alt="Star Health"]')
        self.sleep(0.5)
        self.shot("partner-row-390")
        self.set_window_size(1280, 900)
        self.sleep(0.5)
        self.shot("partner-row-1280")
        self.find_visible_elements(f"{ROW} a[href$='#partners']")[0].click()
        self.wait_for_element("section#partners")
        self.assertTrue(self.get_current_url().endswith(f"/tournament/{slug}#partners"))
        self.wait_for_ready_state_complete()
        self.sleep(0.5)
        self.assertTrue(
            self.execute_script(
                "const r = document.getElementById('partners').getBoundingClientRect();"
                "return r.top >= 0 && r.top < innerHeight;"
            )
        )

    def test_partner_row_shows_what_fits_and_links_to_all(self) -> None:
        tournament = held()
        placed(tournament, *[f"Partner {n}" for n in range(1, 11)])
        for width, logos, height in [(360, 4, 100), (390, 4, 100), (700, 4, 50), (1280, 6, 50)]:
            self.set_window_size(width, 844)
            self.open(f"{APP_URL}/tournament/{tournament.event.slug}/schedule")
            self.wait_for_element(f'{ROW} img[alt="Partner 1"]')
            self.wait_for_ready_state_complete()
            self.assertTrue(
                self.execute_script("return [...document.images].every(i => i.complete)")
            )
            links = self.find_visible_elements(f"{ROW} a[href$='#partners']")
            self.assertEqual(1, len(links))
            self.assertTrue(links[0].text.startswith("All 10"), links[0].text)
            spoken = " ".join(links[0].get_attribute("innerText").replace("\xa0", " ").split())
            self.assertEqual("All 10 partners →", spoken)
            self.assertEqual(logos, len(self.find_visible_elements(f"{ROW} li")))
            self.assertLess(
                self.execute_script(f"return document.querySelector('{ROW}').offsetHeight"), height
            )
            self.assertTrue(
                self.execute_script(
                    f"const ul = document.querySelector('{ROW} ul').getBoundingClientRect();"
                    f"return [...document.querySelectorAll('{ROW} li')]"
                    ".filter(li => li.offsetParent)"
                    ".every(li => li.getBoundingClientRect().right <= ul.right + 0.5);"
                ),
                f"a logo is cut off at {width}px",
            )
            self.assertLessEqual(
                self.execute_script("return document.documentElement.scrollWidth"),
                self.execute_script("return innerWidth"),
            )
        self.set_window_size(390, 844)
        self.sleep(0.3)
        self.shot("partner-row-390-many")

    def test_team_page_shows_the_row_too(self) -> None:
        tournament = held()
        placed(tournament, "Star Health")
        team = Team.objects.create(name="Airborne")
        tournament.teams.add(team)
        self.set_window_size(390, 844)
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/team/{team.slug}")
        self.wait_for_element(f'{ROW} img[alt="Star Health"]')
        self.sleep(0.5)
        self.shot("partner-row-team-390")

    def test_subpage_counts_the_visit_once_with_the_main_page(self) -> None:
        tournament = held()
        placed(tournament, "Star Health")
        slug = tournament.event.slug
        self.open(DJANGO_URL)
        self.open(f"{APP_URL}/tournament/{slug}/schedule")
        self.wait_for_element(f'{ROW} img[alt="Star Health"]')
        visits = TournamentVisitDay.objects.filter(tournament=tournament)
        for _ in range(50):
            if visits.exists():
                break
            self.sleep(0.1)
        self.assertEqual(1, visits.get().count)
        self.page(tournament.event)
        self.wait_for_element("section#partners")
        self.wait_for_ready_state_complete()
        self.sleep(1)  # Time for a second count to land, if one were sent.
        self.assertEqual(1, visits.get().count)

    def test_subpage_without_partners_has_no_row(self) -> None:
        tournament = held()
        self.open(f"{APP_URL}/tournament/{tournament.event.slug}/schedule")
        self.wait_for_element("h1")
        self.assert_element_not_present(ROW)

    def test_privacy_policy_mentions_counting(self) -> None:
        self.open(f"{APP_URL}/privacy-policy")
        self.wait_for_text("These are daily totals only", timeout=10)
