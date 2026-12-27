"""The cards that fix a player's profile and change a minor's guardian."""

import datetime
import json
from typing import Any
from unittest import mock

from django.contrib.admin.models import LogEntry
from django.test import Client

from server.core.models import Guardianship, Player, Team, User
from server.registration.models import RosterEntry
from server.series.models import Series, SeriesRegistration
from server.tests.base import create_event
from server.tests.test_code_of_conduct import ADULT, minor_dob
from server.tests.test_ticket_actions_framework import grant, shown
from server.tests.test_ticket_api import HandledTicketTestCase
from server.ticket.actions.base import Action, ActionInvalid
from server.ticket.actions.people import FixProfile, _rosters
from server.ticket.actions.runner import ActionRefused, card, prepare, run_action
from server.ticket.models import Ticket, TicketAction, TicketQuestion
from server.tournament.models import Event, Registration
from server.utils import today


def player(user: User, born: datetime.date) -> Player:
    return Player.objects.create(
        user=user, date_of_birth=born, gender="F", match_up="F", city="Pune"
    )


def answered(ticket: Ticket, **answers: str) -> TicketQuestion:
    fields = [{"key": k, "label": k, "help": "", "kind": "text"} for k in answers]
    return TicketQuestion.objects.create(
        ticket=ticket, fields=fields, status=TicketQuestion.Status.ANSWERED, answers=answers
    )


# Hub's own form would fail the asker, so the agent's rules for a card apply
CANNOT_SELF_SERVE = mock.patch.object(FixProfile, "self_serve", Action.self_serve)


def adult(email: str, first: str) -> User:
    return User.objects.create(username=email, email=email, first_name=first, last_name="Rao")


class PeopleCase(HandledTicketTestCase):
    def card(self, kind: str, **params: object) -> TicketAction:
        return prepare(self.ticket, kind, params, source="staff", by=self.staff, asker=None)

    def blocks(self, row: TicketAction) -> list[str]:
        return [c["text"] for c in shown(row, self.staff)["checks"] if c["level"] == "block"]


class TestFixProfile(PeopleCase):
    def setUp(self) -> None:
        super().setUp()
        self.staff = grant(self.staff, "change_player")
        self.creator.first_name, self.creator.last_name = "Asha", "Rao"
        self.creator.save()
        self.player = player(self.creator, ADULT)

    def fix(self, field: str, value: str) -> TicketAction:
        return self.card("fix_profile", player=self.player.pk, field=field, value=value)

    def test_fix_name(self) -> None:
        old_slug = self.player.slug
        row = self.fix("last_name", "Rai")
        data = shown(row, self.staff)
        self.assertEqual(
            {"label": "Last name", "before": "Rao", "after": "Rai"},
            {k: data["changes"][0][k] for k in ("label", "before", "after")},
        )
        self.assertIn("Their profile link will change.", [c["text"] for c in data["checks"]])
        self.assertTrue(data["can_run"], data["cannot_run_reason"])
        run_action(row.id, self.staff, {})
        self.player.refresh_from_db()
        self.assertEqual("Rai", self.player.user.last_name)
        self.assertNotEqual(old_slug, self.player.slug)

    def test_fix_college(self) -> None:
        row = self.fix("educational_institution", "IIT Bombay")
        self.assertEqual("College", shown(row, self.staff)["changes"][0]["label"])
        run_action(row.id, self.staff, {})
        self.player.refresh_from_db()
        self.assertEqual("IIT Bombay", self.player.educational_institution)

    def test_fix_dob_is_staff_only(self) -> None:
        row = self.fix("date_of_birth", "1995-06-16")
        self.assertTrue(shown(row, self.staff)["changes"][0]["staff_only"])
        data = shown(row, self.creator)
        self.assertEqual([], data["changes"])
        self.assertNotIn("1995", json.dumps(data, default=str))
        run_action(row.id, self.staff, {})
        self.player.refresh_from_db()
        self.assertEqual(datetime.date(1995, 6, 16), self.player.date_of_birth)

    def test_fix_dob_across_18_blocks(self) -> None:
        row = self.fix("date_of_birth", minor_dob().isoformat())
        self.assertEqual(
            ["Changing someone across 18 needs guardian changes. Do it in admin."],
            self.blocks(row),
        )
        with self.assertRaises(ActionRefused):
            run_action(row.id, self.staff, {})
        self.player.refresh_from_db()
        self.assertEqual(ADULT, self.player.date_of_birth)

    def test_fix_invalid_value_blocks(self) -> None:
        self.assertTrue(self.blocks(self.fix("date_of_birth", "not a date")))
        self.assertTrue(self.blocks(self.fix("city", "x" * 101)))

    def test_fix_only_own_profile_by_agent(self) -> None:
        other = player(adult("someone@example.com", "Someone"), ADULT)
        params = {"player": other.pk, "field": "city", "value": "Goa"}
        with self.assertRaises(ActionInvalid):
            prepare(self.ticket, "fix_profile", params, source="ai", by=None, asker=self.creator)
        answered(self.ticket, city="Goa")
        own = params | {"player": self.player.pk}
        # Their own profile they can fix themselves
        with self.assertRaisesMessage(ActionInvalid, "The asker can do this themselves"):
            prepare(self.ticket, "fix_profile", own, source="ai", by=None, asker=self.creator)

    @CANNOT_SELF_SERVE
    def test_fix_by_agent_needs_the_askers_answer(self) -> None:
        # The model never writes card text: the value must be one the asker typed
        params = {"player": self.player.pk, "field": "city", "value": "Goa"}
        ask = "Ask the person for the new value first."
        with self.assertRaisesMessage(ActionInvalid, ask):
            prepare(self.ticket, "fix_profile", params, source="ai", by=None, asker=self.creator)
        TicketQuestion.objects.create(ticket=self.ticket, fields=[], answers={"city": "Goa"})
        answered(self.ticket, city="Panaji")
        other = Ticket.objects.create(title="Other", description="", created_by=self.creator)
        answered(other, city="Goa")
        with self.assertRaisesMessage(ActionInvalid, ask):  # pending, other value, other ticket
            prepare(self.ticket, "fix_profile", params, source="ai", by=None, asker=self.creator)
        self.assertFalse(TicketAction.objects.exists())
        answered(self.ticket, city=" Goa ")
        prepare(self.ticket, "fix_profile", params, source="ai", by=None, asker=self.creator)
        staff_params = params | {"value": "Mumbai"}
        prepare(self.ticket, "fix_profile", staff_params, source="staff", by=self.staff, asker=None)

    def test_fix_gender_lists_rosters_and_logs(self) -> None:
        # Hub's gender limits count match_up, not gender: so a warning, never a block
        event = create_event("Nationals")
        Registration.objects.create(
            event=event, team=Team.objects.create(name="Pune"), player=self.player
        )
        RosterEntry.objects.create(
            event=event, team=Team.objects.create(name="Unpaid"), player=self.player
        )
        old = create_event("Old Open")
        Registration.objects.create(
            event=old, team=Team.objects.create(name="Goa"), player=self.player
        )
        Event.objects.filter(pk=old.pk).update(end_date=datetime.date(2020, 1, 1))
        row = self.fix("gender", "M")
        data = shown(row, self.staff)
        self.assertEqual(
            ("Gender", "Female", "Male"),
            tuple(data["changes"][0][k] for k in ("label", "before", "after")),
        )
        warn = [c for c in data["checks"] if c["text"].startswith("On these rosters")]
        self.assertEqual(1, len(warn))
        self.assertTrue(warn[0]["staff_only"])
        self.assertIn("Nationals (Pune), Nationals (Unpaid)", warn[0]["text"])
        self.assertNotIn("Old Open", warn[0]["text"])
        self.assertEqual([], self.blocks(row))
        self.assertEqual(
            [], [c for c in shown(row, self.creator)["checks"] if "Nationals" in c["text"]]
        )
        run_action(row.id, self.staff, {})
        self.player.refresh_from_db()
        self.assertEqual("M", self.player.gender)
        self.assertEqual("F", self.player.match_up)
        self.assertTrue(LogEntry.objects.filter(object_id=str(self.player.pk)).exists())

    def test_fix_gender_invalid_choice_refused(self) -> None:
        row = self.fix("gender", "Z")
        self.assertTrue(self.blocks(row))
        with self.assertRaises(ActionRefused):
            run_action(row.id, self.staff, {})
        self.player.refresh_from_db()
        self.assertEqual("F", self.player.gender)

    def test_fix_gender_keeps_other_gender(self) -> None:
        Player.objects.filter(pk=self.player.pk).update(other_gender="Non-binary")
        run_action(self.fix("gender", "O").id, self.staff, {})
        self.player.refresh_from_db()
        self.assertEqual(("O", "Non-binary"), (self.player.gender, self.player.other_gender))

    @CANNOT_SELF_SERVE
    def test_fix_gender_by_agent_needs_the_askers_answer(self) -> None:
        params = {"player": self.player.pk, "field": "gender", "value": "M"}
        with self.assertRaisesMessage(ActionInvalid, "Ask the person for the new value first."):
            prepare(self.ticket, "fix_profile", params, source="ai", by=None, asker=self.creator)
        answered(self.ticket, gender="M")
        prepare(self.ticket, "fix_profile", params, source="ai", by=None, asker=self.creator)

    @property
    def how(self) -> str:
        return (
            'On the Dashboard, under "Player information", press "Profile info", change the '
            'city and press "Submit".'
        )

    def test_agent_sends_the_player_to_their_profile(self) -> None:
        # Before asking them for the new value: they can type it in themselves
        params = {"player": self.player.pk, "field": "city", "value": "Goa"}
        with self.assertRaises(ActionInvalid) as refused:
            prepare(self.ticket, "fix_profile", params, source="ai", by=None, asker=self.creator)
        text = str(refused.exception)
        self.assertIn(self.how, text)
        self.assertIn("reply with these steps", text)
        self.assertIn("#profile", text)
        self.assertFalse(TicketAction.objects.exists())

    def test_agent_gives_the_steps_whatever_value_it_has(self) -> None:
        # Not "ask first": they can type the value in themselves
        for value in ("x" * 101, None):
            params = {"player": self.player.pk, "field": "city", "value": value}
            with self.subTest(value=value), self.assertRaisesMessage(ActionInvalid, self.how):
                prepare(
                    self.ticket, "fix_profile", params, source="ai", by=None, asker=self.creator
                )

    def test_a_blank_value_never_clears_a_field(self) -> None:
        # The value is optional only so the asker can get the steps first
        for field in ("educational_institution", "city"):
            with self.subTest(field):
                row = self.card("fix_profile", player=self.player.pk, field=field)
                self.assertEqual(["Give the new value."], self.blocks(row))
                with self.assertRaisesMessage(ActionRefused, "Give the new value."):
                    run_action(row.id, self.staff, {})
        self.player.refresh_from_db()
        self.assertEqual("Pune", self.player.city)

    def test_agent_blank_value_for_someone_else_is_not_an_answer(self) -> None:
        other = player(adult("someone@example.com", "Someone"), ADULT)
        TicketQuestion.objects.create(
            ticket=self.ticket, fields=[], status=TicketQuestion.Status.ANSWERED, answers={"x": ""}
        )
        params = {"player": other.pk, "field": "educational_institution", "value": ""}
        with self.assertRaisesMessage(ActionInvalid, "Ask the person for the new value first."):
            prepare(self.ticket, "fix_profile", params, source="ai", by=None, asker=self.creator)

    def test_staff_card_warns_the_player_can_fix_it(self) -> None:
        row = self.fix("city", "Goa")
        warn = {
            "level": "warn",
            "text": f"They can do this themselves: {self.how}",
            "staff_only": True,
        }
        self.assertEqual([warn], shown(row, self.staff)["checks"])
        self.assertEqual([], shown(row, self.creator)["checks"])
        self.assertTrue(shown(row, self.staff)["can_run"])

    def test_a_guardian_can_fix_their_wards_profile(self) -> None:
        kid = player(adult("kid@example.com", "Tara"), minor_dob())
        Guardianship.objects.create(user=self.creator, player=kid, relation="MO")
        row = self.card("fix_profile", player=kid.pk, field="city", value="Goa")
        (warn,) = [c["text"] for c in shown(row, self.staff)["checks"] if c["level"] == "warn"]
        self.assertIn('press "Profile info"', warn)

    def test_no_warning_when_the_player_could_not_fix_it(self) -> None:
        # Someone else's profile, a value Hub refuses, or a date of birth across 18
        other = player(adult("someone@example.com", "Someone"), ADULT)
        rows = [
            self.card("fix_profile", player=other.pk, field="city", value="Goa"),
            self.fix("date_of_birth", minor_dob().isoformat()),
        ]
        for row in rows:
            self.assertEqual(
                [], [c for c in shown(row, self.staff)["checks"] if "themselves" in c["text"]]
            )

    def test_fix_gender_lists_series_and_queries_dont_scale(self) -> None:
        series = Series.objects.create(
            name="League",
            start_date=today(),
            end_date=today() + datetime.timedelta(days=9),
            type="MXD",
            category="Club",
            series_roster_max_players=20,
            event_min_players_male=2,
            event_min_players_female=1,
            event_max_players_male=10,
            event_max_players_female=10,
            event_min_players_total=3,
        )
        for i in range(3):
            team = Team.objects.create(name=f"T{i}")
            SeriesRegistration.objects.create(series=series, team=team, player=self.player)
            RosterEntry.objects.create(event=create_event(f"E{i}"), team=team, player=self.player)
        self.assertIn("League (T0), League (T1)", ", ".join(_rosters(self.player)))
        with self.assertNumQueries(3):
            _rosters(self.player)

    def test_fix_non_gender_value_is_not_relabelled(self) -> None:
        change = shown(self.fix("city", "M"), self.staff)["changes"][0]
        self.assertEqual("M", change["after"])

    def test_fix_gender_from_other_keeps_other_gender(self) -> None:
        Player.objects.filter(pk=self.player.pk).update(gender="O", other_gender="Non-binary")
        run_action(self.fix("gender", "M").id, self.staff, {})
        self.player.refresh_from_db()
        self.assertEqual(("M", "Non-binary"), (self.player.gender, self.player.other_gender))

    @CANNOT_SELF_SERVE
    def test_fix_gender_by_agent_refused_when_it_differs_from_the_answer(self) -> None:
        answered(self.ticket, gender="F")
        params = {"player": self.player.pk, "field": "gender", "value": "M"}
        with self.assertRaisesMessage(ActionInvalid, "Ask the person for the new value first."):
            prepare(self.ticket, "fix_profile", params, source="ai", by=None, asker=self.creator)

    @CANNOT_SELF_SERVE
    def test_fix_dob_not_preparable_by_agent(self) -> None:
        # No date of birth to or from the model, even for the asker's own profile
        params = {"player": self.player.pk, "field": "date_of_birth", "value": "1995-06-16"}
        with self.assertRaisesMessage(ActionInvalid, "Only staff can change a date of birth."):
            prepare(self.ticket, "fix_profile", params, source="ai", by=None, asker=self.creator)
        self.assertFalse(TicketAction.objects.exists())
        row = prepare(self.ticket, "fix_profile", params, source="staff", by=self.staff, asker=None)
        self.assertEqual("date_of_birth", row.params["field"])

    def test_fix_needs_change_player(self) -> None:
        row = self.fix("city", "Goa")
        bare = User.objects.create(username="bare", is_staff=True)
        with self.assertRaisesMessage(ActionRefused, "server.change_player"):
            run_action(row.id, bare, {})

    def test_stale_fix_profile_player_gone(self) -> None:
        row = self.fix("city", "Goa")
        Player.objects.filter(pk=self.player.pk).delete()
        self.assertTrue(self.blocks(row))
        with self.assertRaises(ActionRefused):
            run_action(row.id, self.staff, {})


class TestGuardianLink(PeopleCase):
    def setUp(self) -> None:
        super().setUp()
        self.staff = grant(self.staff, "change_guardianship")
        self.minor = player(adult("kid@example.com", "Tara"), minor_dob())
        self.mum = adult("mum@example.com", "Mum")
        Guardianship.objects.create(user=self.mum, player=self.minor, relation="MO")

    def link(self, email: str = "dad@example.com", **over: Any) -> TicketAction:
        params = {"player": self.minor.pk, "email": email, "relation": "FA"} | over
        return self.card("guardian_link", **params)

    def test_guardian_change_emails_both(self) -> None:
        row = self.link()
        data = shown(row, self.staff)
        self.assertEqual(
            ["The new guardian (a link to confirm)", "Mum Rao (the previous guardian)"],
            data["emails"],
        )
        self.assertEqual(
            ("Mum Rao", "dad@example.com"),
            (data["changes"][0]["before"], data["changes"][0]["after"]),
        )
        self.assertTrue(data["can_run"], data["cannot_run_reason"])
        with mock.patch("server.guardians.emails.queue_emails") as queue:
            run_action(row.id, self.staff, {})
        sent = [to for call in queue.call_args_list for m in call.args[0] for to in m.to]
        self.assertIn("dad@example.com", sent)
        self.assertIn("mum@example.com", sent)
        g = Guardianship.objects.get(player=self.minor)
        self.assertEqual(("dad@example.com", "FA"), (g.user.email, g.relation))

    def test_guardian_creator_view_has_no_email(self) -> None:
        row = self.link()
        data = shown(row, self.creator)
        self.assertEqual("Change Tara's guardian", data["title"])
        text = json.dumps(data, default=str)
        self.assertNotIn("@", text)
        self.assertFalse([c for c in data["changes"] + data["checks"] if c["staff_only"]])
        # The handler sees it
        self.assertIn("dad@example.com", json.dumps(shown(row, self.staff), default=str))
        # Neither do other readers
        self.assertIsNone(card(row, self.outsider))

    def test_guardian_not_preparable_by_agent(self) -> None:
        params = {"player": self.minor.pk, "email": "dad@example.com", "relation": "FA"}
        with self.assertRaisesMessage(ActionInvalid, "Only staff can prepare this."):
            prepare(self.ticket, "guardian_link", params, source="ai", by=None, asker=self.creator)

    def test_staff_card_warns_the_minor_or_guardian_can_change_it(self) -> None:
        def warns() -> list[str]:
            row = self.link()
            return [
                c["text"] for c in shown(row, self.staff)["checks"] if "themselves" in c["text"]
            ]

        self.assertEqual([], warns())  # the creator is neither
        how = (
            'They can do this themselves: On the Dashboard, under "Player information", press '
            '"Change guardian", enter the new guardian\'s email and press "Save".'
        )
        for who in (self.minor.user, self.mum):
            Ticket.objects.filter(pk=self.ticket.pk).update(created_by=who)
            self.ticket.refresh_from_db()
            self.assertEqual([how], warns())
        # Not to the minor's own email, which Hub refuses
        row = self.link("kid@example.com")
        self.assertEqual(
            [], [c for c in shown(row, self.staff)["checks"] if "themselves" in c["text"]]
        )

    def test_guardian_blocks_adult_and_own_email(self) -> None:
        row = self.link("kid@example.com")
        self.assertEqual(
            ["That's Tara's own account. A guardian needs their own email."], self.blocks(row)
        )
        # About the guardian's account, a third party's: for handlers only
        self.assertTrue(all(c["staff_only"] for c in shown(row, self.staff)["checks"]))
        grown = player(adult("big@example.com", "Big"), ADULT)
        row = self.card("guardian_link", player=grown.pk, email="dad@example.com", relation="FA")
        self.assertEqual(["Big isn't a minor."], self.blocks(row))

    def test_guardian_same_guardian(self) -> None:
        self.assertEqual(
            ["This is already Tara's guardian."],
            self.blocks(self.link("mum@example.com", relation="MO")),
        )
        row = self.link("mum@example.com", relation="LG")
        self.assertEqual([], shown(row, self.staff)["emails"])
        with mock.patch("server.guardians.emails.queue_emails") as queue:
            run_action(row.id, self.staff, {})
        queue.assert_not_called()
        g = Guardianship.objects.get(player=self.minor)
        self.assertEqual((self.mum, "LG"), (g.user, g.relation))

    def test_guardian_before_falls_back_to_email(self) -> None:
        User.objects.filter(pk=self.mum.pk).update(first_name="", last_name="")
        data = shown(self.link(), self.staff)
        self.assertEqual("mum@example.com", data["changes"][0]["before"])
        self.assertTrue(data["changes"][0]["staff_only"])

    def test_guardian_needs_change_guardianship(self) -> None:
        row = self.link()
        staff = grant(User.objects.create(username="plain", is_staff=True), "change_player")
        with self.assertRaisesMessage(ActionRefused, "server.change_guardianship"):
            run_action(row.id, staff, {})
        self.assertEqual(self.mum, Guardianship.objects.get(player=self.minor).user)

    def test_stale_guardian_link_turned_18(self) -> None:
        row = self.link()
        Player.objects.filter(pk=self.minor.pk).update(date_of_birth=ADULT)
        self.assertEqual(["Tara isn't a minor."], self.blocks(row))
        with self.assertRaises(ActionRefused):
            run_action(row.id, self.staff, {})
        self.assertEqual(self.mum, Guardianship.objects.get(player=self.minor).user)

    def test_put_guardian_endpoint_unchanged(self) -> None:
        client = Client()
        client.force_login(self.minor.user)
        url = f"/api/players/{self.minor.pk}/guardian"
        body = {"first_name": "D", "last_name": "R", "email": "kid@example.com", "relation": "FA"}
        r = client.put(url, body, content_type="application/json")
        self.assertEqual(400, r.status_code)
        self.assertEqual(
            "That's Tara's own account. A guardian needs their own email.", r.json()["message"]
        )
        with mock.patch("server.guardians.emails.queue_emails"):
            r = client.put(
                url, body | {"email": "dad@example.com"}, content_type="application/json"
            )
        self.assertEqual(200, r.status_code)
        self.assertEqual("dad@example.com", r.json()["guardian"]["email"])
