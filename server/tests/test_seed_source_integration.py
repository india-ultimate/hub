"""Standings, brackets and the schedule say where each team came from and goes next."""

import datetime
import json
import re
from contextlib import ExitStack
from http import HTTPStatus
from unittest.mock import patch

import pytest
from django.test import Client
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament import utils
from server.tournament.models import Match, SwissRound, Tournament, TournamentField
from server.utils import today

NAMES = ["Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf", "Hotel"]
CARDS = "div.rounded-lg.border.bg-white"
CHIPS = "[data-testid=continues-to]"
SEED_IN_NAME = re.compile(r"\(\d+\)")


def reverse_order(team_ids: object) -> list[int]:
    return sorted(team_ids, reverse=True)  # type: ignore[call-overload]


@pytest.mark.django_db(transaction=True)
class TestSeedSourceIntegration(BaseCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def make(self, count: int, seeded: bool = True) -> Tournament:
        day = today()
        event = open_event(
            title="Origins",
            type="OPN",
            start_date=day - datetime.timedelta(days=1),
            end_date=day + datetime.timedelta(days=1),
        )
        self.tournament = Tournament.objects.create(
            event=event, status=Tournament.Status.SCHEDULING
        )
        teams = [Team.objects.create(name=NAMES[i]) for i in range(count)]
        self.tournament.teams.set(teams)
        self.api = Client()
        self.api.force_login(
            User.objects.create_user("s@example.com", "s@example.com", "pw", is_staff=True)
        )
        if seeded:
            self.tournament.initial_seeding = {str(i + 1): t.id for i, t in enumerate(teams)}
            self.tournament.current_seeding = self.tournament.initial_seeding
            self.tournament.save()
        else:
            response = self.api.put(
                f"/api/tournament/{self.tournament.id}/seeded",
                json.dumps({"seeded": False}),
                content_type="application/json",
            )
            self.assertEqual(response.status_code, HTTPStatus.OK)
            with patch("server.tournament.utils.draw_order", reverse_order):
                response = self.api.post(f"/api/tournament/{self.tournament.id}/draw")
            self.assertEqual(response.status_code, HTTPStatus.OK)
            self.tournament.refresh_from_db()
        return self.tournament

    def pools_and_bracket(self) -> None:
        utils.build_pool(self.tournament, name="A", sequence_number=1, seeding=[1, 4, 5, 8])
        utils.build_pool(self.tournament, name="B", sequence_number=1, seeding=[2, 3, 6, 7])
        utils.build_bracket(self.tournament, name="1-8", sequence_number=1)
        utils.start_tournament(self.tournament)

    def schedule(self) -> None:
        field = TournamentField.objects.create(name="Field 1", tournament=self.tournament)
        start = datetime.datetime.combine(today(), datetime.time(9), tzinfo=datetime.UTC)
        matches = Match.objects.filter(tournament=self.tournament).order_by("id")
        for i, match in enumerate(matches):
            match.time = start + datetime.timedelta(minutes=10 * i)
            match.field = field
            match.save()

    def score(self, matches: "list[Match]", draw_last: bool = False) -> None:
        for i, match in enumerate(matches):
            drawn = draw_last and i == len(matches) - 1
            response = self.api.post(
                f"/api/match/{match.id}/score",
                json.dumps(
                    {"team_1_score": 12 if drawn else 15, "team_2_score": 12 if drawn else 9}
                ),
                content_type="application/json",
            )
            self.assertEqual(response.status_code, HTTPStatus.OK, response.content)

    def pool_matches(self, name: str) -> "list[Match]":
        return list(Match.objects.filter(pool__name=name).order_by("id"))

    def open_page(self, page: str) -> None:
        self.open(f"{APP_URL}/tournament/{self.tournament.event.slug}{page}")

    def rank_labels(self) -> "list[str | None]":
        self.wait_for_element("table tbody tr td:nth-child(1)")
        return [
            el.get_attribute("aria-label")
            for el in self.find_elements("table tbody tr td:nth-child(1)")
        ]

    def chips(self) -> "list[str]":
        self.wait_for_element(CHIPS)
        return [el.text for el in self.find_elements(CHIPS)]

    def schedule_cards(self) -> str:
        self.open_page("/schedule")
        self.wait_for_element(CARDS, timeout=30)
        # innerText: on CI, Firefox returned empty .text for some cards here.
        return str(
            self.execute_script(
                f"return [...document.querySelectorAll({CARDS!r})].map(e => e.innerText).join('\\n')"
            )
        )

    def test_bracket_slots_name_their_pool_and_their_feeding_match(self) -> None:
        self.make(8)
        self.pools_and_bracket()
        self.schedule()
        text = self.schedule_cards()
        self.assertIn("1st · Pool A", text)
        self.assertIn("4th · Pool A", text)
        self.assertIn("2nd · Pool B", text)
        self.assertIn("Winner of 1v8", text)
        self.assertIn("Loser of 4v5", text)

        grid = self.get_text("table")
        self.assertIn("1st · Pool A v 4th · Pool A", grid)
        self.assertIn("W 1v8 v W 4v5", grid)

    def test_pool_chips_are_provisional_until_the_pool_is_complete(self) -> None:
        self.make(8)
        self.pools_and_bracket()
        self.score(self.pool_matches("A")[:1])
        self.open_page("/standings")
        self.click('button:contains("Pools")')
        mid = self.chips()
        self.assertEqual(len(mid), 2)
        for chip in mid:
            self.assertIn("In line for", chip)
            self.assertIn("1st–4th → Bracket 1–8", chip)  # noqa: RUF001
        self.assertEqual(self.get_text("table thead th"), "SEED")

        self.score(self.pool_matches("A")[1:])
        self.open_page("/standings")
        self.click('button:contains("Pools")')
        self.wait_for_text("Continues to")
        done, other = self.chips()
        self.assertIn("Continues to", done)
        self.assertNotIn("In line for", done)
        self.assertIn("In line for", other)

    def swiss_expectations(self) -> "dict[str, tuple[str, str]]":
        swiss = SwissRound.objects.get()
        record: dict[str, list[int]] = {t.name: [0, 0, 0] for t in self.tournament.teams.all()}
        lost: dict[str, list[str]] = {name: [] for name in record}
        for match in Match.objects.filter(swiss_round=swiss, status=Match.Status.COMPLETED):
            assert match.team_1 and match.team_2  # noqa: S101
            one, two = match.team_1.name, match.team_2.name
            if match.score_team_1 == match.score_team_2:
                record[one][2] += 1
                record[two][2] += 1
            else:
                win, lose = (one, two) if match.score_team_1 > match.score_team_2 else (two, one)
                record[win][0] += 1
                record[lose][1] += 1
                lost[lose].append(win)
        for team_id in swiss.byes.values():
            record[Team.objects.get(id=team_id).name][2] += 1
        return {
            name: ("-".join(map(str, rec)), ", ".join(lost[name]) or "–")  # noqa: RUF001
            for name, rec in record.items()
        }

    def test_swiss_record_lost_to_and_the_cut_line(self) -> None:
        self.make(5)
        utils.build_swiss_round(
            self.tournament, name="B", sequence_number=1, seeding=[1, 2, 3, 4, 5], num_rounds=2
        )
        utils.build_bracket(self.tournament, name="1-4", sequence_number=1)
        self.schedule()
        utils.start_tournament(self.tournament)
        round_1 = list(
            Match.objects.filter(sequence_number=1, swiss_round__isnull=False).order_by("id")
        )
        self.score(round_1, draw_last=True)
        self.open_page("/standings")
        self.click('button:contains("Swiss")')
        self.wait_for_text("Swiss B")
        self.wait_for_text("In line for · Top 4 → Bracket 1–4")  # noqa: RUF001
        self.assert_swiss_table()

        self.score(
            list(Match.objects.filter(sequence_number=2, team_1__isnull=False).order_by("id"))
        )
        self.open_page("/standings")
        self.click('button:contains("Swiss")')
        self.wait_for_text("Top 4 → Bracket 1–4")  # noqa: RUF001
        self.assert_text_not_visible("In line for ·")
        self.assert_swiss_table()

    def assert_swiss_table(self) -> None:
        expected = self.swiss_expectations()
        self.wait_for_element("[data-testid=swiss-rec]")
        shown = {}
        for tr in self.find_elements("table tbody tr"):
            cells = [td.text for td in tr.find_elements("css selector", "td")]
            shown[cells[1]] = (cells[8], cells[9])
        self.assertEqual(shown, expected)
        phone_lines = self.execute_script(
            "return [...document.querySelectorAll('[data-testid=swiss-line]')].map(e => e.textContent)"
        )
        for name, (rec, lost) in expected.items():
            wanted = rec if lost == "–" else f"{rec} · lost to {lost}"  # noqa: RUF001
            self.assertIn(wanted, phone_lines, name)

    def test_unseeded_shows_group_and_rank_but_no_seed_numbers(self) -> None:
        self.make(8, seeded=False)
        self.pools_and_bracket()
        self.schedule()
        self.open_page("/standings")
        self.click('button:contains("Pools")')
        self.wait_for_text("Pool A")
        ranks = [el.text for el in self.find_elements("table tbody tr td:nth-child(1)")]
        self.assertEqual(ranks, [""] * 8)
        self.assertEqual(self.get_text("table thead th"), "RANK")
        self.assertIn("In line for", self.chips()[0])
        self.assertIn("1st–4th → Bracket 1–8", self.chips()[0])  # noqa: RUF001
        self.assertEqual(self.rank_labels(), [None] * 8)
        self.score(self.pool_matches("A")[:1])
        self.open_page("/standings")
        self.click('button:contains("Pools")')
        self.chips()
        labels = [label for label in self.rank_labels() if label]
        self.assertEqual(len(labels), 4)
        for label in labels:
            self.assertTrue(label.startswith("Rank "), label)
            self.assertNotIn("Seed", label)
        text = self.schedule_cards()
        self.assertIn("1st · Pool A", text)
        self.assertNotRegex(text, SEED_IN_NAME)
