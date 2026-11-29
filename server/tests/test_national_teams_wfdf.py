import datetime
import io
import json
import re
from pathlib import Path
from typing import Any
from unittest import mock

import requests
from django.core.management import call_command
from django.test import TestCase

from server.core.models import Player, User
from server.national_teams.models import InternationalEvent, Squad, SquadMember
from server.national_teams.wfdf import import_event, install_base, unique_slug
from server.tests.test_national_teams import editor_client

TEST_PASSWORD = "test_password_123"  # nosec B105
FIXTURES = Path(__file__).parent / "fixtures" / "wfdf"
ROOT = "https://results.wfdf.sport/"
WBUC = f"{ROOT}wbuc-2025/"
WUC = f"{ROOT}wuc/"
WUCC = f"{ROOT}wucc-2026/"
API = "index.php?view=live/api&entity=reference"
SCORES = "?view=scorestatus&team=28"
GAMES = "?view=games&season=WUC2024&filter=tournaments&group=all"


def read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def response(body: str, status: int = 200) -> requests.Response:
    r = requests.Response()
    r.status_code = status
    r._content = body.encode()
    return r


def site(overrides: dict[str, Any] | None = None) -> Any:
    pages: dict[str, Any] = {
        ROOT: read("index.html"),
        WBUC + API: read("wbuc-2025-reference.json"),
        WUCC + API: read("wucc-2026-reference.json"),
        WUC + API: "",
        WUC + "?view=seasonlist": read("wuc-seasonlist.html"),
        WUC + "?view=teams&season=WUC2024": read("wuc-teams.html"),
        WUC + "?view=teams&season=WUC2024&list=bystandings": read("wuc-bystandings.html"),
        WUC + "?view=playerlist&team=28": read("wuc-playerlist-28.html"),
        WUC + GAMES: read("wuc-games.html"),
        WUC + "?view=scorestatus&team=28": read("wuc-scorestatus-28.html"),
        WBUC + "?view=scorestatus&team=78": read("wbuc-2025-scorestatus-78.html"),
    }
    for team_id in (78, 42, 56, 65, 15):
        pages[f"{WBUC}?view=playerlist&team={team_id}"] = read("wbuc-2025-playerlist-78.html")
    pages.update(overrides or {})

    def get(url: str, **kwargs: Any) -> requests.Response:
        value = pages.get(url, 404)
        if isinstance(value, Exception):
            raise value
        if isinstance(value, int):
            return response("", value)
        return response(value)

    return mock.patch("server.national_teams.wfdf.requests.get", side_effect=get)


class TestWfdfImport(TestCase):
    def test_json_event_imports_india_squads(self) -> None:
        with site():
            report = import_event(WBUC)
        self.assertIsNone(report.error)
        event = InternationalEvent.objects.get()
        self.assertEqual(event.wfdf_url, WBUC)
        self.assertEqual(event.surface, "Beach")
        self.assertEqual(event.start_date, datetime.date(2025, 11, 16))
        self.assertEqual(Squad.objects.filter(event=event).count(), 5)
        mixed = Squad.objects.get(division="Mixed", age="Open")
        womens = Squad.objects.get(division="Women's", age="Masters")
        self.assertEqual((mixed.placing, womens.placing), (11, 7))
        self.assertEqual(mixed.members.count(), 20)
        member = mixed.members.get(wfdf_player_id=1293)
        self.assertEqual(member.name, "Amarsakthi Sivaraj")
        self.assertEqual(sum(report.counts.values()), 100)

    def test_html_event_imports_placing_and_roster(self) -> None:
        with site():
            report = import_event(f"{WUC}index.php?view=games")
        self.assertIsNone(report.error)
        event = InternationalEvent.objects.get()
        self.assertEqual(
            (event.name, event.surface, event.start_date.year), ("WUC 2024", "Grass", 2024)
        )
        squad = Squad.objects.get(event=event)
        self.assertEqual(
            (squad.division, squad.age, squad.placing, squad.wfdf_team_id),
            ("Mixed", "Open", 15, 28),
        )
        self.assertEqual(squad.members.count(), 23)
        self.assertTrue(squad.members.filter(name="Ankit Lakra", wfdf_player_id=630).exists())

    def test_html_event_gets_real_dates_from_games_page(self) -> None:
        with site():
            import_event(WUC)
        event = InternationalEvent.objects.get()
        self.assertEqual(event.start_date, datetime.date(2024, 8, 31))
        self.assertEqual(event.end_date, datetime.date(2024, 9, 7))

    def test_reimport_fixes_placeholder_dates_but_keeps_editor_dates(self) -> None:
        with site({WUC + GAMES: 404}):
            import_event(WUC)
        event = InternationalEvent.objects.get()
        self.assertEqual((event.start_date, event.end_date), (datetime.date(2024, 1, 1), None))
        with site():
            import_event(WUC)
        event.refresh_from_db()
        self.assertEqual(event.start_date, datetime.date(2024, 8, 31))
        event.start_date = datetime.date(2024, 9, 1)
        event.save()
        with site():
            import_event(WUC)
        event.refresh_from_db()
        self.assertEqual(event.start_date, datetime.date(2024, 9, 1))

    def test_install_import_fills_event_created_by_editor_link(self) -> None:
        InternationalEvent.objects.create(
            name="WUC", slug="wuc", start_date=datetime.date(2024, 8, 31), wfdf_url=WUC
        )
        with site():
            import_event(f"{WUC}index.php?view=games")
        self.assertEqual(InternationalEvent.objects.count(), 1)
        self.assertEqual(Squad.objects.get().event.slug, "wuc")

    def test_indian_clubs_at_club_worlds_are_ignored(self) -> None:
        with site():
            report = import_event(WUCC)
        self.assertEqual(report.error, "No India team at this event")
        self.assertFalse(InternationalEvent.objects.exists())

    def test_other_links_are_refused(self) -> None:
        for url in ("https://example.com/wbuc-2025/", "https://results.wfdf.sport/", "nonsense"):
            self.assertEqual(import_event(url).error, "Not a results.wfdf.sport event link")

    def test_reimport_updates_without_duplicating(self) -> None:
        with site():
            first = import_event(WUC)
        self.assertEqual(first.created, ["India Mixed"])
        changed = re.sub(
            r"(player=638'>[^<]*</a></td>)(<td[^>]*>\d+</td>){4}",
            r"\1<td>0</td><td>3</td><td>2</td><td>5</td>",
            read("wuc-playerlist-28.html"),
        )
        with site({WUC + "?view=playerlist&team=28": changed, WUC + SCORES: 404}):
            second = import_event(WUC)
        self.assertEqual(second.updated, ["India Mixed"])
        self.assertEqual(second.created, [])
        self.assertEqual(InternationalEvent.objects.count(), 1)
        self.assertEqual(Squad.objects.count(), 1)
        self.assertEqual(SquadMember.objects.count(), 23)
        stats = SquadMember.objects.get(wfdf_player_id=638)
        self.assertEqual((stats.games, stats.assists, stats.goals), (3, 2, 5))

    def test_stats_come_from_the_scoreboard(self) -> None:
        with site():
            import_event(WUC)
            import_event(WBUC)
        karan = SquadMember.objects.get(wfdf_player_id=628)
        self.assertEqual((karan.games, karan.assists, karan.goals), (10, 34, 31))
        vimanthan = SquadMember.objects.get(wfdf_player_id=1309, squad__wfdf_team_id=78)
        self.assertEqual((vimanthan.games, vimanthan.assists, vimanthan.goals), (13, 41, 31))

    def test_a_failed_scoreboard_keeps_the_roster_numbers(self) -> None:
        for failure in (requests.Timeout("slow"), 404, "<html>maintenance</html>"):
            with site({WUC + "?view=scorestatus&team=28": failure}):
                report = import_event(WUC)
            self.assertIsNone(report.error, failure)
            karan = SquadMember.objects.get(wfdf_player_id=628)
            self.assertEqual((karan.games, karan.assists, karan.goals), (0, 0, 0), failure)

    def test_reimport_leaves_out_people_an_editor_removed(self) -> None:
        with site():
            import_event(WUC)
        karan = SquadMember.objects.get(wfdf_player_id=628)
        client = editor_client()
        self.assertEqual(
            204, client.delete(f"/api/national-teams/manage/members/{karan.pk}").status_code
        )
        with site():
            report = import_event(WUC)
        self.assertIsNone(report.error)
        self.assertFalse(SquadMember.objects.filter(wfdf_player_id=628).exists())
        self.assertEqual(22, SquadMember.objects.count())
        self.assertEqual([628], Squad.objects.get().removed_wfdf_ids)

    def test_removing_a_hand_added_person_records_nothing(self) -> None:
        with site():
            import_event(WUC)
        squad = Squad.objects.get()
        extra = SquadMember.objects.create(squad=squad, name="Zara Khan")
        editor_client().delete(f"/api/national-teams/manage/members/{extra.pk}")
        squad.refresh_from_db()
        self.assertFalse(squad.removed_wfdf_ids)

    def test_reimport_reports_people_gone_from_wfdf_and_keeps_them(self) -> None:
        with site():
            import_event(WUC)
        trimmed = re.sub(
            r"<tr><td><a [^>]*player=638'>.*?</tr>", "", read("wuc-playerlist-28.html")
        )
        with site({WUC + "?view=playerlist&team=28": trimmed}):
            report = import_event(WUC)
        gone = SquadMember.objects.get(wfdf_player_id=638)
        self.assertEqual(report.missing, [f"{gone.name} (India Mixed)"])
        self.assertEqual(SquadMember.objects.count(), 23)

    def test_reimport_does_not_take_a_slot_held_by_another_wfdf_team(self) -> None:
        with site():
            import_event(WUC)
        Squad.objects.update(wfdf_team_id=999)
        with site():
            report = import_event(WUC)
        self.assertEqual(report.skipped, ["India Mixed"])
        self.assertEqual(Squad.objects.get().wfdf_team_id, 999)

    def test_changed_roster_layout_is_an_error_not_an_empty_squad(self) -> None:
        page = read("wbuc-2025-playerlist-78.html").replace("</a></td><td", "</a><td")
        with site({f"{WBUC}?view=playerlist&team=56": page}):
            report = import_event(WBUC)
        self.assertEqual(report.error, "Unexpected roster page from WFDF")
        self.assertEqual(Squad.objects.count(), 0)

    def test_malformed_json_is_an_error_not_a_crash(self) -> None:
        body = json.dumps({"season": {}, "series": [], "countries": [], "teams": ["India"]})
        with site({WBUC + API: body}):
            report = import_event(WBUC)
        self.assertEqual(report.error, "Unexpected data from WFDF")

    def test_long_names_and_links_are_cut_or_refused(self) -> None:
        long_name = "A" * 200
        page = read("wbuc-2025-playerlist-78.html").replace("Amarsakthi Sivaraj", long_name)
        with site({f"{WBUC}?view=playerlist&team=78": page}):
            import_event(WBUC)
        self.assertIn(150, {len(m.name) for m in SquadMember.objects.filter(wfdf_player_id=1293)})
        self.assertIsNone(install_base(f"https://results.wfdf.sport/{'x' * 200}/"))

    def test_event_slug_survives_a_name_with_no_ascii(self) -> None:
        self.assertEqual("event", unique_slug("世界選手権"))
        InternationalEvent.objects.create(
            name="x", slug="event", start_date=datetime.date(2025, 1, 1), surface="Grass"
        )
        self.assertEqual("event-1", unique_slug("世界選手権"))

    def test_import_adopts_hand_added_members_instead_of_doubling_them(self) -> None:
        with site():
            import_event(WUC)
        existing = SquadMember.objects.get(wfdf_player_id=638)
        name = existing.name
        existing.delete()
        before = SquadMember.objects.count()
        handmade = SquadMember.objects.create(
            squad=Squad.objects.get(),
            name=name.upper(),
            role="Captain",
            jersey=7,
            status=SquadMember.Status.NAME_ONLY,
            set_by_editor=True,
        )
        with site():
            import_event(WUC)
        handmade.refresh_from_db()
        self.assertEqual(SquadMember.objects.count(), before + 1)
        self.assertEqual(
            (handmade.wfdf_player_id, handmade.role, handmade.jersey, handmade.status),
            (638, "Captain", 7, SquadMember.Status.NAME_ONLY),
        )

    def test_reimport_keeps_placing_when_wfdf_has_none(self) -> None:
        with site():
            import_event(WUC)
        Squad.objects.update(placing=9)
        with site({WUC + "?view=teams&season=WUC2024&list=bystandings": "<html></html>"}):
            import_event(WUC)
        self.assertEqual(Squad.objects.get().placing, 9)
        with site():
            import_event(WUC)
        self.assertEqual(Squad.objects.get().placing, 15)

    def test_reimport_keeps_editor_choices(self) -> None:
        with site():
            import_event(WUC)
        kept = SquadMember.objects.get(wfdf_player_id=630)
        kept.status = SquadMember.Status.NAME_ONLY
        kept.set_by_editor = True
        kept.save()
        unmatched = SquadMember.objects.get(wfdf_player_id=635)
        self.assertEqual(unmatched.status, SquadMember.Status.NONE)
        user = User.objects.create_user(
            username="aaron",
            email="aaron@example.com",
            password=TEST_PASSWORD,
            phone="9999999999",
            first_name="Aaron",
            last_name="Varghese",
        )
        Player.objects.create(user=user, date_of_birth=datetime.date(2000, 1, 1))
        with site():
            import_event(WUC)
        kept.refresh_from_db()
        unmatched.refresh_from_db()
        self.assertEqual((kept.status, kept.player), (SquadMember.Status.NAME_ONLY, None))
        self.assertEqual(unmatched.status, SquadMember.Status.LINKED)
        self.assertEqual(unmatched.player is not None and unmatched.player.user, user)

    def test_wfdf_failure_writes_nothing(self) -> None:
        playerlist = f"{WBUC}?view=playerlist&team=56"
        for failure in (requests.Timeout("slow"), 404, "<html>maintenance</html>"):
            with site({playerlist: failure}):
                report = import_event(WBUC)
            self.assertTrue(report.error, failure)
            self.assertTrue(InternationalEvent.objects.count() == 0, failure)
            self.assertTrue(Squad.objects.count() == 0, failure)

    def test_command_all_still_explains_an_event_named_on_the_line(self) -> None:
        out = io.StringIO()
        with site():
            call_command("import_wfdf", WUCC, "--all", stdout=out)
        lines = out.getvalue().strip().splitlines()
        self.assertEqual(1, sum("wucc" in line.lower() for line in lines))
        self.assertTrue(any("No India team at this event" in line for line in lines))
        self.assertFalse(any(line.startswith("No India team at:") for line in lines))

    def test_command_all_imports_every_install_with_india(self) -> None:
        out = io.StringIO()
        with site():
            call_command("import_wfdf", "--all", stdout=out)
        self.assertEqual(InternationalEvent.objects.count(), 1)
        lines = out.getvalue().strip().splitlines()
        self.assertTrue(any("WBUC 2025" in line and "India Mixed" in line for line in lines))
        self.assertEqual("No India team at: wucc-2026", lines[-1])
        self.assertFalse(any("No India team at this event" in line for line in lines))
