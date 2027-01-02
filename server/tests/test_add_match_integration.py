"""Add Match in the classic manager starts fresh for each tournament."""

from contextlib import ExitStack

import pytest
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.tests import test_ui
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tournament.models import CrossPool, Tournament, TournamentField


@pytest.mark.django_db(transaction=True)
class TestAddMatchIntegration(BaseCase):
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

    def tournament(self, title: str) -> Tournament:
        tournament = Tournament.objects.create(
            event=open_event(title=title, type="OPN"), status=Tournament.Status.SCHEDULING
        )
        teams = [Team.objects.create(name=f"{title} {i}") for i in range(1, 5)]
        tournament.teams.set(teams)
        tournament.initial_seeding = {str(i + 1): team.id for i, team in enumerate(teams)}
        tournament.save()
        TournamentField.objects.create(tournament=tournament, name="Field 1")
        CrossPool.objects.create(tournament=tournament)
        return tournament

    def test_switching_tournament_clears_the_chosen_stage(self) -> None:
        self.tournament("Nationals")
        regionals = self.tournament("Regionals")
        staff = User.objects.create_user(
            "staff@example.com", "staff@example.com", "pw", is_staff=True
        )
        self.sign_in_as(staff)
        self.open(f"{APP_URL}/tournament-manager")
        self.select_option_by_text("select#tournaments", "Nationals")
        self.select_option_by_text("#match-stage", "Cross Pool")
        self.wait_for_element("#match-stage-id")

        self.select_option_by_text("select#tournaments", "Regionals")
        self.wait_for_element(f"[data-tournament='{regionals.id}'] #match-stage")

        self.assert_element_not_present("#match-stage-id")
        self.assertEqual(
            "Choose a stage",
            self.execute_script(
                "const s = document.getElementById('match-stage');"
                " return s.options[s.selectedIndex].text"
            ),
        )

    def sign_in_and_pick(self, title: str) -> None:
        staff = User.objects.create_user(
            "staff@example.com", "staff@example.com", "pw", is_staff=True
        )
        self.sign_in_as(staff)
        self.open(f"{APP_URL}/tournament-manager")
        self.select_option_by_text("select#tournaments", title)

    def capture_posts(self, hold: bool = False) -> None:
        """Record Add Match POST bodies; with hold, keep the reply until window.release()."""
        self.execute_script(
            "window.sentBodies = [];"
            "const f = window.fetch;"
            "window.fetch = (url, opts) => {"
            " if (!String(url).includes('/tournament/match/') || !opts"
            "     || opts.method !== 'POST') return f(url, opts);"
            " window.sentBodies.push(opts.body);"
            f" if (!{'true' if hold else 'false'}) return f(url, opts);"
            " return new Promise(done => { window.release = () =>"
            "   done(f(url, opts).finally(() => { window.settled = true; })); });"
            "};"
        )

    def status_text(self) -> str:
        self.assert_element_present("p.mb-5.text-sm")
        return str(
            self.execute_script("return document.querySelector('p.mb-5.text-sm').textContent")
        )

    def test_changing_the_stage_type_drops_the_chosen_stage(self) -> None:
        self.tournament("Nationals")
        self.sign_in_and_pick("Nationals")
        self.select_option_by_text("#match-stage", "Cross Pool")
        self.select_option_by_index("#match-stage-id", 1)
        self.select_option_by_text("#match-stage", "Bracket")
        self.capture_posts()

        self.click("button:contains('Add Match')")
        self.wait_for_element("p.mb-5.text-sm:not(:empty)")

        sent = self.execute_script("return JSON.parse(window.sentBodies[0])")
        self.assertEqual(sent.get("stage"), "bracket")
        self.assertIsNone(sent.get("stage_id"))

    def test_switching_tournament_clears_the_last_add_match_message(self) -> None:
        self.tournament("Nationals")
        regionals = self.tournament("Regionals")
        self.sign_in_and_pick("Nationals")
        self.click("button:contains('Add Match')")
        self.wait_for_element("p.mb-5.text-sm:not(:empty)")

        self.select_option_by_text("select#tournaments", "Regionals")
        self.wait_for_element(f"[data-tournament='{regionals.id}'] #match-stage")

        self.assertEqual(self.status_text(), "")

    def test_a_late_reply_does_not_show_under_the_next_tournament(self) -> None:
        self.tournament("Nationals")
        regionals = self.tournament("Regionals")
        self.sign_in_and_pick("Nationals")
        self.capture_posts(hold=True)
        self.click("button:contains('Add Match')")
        self.wait_for_element_present("p.mb-5.text-sm")
        self.assertEqual(self.execute_script("return window.sentBodies.length"), 1)

        self.select_option_by_text("select#tournaments", "Regionals")
        self.wait_for_element(f"[data-tournament='{regionals.id}'] #match-stage")
        self.execute_script("window.release()")
        for _ in range(100):  # the reply, up to 10 s
            if self.execute_script("return window.settled === true"):
                break
            self.sleep(0.1)
        self.assertTrue(self.execute_script("return window.settled === true"))
        self.sleep(0.5)  # the reply is in; give its handlers a moment to run

        self.assertEqual(self.status_text(), "")
