"""The public National Teams pages."""

import datetime
import json
import time
from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.committee.models import Committee
from server.core.models import Player, User
from server.national_teams.models import InternationalEvent, Squad, SquadMember
from server.tests import test_ui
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


def make_player(first: str, last: str, city: str, state: str, year: int) -> Player:
    user = User.objects.create_user(
        f"{first}.{last}.{year}@example.com",
        f"{first}.{last}.{year}@example.com",
        "pw",
        first_name=first,
        last_name=last,
    )
    return Player.objects.create(
        user=user, date_of_birth=datetime.date(year, 1, 1), city=city, state_ut=state
    )


PASTED = (
    "Rohan Kumar, 12, Captain\n\nIshita Rao, 12a\nCoach: Meera Nair\n"
    "Kabir Shah, 4, Goalie\nRohan  kumar"
)


@pytest.mark.django_db(transaction=True)
class TestNationalTeamsIntegration(BaseCase):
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
        self.open(f"{APP_URL}/national-teams?division=Foo")
        self.wait_for_text("WBUC 2025", "body", timeout=10)
        self.assert_text("AOUC 2025", "body")
        self.assertEqual("", self.get_value("#division"))

        self.open(f"{APP_URL}/national-teams")
        self.click('a:contains("India Mixed")')
        self.wait_for_text("Finished 11th", timeout=10)
        self.assert_element('a[href="https://results.wfdf.sport/wbuc-2025"][rel~="noopener"]')
        self.assert_element(f'a[href="/player/{player.slug}"]')
        self.assert_text("Ravi Kumar")
        self.assert_text_not_visible("not on Hub yet", "body")
        self.assert_text("Names in blue have a Hub profile.")
        self.assert_text("Players (2)")
        self.assert_text("Staff (1)")
        self.assert_text("Dev Singh")

    def test_empty_filter_clear_filters_ordinals_and_404(self) -> None:
        event = make_event("WBUC 2025", "wbuc-2025", datetime.date(2025, 7, 1))
        Squad.objects.create(event=event, division="Mixed", age="Open", placing=11)
        Squad.objects.create(event=event, division="Open", age="Open", placing=12)
        Squad.objects.create(event=event, division="Women's", age="Open", placing=22)
        Squad.objects.create(event=event, division="Mixed", age="U20")

        self.open(f"{APP_URL}/national-teams")
        for text in ("11th", "12th", "22nd"):
            self.wait_for_text(text, "body", timeout=10)

        self.select_option_by_text("#division", "Women's")
        self.select_option_by_text("#age", "U20")
        self.wait_for_text("No squads match these filters.", timeout=5)
        self.click('button:contains("Clear filters")')
        self.wait_for_text("India Mixed", timeout=5)
        self.assert_element_absent('button:contains("Clear filters")')

        self.open(f"{APP_URL}/national-teams/nope")
        self.wait_for_text("Page Not Found", timeout=10)

    def staff(self) -> User:
        return User.objects.create_user(
            "staff@example.com", "staff@example.com", "pw", is_staff=True
        )

    def focused_id(self) -> str:
        return str(self.execute_script("return document.activeElement.id"))

    def test_fix_a_squad(self) -> None:
        squad = Squad.objects.create(
            event=make_event("WBUC 2025", "wbuc-2025", datetime.date(2025, 7, 1)),
            division="Mixed",
            age="Open",
        )
        asha = make_player("Asha", "Rao", "Pune", "MH", 2000)
        harsh = make_player("Harsh", "Nisar", "Mumbai", "MH", 1999)
        anaika_a = make_player("Anaika", "Sima", "Chennai", "TN", 1998)
        anaika_b = make_player("Anaika", "Sima", "Pune", "MH", 2004)
        neha = make_player("Neha", "Vaingankar", "Goa", "GA", 2001)
        SquadMember.objects.create(
            squad=squad, name="Asha Rao", player=asha, status=SquadMember.Status.LINKED
        )
        confirm = SquadMember.objects.create(
            squad=squad, name="Harsh Nilesh Nisar", status=SquadMember.Status.CONFIRM
        )
        confirm.candidates.set([harsh])
        pick = SquadMember.objects.create(
            squad=squad, name="Anaika Tamara Sima", status=SquadMember.Status.PICK
        )
        pick.candidates.set([anaika_a, anaika_b])
        none = SquadMember.objects.create(squad=squad, name="Neha Mukul Vaingankar")

        self.sign_in_as(self.staff())
        self.open(f"{APP_URL}/national-teams/manage/{squad.slug}")
        self.wait_for_text("4 people", "#squad-summary", timeout=10)
        for text in ("1 linked", "1 to confirm", "1 to pick", "1 no match"):
            self.assert_text(text, "#squad-summary")
        self.wait_for_text_not_visible("Asha Rao", "main, body", timeout=5)

        self.click('button:contains("Yes, that\'s them")')
        self.wait_for_text("2 linked", "#squad-summary", timeout=5)
        self.assertEqual(f"member-{none.pk}", self.focused_id())
        confirm.refresh_from_db()
        self.assertEqual((SquadMember.Status.LINKED, harsh), (confirm.status, confirm.player))

        self.assert_text("Anaika Tamara Sima")

        self.click('button:contains("born 2004")')
        self.wait_for_text("3 linked", "#squad-summary", timeout=5)
        pick.refresh_from_db()
        self.assertEqual(anaika_b, pick.player)

        self.click('button:contains("Find on Hub")')
        self.type('[aria-label="Find a Hub player for Neha Mukul Vaingankar"]', "Vai")
        self.click('button:contains("Neha Vaingankar")')
        self.wait_for_text("4 linked", "#squad-summary", timeout=5)
        self.assertEqual("squad-summary", self.focused_id())
        none.refresh_from_db()
        self.assertEqual(neha, none.player)

        self.click('label:contains("Only people still to sort")')
        self.wait_for_text("Asha Rao", "main, body", timeout=5)

    def test_reopening_a_squad_within_a_minute_is_still_filtered_to_unsorted(self) -> None:
        squad = Squad.objects.create(
            event=make_event("WBUC 2025", "wbuc-2025", datetime.date(2025, 7, 1)),
            division="Mixed",
            age="Open",
        )
        asha = make_player("Asha", "Rao", "Pune", "MH", 2000)
        SquadMember.objects.create(squad=squad, name="Asha Rao", player=asha, status="linked")
        SquadMember.objects.create(squad=squad, name="Ravi Shah")
        self.sign_in_as(self.staff())
        self.open(f"{APP_URL}/national-teams/manage")
        for _ in range(2):
            self.click('a:contains("India Mixed")')
            self.wait_for_text("Ravi Shah", timeout=10)
            self.assertTrue(
                self.execute_script("return document.querySelector('input[type=checkbox]').checked")
            )
            self.assert_text_not_visible("Asha Rao", "main, body")
            self.click('a:contains("Manage squads")')
            self.wait_for_text("Import from WFDF", timeout=10)

    def test_typing_before_the_fresh_copy_arrives_keeps_the_page_still(self) -> None:
        squad = Squad.objects.create(
            event=make_event("WBUC 2025", "wbuc-2025", datetime.date(2025, 7, 1)),
            division="Mixed",
            age="Open",
        )
        ravi = SquadMember.objects.create(squad=squad, name="Ravi Shah")
        self.sign_in_as(self.staff())
        self.open(f"{APP_URL}/national-teams/manage")
        self.click('a:contains("India Mixed")')
        self.wait_for_text("Ravi Shah", timeout=10)
        self.click('a:contains("Manage squads")')
        self.wait_for_text("Import from WFDF", timeout=10)
        # The fresh copy would start the page differently: nobody left to sort.
        ravi.delete()
        self.execute_script(
            "const real = window.fetch;"
            "window.fetch = (url, init) => String(url).includes('/manage/squads/')"
            " ? new Promise(r => setTimeout(r, 2000)).then(() => real(url, init))"
            " : real(url, init);"
        )
        self.click('a:contains("India Mixed")')
        self.wait_for_element("#paste-names", timeout=5)
        self.type("#paste-names", "Zara Khan")
        self.sleep(3)
        self.assertTrue(
            self.execute_script("return document.querySelector('input[type=checkbox]').checked")
        )
        self.assertEqual("Zara Khan", self.get_value("#paste-names"))
        self.assertEqual("paste-names", self.focused_id())

    def test_row_buttons_name_the_person_and_do_not_double_submit(self) -> None:
        squad = Squad.objects.create(
            event=make_event("WBUC 2025", "wbuc-2025", datetime.date(2025, 7, 1)),
            division="Mixed",
            age="Open",
        )
        for name in ("Asha Rao", "Ravi Shah"):
            SquadMember.objects.create(squad=squad, name=name)
        self.sign_in_as(self.staff())
        self.open(f"{APP_URL}/national-teams/manage/{squad.slug}")
        self.wait_for_element('button:contains("Name only for Asha Rao")', timeout=10)
        self.assert_element('button:contains("Name only for Ravi Shah")')
        self.execute_script(
            "const b = [...document.querySelectorAll('button')]"
            ".find(x => x.textContent.includes('Name only for Asha Rao'));"
            "b.click(); b.click();"
        )
        self.wait_for_text("Asha Rao kept as a name only.", timeout=5)
        self.assertEqual("name_only", SquadMember.objects.get(name="Asha Rao").status)
        self.click('button:contains("Undo for Asha Rao")')
        self.wait_for_element_absent('button:contains("Undo for Asha Rao")', timeout=5)
        undone = SquadMember.objects.get(name="Asha Rao")
        self.assertEqual(("none", False), (undone.status, undone.set_by_editor))

    def test_paste_names(self) -> None:
        squad = Squad.objects.create(
            event=make_event("WUCC 2018", "wucc-2018", datetime.date(2018, 7, 1)),
            division="Open",
            age="Open",
        )
        self.sign_in_as(self.staff())
        self.open(f"{APP_URL}/national-teams/manage/{squad.slug}")
        self.wait_for_element("#paste-names", timeout=10)
        self.execute_script(
            "const t = document.getElementById('paste-names');"
            f"t.value = {json.dumps(PASTED)};"
            "t.dispatchEvent(new Event('input', {bubbles: true}));"
        )
        self.click('button:contains("Add 5 people")')
        self.wait_for_text("Meera Nair", timeout=5)
        self.assert_text("Rohan Kumar")
        self.assert_text("Ishita Rao, 12a")
        self.assert_text("Jersey must be a number")
        self.assert_text("Kabir Shah, 4, Goalie")
        self.assert_text("Unknown role: Goalie")
        self.assert_text("Already in the squad")
        self.assert_text("Rohan kumar")
        self.assertEqual("Ishita Rao, 12a\nKabir Shah, 4, Goalie", self.get_value("#paste-names"))
        self.assertEqual(2, squad.members.count())

    def test_import_box_shows_report(self) -> None:
        make_event("WBUC 2025", "wbuc-2025", datetime.date(2025, 7, 1))
        report = {
            "event_slug": "wbuc-2025",
            "created": [
                "India Mixed",
                "India Open",
                "India Women's",
                "India U20 Mixed",
                "India U20",
            ],
            "updated": [],
            "counts": {"linked": 42, "confirm": 13, "pick": 3, "none": 30},
            "skipped": [],
            "missing": [],
            "error": None,
        }
        self.sign_in_as(self.staff())
        self.open(f"{APP_URL}/national-teams/manage")
        self.wait_for_text("Paste a results.wfdf.sport event link", timeout=10)
        # The server is its own process, so the WFDF import can't be patched here:
        # the page's request for it gets the report instead of going to WFDF.
        self.execute_script(
            "const real = window.fetch;"
            "window.fetch = (url, init) => String(url).endsWith('/manage/import')"
            f" ? Promise.resolve(new Response(JSON.stringify({json.dumps(report)}),"
            " {status: 200, headers: {'Content-Type': 'application/json'}}))"
            " : real(url, init);"
        )
        self.type("#wfdf-url", "https://results.wfdf.sport/wbuc-2025")
        self.click('button:contains("Import")')
        self.wait_for_text("Imported WBUC 2025 (5 squads)", timeout=10)
        for text in ("42 linked", "13 to confirm", "3 to pick", "30 no match"):
            self.assert_text(text)
        self.click('button:contains("Open squads to sort")')
        self.assertEqual("event-wbuc-2025", self.focused_id())

    def test_staff_make_an_event_and_squad(self) -> None:
        self.sign_in_as(self.staff())
        self.open(f"{APP_URL}/national-teams/manage")
        self.click('button:contains("New event")')
        self.type("#new-event-name", "AOUC 2027")
        # Typing into a date box differs between browsers, so set it and fire input.
        self.execute_script(
            "const el = document.querySelector('#new-event-start');"
            "el.value = '2027-03-03';"
            "el.dispatchEvent(new Event('input', {bubbles: true}));"
        )
        self.click('form button[type="submit"]:contains("Add event")')
        self.wait_for_text("AOUC 2027", "#event-aouc-2027", timeout=5)
        self.click('button:contains("Add squad")')
        self.click('form button[type="submit"]:contains("Add squad")')
        self.wait_for_text("India Mixed", timeout=5)
        self.assertEqual(1, Squad.objects.filter(event__name="AOUC 2027").count())

    def test_outsiders_see_no_manage_page_or_link(self) -> None:
        User.objects.create_user("p@example.com", "p@example.com", "pw")
        self.sign_in_as(User.objects.get(username="p@example.com"))
        self.open(f"{APP_URL}/national-teams")
        self.wait_for_text("India National Teams", "h1", timeout=10)
        self.assert_element_absent('a:contains("Manage")')
        self.open(f"{APP_URL}/national-teams/manage")
        self.wait_for_text("Sorry, you do not have access to this page", timeout=10)

    def test_ntc_switch_on_committee_page(self) -> None:
        for slug in ("executive-board", "zonal"):
            Committee.objects.update_or_create(
                slug=slug,
                defaults={
                    "name": slug.title(),
                    "can_post_announcements": True,
                    "can_create_forms": True,
                },
            )
        self.sign_in_as(self.staff())
        self.open(f"{APP_URL}/committees/manage")
        self.wait_for_element('button:contains("Committees")', timeout=10)
        self.click('button:contains("Committees")')
        self.click('label:contains("manage national teams")')
        for _ in range(50):
            if Committee.objects.filter(can_manage_national_teams=True).exists():
                break
            time.sleep(0.2)
        changed = Committee.objects.get(can_manage_national_teams=True)
        self.assertTrue(changed.can_post_announcements and changed.can_create_forms)
