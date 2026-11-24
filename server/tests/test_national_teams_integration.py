"""The public National Teams pages."""

import datetime
from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.core.models import Player, User
from server.national_teams.models import InternationalEvent, Squad, SquadMember
from server.tests.localserver import APP_URL, running_test_server


def make_event(name: str, slug: str, start: datetime.date) -> InternationalEvent:
    return InternationalEvent.objects.create(
        name=name,
        slug=slug,
        start_date=start,
        location="Somewhere",
        surface="Grass",
        wfdf_url=f"https://results.wfdf.sport/{slug}",
    )


@pytest.mark.django_db(transaction=True)
class TestNationalTeamsIntegration(BaseCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def test_public_timeline_and_squad_page(self) -> None:
        wbuc = make_event("WBUC 2025", "wbuc-2025", datetime.date(2025, 7, 1))
        aouc = make_event("AOUC 2025", "aouc-2025", datetime.date(2025, 3, 1))
        mixed = Squad.objects.create(event=wbuc, division="Mixed", age="Open", placing=11)
        Squad.objects.create(event=wbuc, division="Women's", age="Masters", placing=7)
        Squad.objects.create(event=aouc, division="Open", age="Open", placing=10)
        user = User.objects.create_user("asha@example.com", "asha@example.com", "pw")
        User.objects.filter(pk=user.pk).update(first_name="Asha", last_name="Rao")
        player = Player.objects.create(user=user, date_of_birth=datetime.date(2000, 1, 1))
        SquadMember.objects.create(
            squad=mixed, name="Asha Rao", player=player, status=SquadMember.Status.LINKED
        )
        SquadMember.objects.create(squad=mixed, name="Ravi Kumar", status="name_only")
        SquadMember.objects.create(squad=mixed, name="Dev Singh", role="Coach")

        self.open(f"{APP_URL}/national-teams")
        self.wait_for_text("India National Teams", "h1", timeout=10)
        self.assert_text("India Mixed", "body")
        self.assert_text("11th", "body")
        self.assert_text("7th", "body")
        headings = [e.text for e in self.find_elements("h2")]
        self.assertLess(
            next(i for i, h in enumerate(headings) if "WBUC 2025" in h),
            next(i for i, h in enumerate(headings) if "AOUC 2025" in h),
        )

        self.select_option_by_text("#division", "Open")
        self.wait_for_text_not_visible("WBUC 2025", "body", timeout=5)
        self.assert_text("AOUC 2025", "body")
        self.assertIn("division=Open", self.get_current_url())
        self.refresh_page()
        self.wait_for_text("AOUC 2025", "body", timeout=10)
        self.assert_text_not_visible("WBUC 2025", "body")
        self.assertEqual("Open", self.get_value("#division"))

        self.open(f"{APP_URL}/national-teams")
        self.click('a:contains("India Mixed")')
        self.wait_for_text("Finished 11th", timeout=10)
        self.assert_element('a[href="https://results.wfdf.sport/wbuc-2025"][rel~="noopener"]')
        self.assert_element(f'a[href="/player/{player.slug}"]')
        self.assert_text("Ravi Kumar (not on Hub yet)")
        self.assert_text("Dev Singh")
