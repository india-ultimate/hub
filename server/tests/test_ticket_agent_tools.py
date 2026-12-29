import datetime
import json
import re
import tempfile
from pathlib import Path
from typing import Any
from unittest import mock

from django.conf import settings
from django.http import HttpRequest
from django.test import TestCase, override_settings
from django.urls import resolve
from django.utils import timezone

from server.ai.sanitize import Sanitizer
from server.core.models import Guardianship, Player, User
from server.forms.models import Form
from server.mcp.registry import TOOLS
from server.receipts.models import Receipt
from server.receipts.money import rupees
from server.series.models import SeriesRosterInvitation
from server.subscription.models import Subscription
from server.tests.base import (
    add_teams_to_event,
    create_event,
    create_tournament,
    current_season,
    not_none,
)
from server.tests.test_ai import born_years_ago
from server.tests.test_registration_state import StateTestCase
from server.tests.test_subscription_model import make_player
from server.ticket.agent.guide import GUIDE, guide_prompt, guide_sections
from server.ticket.agent.tools import (
    HUB_TOOLS,
    MAX_TEXT,
    Lookup,
    Toolbox,
    _formatted_amounts,
    action_shapes,
)
from server.ticket.assist import similar_resolved
from server.ticket.models import Ticket, TicketMessage
from server.tournament.models import Tournament
from server.transaction.models import RazorpayTransaction
from server.utils import KOLKATA

SLUG = "nationals-2026"
EXTRA = {"search_tickets", "search_code", "read_code", "submit_answer", "abstain"}
WORDS = "membership payment unpaid"


def named(user: User, first: str, last: str) -> None:
    User.objects.filter(pk=user.pk).update(first_name=first, last_name=last)
    user.refresh_from_db()


class Case(TestCase):
    def setUp(self) -> None:
        self.me = make_player("me@x.com").user
        named(self.me, "Asha", "Rao")
        self.other_player = make_player("other@x.com")
        self.other = self.other_player.user
        named(self.other, "Zubin", "Mistry")
        self.staff = User.objects.create_user(username="s@x.com", email="s@x.com", is_staff=True)
        self.ticket = Ticket.objects.create(title=WORDS, description=WORDS, created_by=self.me)
        self.box = Toolbox(self.me, self.ticket)

    def ask(self, name: str, user: User | None = None, /, **arguments: Any) -> Lookup:
        box = self.box if user is None else Toolbox(user, self.ticket)
        return box.call(name, arguments)

    def resolved(self, title: str, creator: User, private: bool = False) -> Ticket:
        ticket = Ticket.objects.create(
            title=title,
            description=WORDS,
            created_by=creator,
            status=Ticket.Status.RESOLVED,
            is_private=private,
        )
        TicketMessage.objects.create(ticket=ticket, sender=self.staff, message=f"Fixed {title}")
        return ticket

    def order(self, order_id: str, user: User, *players: Player) -> None:
        order = RazorpayTransaction.objects.create(
            order_id=order_id,
            user=user,
            amount=12300,
            type=RazorpayTransaction.TransactionTypeChoices.ANNUAL_SUBSCRIPTION,
        )
        order.players.set(players)


class TestDefinitions(Case):
    def test_write_and_staff_tools_absent(self) -> None:
        for user in (self.me, self.staff):
            names = {d["function"]["name"] for d in Toolbox(user, self.ticket).definitions()}
            self.assertLessEqual(names, set(HUB_TOOLS) | EXTRA)
            self.assertLessEqual(EXTRA | {"whoami", "search"}, names)
            self.assertFalse([n for n in names if n in TOOLS and TOOLS[n].writes])
        # A plain member has no team admin tools.
        names = {d["function"]["name"] for d in self.box.definitions()}
        self.assertNotIn("get_team_registration", names)
        self.assertFalse(self.ask("get_team_registration", event_slug="a", team_slug="b").ok)
        self.assertFalse(self.ask("add_to_roster").ok)
        self.assertFalse(self.ask("list_tickets").ok)

    def test_definitions_offer_no_other_person(self) -> None:
        shapes = {d["function"]["name"]: d["function"] for d in self.box.definitions()}
        for shape in shapes.values():
            properties = shape["parameters"].get("properties", {})
            self.assertFalse({"player_id", "player_ids"} & set(properties), shape["name"])
        self.assertNotIn("player", shapes["search"]["parameters"]["properties"]["kind"]["enum"])
        answer = shapes["submit_answer"]["parameters"]
        self.assertEqual({"public", "private"}, set(answer["required"]))
        self.assertEqual(["reason"], shapes["abstain"]["parameters"]["required"])


class TestCalls(Case):
    def test_tools_run_as_creator(self) -> None:
        found = self.ask("whoami")
        self.assertEqual(("t1", "personal", True), (found.id, found.kind, found.ok))
        data = json.loads(found.text)
        self.assertEqual(self.me.id, data["user_id"])
        self.assertNotIn("Zubin", found.text)
        self.assertEqual("t2", self.ask("whoami").id)

    def test_tools_ignore_other_user_ids(self) -> None:
        self.order("order_theirs", self.other, self.other_player)
        for name in ("get_readiness", "get_documents", "get_membership_options"):
            for arguments in (
                {"player_id": self.other_player.id},
                {"player_ids": [self.other_player.id]},
            ):
                found = self.ask(name, **arguments)
                self.assertFalse(found.ok, name)
                self.assertNotIn("Zubin", found.text)
            found = self.ask(name)
            self.assertTrue(found.ok, found.text)
            self.assertEqual("personal", found.kind)
            self.assertIn("Asha", found.text)
            self.assertNotIn("Zubin", found.text)
        found = self.ask("list_my_payments", user_id=self.other.id)
        self.assertFalse(found.ok)
        self.assertNotIn("order_theirs", self.ask("list_my_payments").text)

    def test_wards_are_left_out(self) -> None:
        kid = User.objects.create_user(username="kid@x.com", email="kid@x.com")
        named(kid, "Kiran", "Ward")
        ward = born_years_ago(kid, 12)
        Guardianship.objects.create(user=self.me, player=ward, relation="MO")
        self.order("order_ward_by_other", self.other, ward)
        self.order("order_ward_by_me", self.me, ward)
        for name in (
            "whoami",
            "get_readiness",
            "get_documents",
            "get_membership_options",
            "list_my_payments",
        ):
            found = self.ask(name)
            self.assertTrue(found.ok, found.text)
            self.assertNotIn("Kiran", found.text, name)
        payments = self.ask("list_my_payments").text
        self.assertNotIn("order_ward_by_me", payments)
        self.assertNotIn("order_ward_by_other", payments)

    def test_payments_for_a_minor_are_left_out(self) -> None:
        kid = User.objects.create_user(username="kid2@x.com", email="kid2@x.com")
        minor = born_years_ago(kid, 12)
        self.order("order_for_minor", self.me, minor)
        self.order("order_mixed", self.me, self.other_player, minor)
        self.order("order_adults", self.me, self.other_player)
        for box in (self.box, Toolbox(self.me, self.ticket, actions=True)):
            payments = box.call("list_my_payments", {}).text
            self.assertIn("order_adults", payments)
            self.assertNotIn("order_for_minor", payments)
            self.assertNotIn("order_mixed", payments)
            self.assertNotIn(f'"player_id": {minor.id}', payments)

    def test_receipts_for_a_minor_are_left_out(self) -> None:
        kid = User.objects.create_user(username="kid3@x.com", email="kid3@x.com")
        minor = born_years_ago(kid, 12)
        self.order("order_for_minor", self.me, minor)
        self.order("order_adults", self.me, self.other_player)
        for sequence, order_id in enumerate(("order_for_minor", "order_adults"), 1):
            Receipt.objects.create(
                kind=Receipt.Kind.RECEIPT,
                transaction=RazorpayTransaction.objects.get(order_id=order_id),
                number=f"UPAI/R/{sequence}",
                financial_year="2026-27",
                sequence=sequence,
                issued_at=timezone.now(),
                payer_name="Asha Rao",
                lines=[
                    {
                        "particulars": "Regular Subscription, Season 2026-2027",
                        "people": ["A"],
                        "quantity": 1,
                        "rate": 100,
                        "amount": 100,
                    }
                ],
                total=100,
                order_id=order_id,
            )
        payments = self.ask("list_my_payments").text
        self.assertIn("UPAI/R/2", payments)
        self.assertNotIn("UPAI/R/1", payments)

    def test_payments_do_not_name_other_people(self) -> None:
        self.order("order_group", self.me, self.other_player)
        self.order("order_gift", self.other, self.me.player_profile, self.other_player)
        found = self.ask("list_my_payments")
        self.assertIn("order_group", found.text)
        self.assertIn("order_gift", found.text)
        self.assertIn(rupees(12300), found.text)
        self.assertNotIn("Zubin", found.text)

    def test_with_cards_on_the_creators_own_orders_list_who_is_on_them(self) -> None:
        self.order("order_group", self.me, self.me.player_profile, self.other_player)
        self.order("order_gift", self.other, self.me.player_profile, self.other_player)
        found = Toolbox(self.me, self.ticket, actions=True).call("list_my_payments", {})

        gift, group = sorted(json.loads(found.text)["orders"], key=lambda o: o["order_id"])
        ids = sorted(person["player_id"] for person in group["people"])
        self.assertEqual(sorted([self.me.player_profile.id, self.other_player.id]), ids)
        # Masked to placeholders before the model sees them, like the roster's
        self.assertIn(self.other, found.people)
        # Someone else paid this one: only how many it covered
        self.assertEqual(2, gift["people"])

    def test_a_creator_without_a_profile_learns_nothing_of_wards(self) -> None:
        parent = User.objects.create_user(username="pa@x.com", email="pa@x.com")
        Guardianship.objects.create(user=parent, player=self.other_player, relation="FA")
        for name in ("get_readiness", "get_documents", "get_membership_options"):
            found = self.ask(name, parent)
            self.assertTrue(found.ok, found.text)
            self.assertIn("no player profile", found.text)
            self.assertNotIn("Zubin", found.text)

    def test_tool_error_becomes_lookup(self) -> None:
        for found in (
            self.ask("no_such_tool"),
            self.ask("get_tournament"),
            self.ask("get_tournament", event_slug="nope"),
            self.ask("get_form", form_slug="nope"),
            self.ask("submit_answer", public=[], private=[]),
            self.ask("abstain", reason="x"),
            self.box.call("whoami", "not a dict"),  # type: ignore[arg-type]
        ):
            self.assertEqual(("general", False), (found.kind, found.ok), found.text)
            self.assertTrue(found.text)

    def test_text_is_capped_and_says_so(self) -> None:
        self.resolved("membership payment long", self.other)
        TicketMessage.objects.update(message="z" * MAX_TEXT)
        for index in range(20):
            TicketMessage.objects.create(
                ticket=Ticket.objects.get(title="membership payment long"),
                sender=self.staff,
                message=f"{index}" + "y" * 600,
            )
        found = self.ask("search_tickets", query=WORDS)
        self.assertLessEqual(len(found.text), MAX_TEXT)
        self.assertIn("cut", found.text[-100:])


class TestReviewFixes(Case):
    def test_documents_name_nobody_else(self) -> None:
        named(self.staff, "Guru", "Dayal")
        season = current_season()
        subscription = Subscription.objects.create(
            player=self.me.player_profile,
            season=season,
            is_active=True,
            start_date=season.start_date,
            end_date=season.end_date,
            waiver_signed_by=self.staff,
            coc_agreed_by=self.me,
        )
        found = self.ask("get_documents")
        self.assertTrue(found.ok, found.text)
        self.assertNotIn("Guru", found.text)
        (player,) = json.loads(found.text)["players"]
        self.assertEqual("someone else", player["waiver"]["signed_by"])
        self.assertEqual("you", player["coc"]["agreed_by"])
        Subscription.objects.filter(pk=subscription.pk).update(waiver_signed_by=None)
        (player,) = json.loads(self.ask("get_documents").text)["players"]
        self.assertIsNone(player["waiver"]["signed_by"])

    def test_tickets_name_their_people(self) -> None:
        self.resolved("membership payment public", self.other)
        found = self.ask("search_tickets", query=WORDS)
        self.assertEqual({self.other, self.staff}, set(found.people))
        self.assertEqual([], self.ask("whoami").people)

    def test_contacts_are_hidden_before_text_is_cut(self) -> None:
        ticket = self.resolved("membership payment public", self.other)
        # Each address or number starts before the cut at 600 and ends after it.
        Ticket.objects.filter(pk=ticket.pk).update(
            description="x " * 295 + "secretname@example.com"
        )
        TicketMessage.objects.filter(ticket=ticket).update(
            message="y " * 295 + "call 98765 43210 now"
        )
        found = self.ask("search_tickets", query="public")
        self.assertTrue(found.ok, found.text)
        self.assertNotIn("secretna", found.text)
        self.assertNotIn("98765", found.text)

    def test_forms_hidden_from_the_list_cannot_be_read(self) -> None:
        for user in (self.me, self.staff):
            form = Form.objects.create(
                title=f"Draft {user.pk}",
                slug=f"draft-{user.pk}",
                is_active=False,
                created_by=self.staff,
            )
            self.assertFalse(self.ask("get_form", user, form_slug=form.slug).ok)

    def test_form_labels_are_scrubbed(self) -> None:
        Form.objects.create(title="Mail a@b.com", slug="mail", created_by=self.staff)
        found = self.ask("get_form", form_slug="mail")
        self.assertTrue(found.ok, found.text)
        self.assertNotIn("a@b.com", found.label)
        self.assertNotIn("a@b.com", found.text)

    @override_settings(
        ALLOWED_HOSTS=["hub.indiaultimate.org", "upai-hub.fly.dev", "localhost"],
        PUBLIC_URL="https://hub.indiaultimate.org",
    )
    def test_hub_calls_use_a_host_production_allows(self) -> None:
        seen: list[tuple[str, bool]] = []

        def checking(path: str) -> Any:
            match = resolve(path)
            view = match.func

            def func(request: HttpRequest, *args: Any, **kwargs: Any) -> Any:
                seen.append((request.get_host(), request.is_secure()))
                return view(request, *args, **kwargs)

            match.func = func
            return match

        with mock.patch("server.mcp.dispatch.resolve", checking):
            found = self.ask("whoami")
        self.assertTrue(found.ok, found.text)
        self.assertEqual([("hub.indiaultimate.org", True)], seen)


class TestGeneralTools(Case):
    def setUp(self) -> None:
        super().setUp()
        self.event = create_event("Nationals 2026")
        self.event.slug = SLUG
        self.event.save()
        self.teams = add_teams_to_event(self.event, 2)
        self.tournament = create_tournament(self.event)
        Tournament.objects.filter(pk=self.tournament.pk).update(status=Tournament.Status.LIVE)
        self.lead = User.objects.create_user(
            username="lead@x.com", email="lead@x.com", is_staff=True
        )
        self.teams[0].admins.add(self.lead)
        self.tournament.directors.add(self.lead)
        self.tournament.volunteers.add(self.lead)

    def test_general_tools_same_for_any_user(self) -> None:
        for name, arguments in (
            ("get_tournament", {"event_slug": SLUG}),
            ("get_tournament", {"event_slug": SLUG, "view": "schedule"}),
            ("search", {"query": "nationals"}),
            # A username only staff may search players by.
            ("search", {"query": "other@"}),
        ):
            member, lead = self.ask(name, **arguments), self.ask(name, self.lead, **arguments)
            self.assertTrue(member.ok, member.text)
            self.assertEqual(("general", member.text), (lead.kind, lead.text))
        found = self.ask("search", query="nationals")
        self.assertIn(SLUG, found.text)

    def test_no_leaderboard(self) -> None:
        (shape,) = [
            d["function"]["parameters"]
            for d in self.box.definitions()
            if d["function"]["name"] == "get_tournament"
        ]
        self.assertNotIn("leaderboard", shape["properties"]["view"]["enum"])
        self.assertIn("schedule", shape["properties"]["view"]["enum"])
        self.assertFalse(self.ask("get_tournament", event_slug=SLUG, view="leaderboard").ok)
        description = next(
            d["function"]["description"]
            for d in self.box.definitions()
            if d["function"]["name"] == "get_tournament"
        )
        self.assertNotIn("scorers", description)

    def test_search_finds_no_people(self) -> None:
        self.assertNotIn("Zubin", self.ask("search", self.lead, query="other").text)
        self.assertNotIn("players", self.ask("search", query="Zubin").text)
        self.assertFalse(self.ask("search", query="Zubin", kind="player").ok)

    def test_tournament_and_match_urls(self) -> None:
        found = self.ask("get_tournament", event_slug=SLUG)
        self.assertEqual((self.event.title, f"/tournament/{SLUG}"), (found.label, found.url))

    def test_drafts_are_not_general(self) -> None:
        match = self.tournament.match_set.create(
            sequence_number=1,
            time=datetime.datetime(2026, 12, 1, tzinfo=datetime.UTC),
            placeholder_seed_1=1,
            placeholder_seed_2=2,
        )
        found = self.ask("get_match", match_id=match.id)
        self.assertTrue(found.ok, found.text)
        self.assertEqual("general", found.kind)
        Tournament.objects.filter(pk=self.tournament.pk).update(status=Tournament.Status.DRAFT)
        for user in (None, self.lead):
            self.assertFalse(self.ask("get_tournament", user, event_slug=SLUG).ok)
            self.assertFalse(self.ask("get_match", user, match_id=match.id).ok)
            self.assertNotIn(SLUG, self.ask("search", user, query="nationals").text)


class TestLookupTimes(Case):
    """No offset or "Z" reaches the model: match times are wall clock, the rest India time."""

    LATE_UTC = datetime.datetime(2026, 3, 12, 20, 0, tzinfo=datetime.UTC)

    def assert_india(self, found: Lookup, expected: str) -> None:
        self.assertTrue(found.ok, found.text)
        self.assertIn(f'"{expected}"', found.text)
        self.assertNotRegex(found.text, r"\d\d:\d\d(:\d\d)?(\.\d+)?(Z|[+-]\d\d:)")
        # The run step masks personal data: a time must come through it readable.
        self.assertIn(f'"{expected}"', Sanitizer().protect(found.text))

    def test_match_times_keep_their_digits(self) -> None:
        event = create_event("Nationals 2026")
        event.slug = SLUG
        event.save()
        add_teams_to_event(event, 2)
        tournament = create_tournament(event)
        Tournament.objects.filter(pk=tournament.pk).update(status=Tournament.Status.LIVE)
        match = tournament.match_set.create(
            sequence_number=1,
            time=datetime.datetime(2026, 3, 12, 23, 30, tzinfo=datetime.UTC),
            placeholder_seed_1=1,
            placeholder_seed_2=2,
        )
        for name, arguments in (
            ("get_match", {"match_id": match.id}),
            ("get_tournament", {"event_slug": SLUG, "view": "schedule"}),
        ):
            with self.subTest(name):
                self.assert_india(self.ask(name, **arguments), "2026-03-12 at 23:30")

    def test_payment_time_is_india_time(self) -> None:
        self.order("order_late", self.me, self.me.player_profile)
        RazorpayTransaction.objects.update(payment_date=self.LATE_UTC)
        self.assert_india(self.ask("list_my_payments"), "2026-03-13 at 01:30")

    def test_signing_time_is_india_time_and_plain_dates_stay(self) -> None:
        season = current_season()
        Subscription.objects.create(
            player=self.me.player_profile,
            season=season,
            is_active=True,
            start_date=season.start_date,
            end_date=season.end_date,
            waiver_signed_at=self.LATE_UTC,
        )
        found = self.ask("get_documents")
        self.assert_india(found, "2026-03-13 at 01:30")
        self.assertIn(f'"{season.start_date.isoformat()}"', found.text)

    def test_form_closing_time_is_india_time(self) -> None:
        Form.objects.create(
            title="Camp", slug="camp", created_by=self.staff, closes_at=self.LATE_UTC
        )
        for name, arguments in (("get_form", {"form_slug": "camp"}), ("list_forms", {})):
            with self.subTest(name):
                self.assert_india(self.ask(name, **arguments), "2026-03-13 at 01:30")


class TestLookupAmounts(Case):
    def test_large_fees_reach_the_model_readable(self) -> None:
        for slug, paise, shown in (("camp", 1250000, "₹12,500"), ("tour", 12500000, "₹1,25,000")):
            Form.objects.create(title=slug, slug=slug, created_by=self.staff, payment_amount=paise)
            for name, arguments in (("get_form", {"form_slug": slug}), ("list_forms", {})):
                with self.subTest(slug=slug, tool=name):
                    found = self.ask(name, **arguments)
                    self.assertNotIn("_paise", found.text)
                    protected = Sanitizer().protect(found.text)
                    self.assertIn(f'"amount": "{shown}"', protected)
                    self.assertNotIn("PHONE", protected)

    def test_payments_show_no_paise(self) -> None:
        self.order("order_mine", self.me, self.me.player_profile)
        found = self.ask("list_my_payments")
        self.assertNotIn("_paise", found.text)
        self.assertIn(rupees(12300), found.text)

    def test_an_amount_only_in_paise_is_formatted(self) -> None:
        self.assertEqual(
            {"lines": [{"amount": "₹12,500"}], "total": None, "fee": "₹1"},
            _formatted_amounts(
                {
                    "lines": [{"amount_paise": 1250000}],
                    "total_paise": None,
                    "fee_paise": 100,
                    "fee": "₹1",
                }
            ),
        )


class TestTeamTools(StateTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.mate = self.player("mate@x.com")
        named(self.mate.user, "Zubin", "Mistry")
        self.ticket = Ticket.objects.create(title="t", description="d", created_by=self.admin)
        self.box = Toolbox(self.admin, self.ticket)

    def test_team_registration_names_no_players(self) -> None:
        self.player("short@x.com", tier=None)
        for name, arguments in (
            ("get_team_registration", {"event_slug": self.event.slug, "team_slug": self.team.slug}),
            ("list_team_events", {}),
        ):
            found = self.box.call(name, arguments)
            self.assertTrue(found.ok, found.text)
            self.assertEqual("personal", found.kind)
            self.assertIn(self.team.slug, found.text)
            for word in ("Zubin", "player_id", "meter", "callout", "detail", "needs", "Waiting"):
                self.assertNotIn(word, found.text, name)
            data = json.loads(found.text)
            row = data["events"][0] if name == "list_team_events" else data
            self.assertTrue(row["steps"])
            for step in row["steps"]:
                self.assertEqual({"key", "title", "state"}, set(step))

    def test_only_teams_the_creator_admins(self) -> None:
        self.admin.is_staff = True
        self.admin.save()
        self.team.admins.remove(self.admin)
        self.team.__class__.objects.create(name="Mine", slug="mine").admins.add(self.admin)
        found = Toolbox(self.admin, self.ticket).call(
            "get_team_registration",
            {"event_slug": self.event.slug, "team_slug": self.team.slug},
        )
        self.assertFalse(found.ok)

    def test_invitations_for_wards_are_left_out(self) -> None:
        ward = self.mate
        Guardianship.objects.create(user=self.admin, player=ward, relation="MO")
        SeriesRosterInvitation.objects.create(
            series=not_none(self.event.series),
            from_user=self.admin,
            to_player=ward,
            team=self.team,
            expires_on=self.event.end_date,
        )
        found = self.box.call("list_series_invitations", {})
        self.assertTrue(found.ok, found.text)
        self.assertEqual([], json.loads(found.text)["invitations"])
        self.assertEqual([], found.people)

    def test_invitations_name_who_invited(self) -> None:
        inviter = User.objects.create_user("inv@x.com", "inv@x.com", first_name="Guru")
        SeriesRosterInvitation.objects.create(
            series=not_none(self.event.series),
            from_user=inviter,
            to_player=Player.objects.create(user=self.admin, date_of_birth="2000-01-01"),
            team=self.team,
            expires_on=self.event.end_date,
        )
        found = self.box.call("list_series_invitations", {})
        self.assertIn("Guru", found.text)
        self.assertEqual([inviter], found.people)


class TestSearchTickets(Case):
    def test_excludes_others_private_and_minors(self) -> None:
        kid = User.objects.create_user(username="kid@x.com", email="kid@x.com")
        born_years_ago(kid, 15)
        self.resolved("membership payment public", self.other)
        self.resolved("membership payment secret", self.other, private=True)
        self.resolved("membership payment child", kid)
        for user in (self.me, self.staff):
            found = self.ask("search_tickets", user, query=WORDS)
            self.assertIn("Fixed membership payment public", found.text)
            self.assertNotIn("secret", found.text)
            self.assertNotIn("child", found.text)
            self.assertEqual("general", found.kind)
            self.assertNotIn("Zubin", found.text)

    def test_labels_one_ticket(self) -> None:
        ticket = self.resolved("membership payment public", self.other)
        found = self.ask("search_tickets", query=WORDS)
        self.assertEqual(
            (f"Ticket #{ticket.id}", f"/tickets/{ticket.id}"), (found.label, found.url)
        )

    def test_includes_own_private_as_personal(self) -> None:
        self.resolved("membership payment public", self.other)
        self.resolved("membership payment mine", self.me, private=True)
        found = self.ask("search_tickets", query=WORDS)
        self.assertIn("payment mine", found.text)
        self.assertEqual("personal", found.kind)

    def test_leaves_out_this_ticket_and_hides_contacts(self) -> None:
        ticket = self.resolved("membership payment public", self.other)
        TicketMessage.objects.filter(ticket=ticket).update(message="Call 98765 43210 or a@b.com")
        Ticket.objects.filter(pk=self.ticket.pk).update(status=Ticket.Status.RESOLVED)
        TicketMessage.objects.create(ticket=self.ticket, sender=self.staff, message="Current one")
        found = self.ask("search_tickets", query=WORDS)
        self.assertNotIn("Current one", found.text)
        self.assertNotIn("98765", found.text)
        self.assertNotIn("a@b.com", found.text)


class TestOldTickets(Case):
    def age(self, ticket: Ticket, days: int, *, recorded: bool = True) -> None:
        then = timezone.now() - datetime.timedelta(days=days)
        Ticket.objects.filter(pk=ticket.pk).update(resolved_at=then if recorded else None)
        TicketMessage.objects.filter(ticket=ticket).update(created_at=then)

    def test_replies_are_dated_and_alone_support_facts(self) -> None:
        ticket = self.resolved("membership payment public", self.other)
        TicketMessage.objects.filter(ticket=ticket).update(message="Done now")
        self.age(ticket, 40)
        found = self.ask("search_tickets", query=WORDS)
        (row,) = json.loads(found.text)
        (reply,) = row["replies"]
        then = timezone.localtime(timezone.now() - datetime.timedelta(days=40), KOLKATA)
        self.assertEqual({"date": f"{then:%d %B %Y}", "text": "Done now"}, reply)
        self.assertEqual("membership payment public", row["title"])
        assert found.support is not None  # noqa: S101
        # When a reply was posted says nothing about a deadline
        self.assertEqual("Done now", found.support)
        # Neither the title nor the question
        self.assertNotIn("membership", found.support)

    def test_tickets_resolved_over_a_year_ago_are_left_out(self) -> None:
        self.age(self.resolved("membership payment recent", self.other), 300)
        self.age(self.resolved("membership payment stale", self.other), 400)
        self.age(self.resolved("membership payment unrecorded", self.other), 300, recorded=False)
        self.age(self.resolved("membership payment ancient", self.other), 400, recorded=False)
        found = self.ask("search_tickets", query=WORDS)
        for title, shown in (
            ("recent", True),
            ("unrecorded", True),
            ("stale", False),
            ("ancient", False),
        ):
            self.assertEqual(shown, f"payment {title}" in found.text, title)
        # Every other caller still sees old tickets.
        self.assertEqual(3, len(similar_resolved(WORDS, "")))
        self.assertIn(
            "membership payment stale",
            [t.title for t in similar_resolved("stale", "", limit=1)],
        )

    def test_a_failed_lookup_logs_only_the_error_class(self) -> None:
        with (
            mock.patch(
                "server.ticket.agent.tools.similar_resolved",
                side_effect=RuntimeError("Zubin's ticket"),
            ),
            self.assertLogs("server.ticket.agent.tools", "ERROR") as logs,
        ):
            found = self.ask("search_tickets", query=WORDS)
        self.assertFalse(found.ok)
        self.assertIn("RuntimeError", logs.output[0])
        self.assertNotIn("Zubin", logs.output[0])
        self.assertNotIn("Traceback", logs.output[0])


class TestCode(Case):
    def test_symlinks_and_empty_results(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root, outside = Path(folder, "repo"), Path(folder, "outside")
            for target in (
                outside / "solid.js",
                root / "server/tests/test_x.py",
                root / "frontend/src/ok.js",
            ):
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("needle\n")
            (root / "server/out.py").symlink_to(outside / "solid.js")
            (root / "server/inside.py").symlink_to(root / "server/tests/test_x.py")
            (root / "frontend/node_modules").symlink_to(outside)
            (root / "frontend/src/linked").symlink_to(outside)
            with override_settings(BASE_DIR=root):
                hits = self.ask("search_code", query="needle")
                self.assertEqual("frontend/src/ok.js:1: needle", hits.text)
                for linked in ("server/out.py", "server/inside.py", "frontend/src/linked/solid.js"):
                    self.assertFalse(self.ask("read_code", path=linked, start=1, end=2).ok, linked)
                for found in (
                    self.ask("search_code", query="haystack"),
                    self.ask("read_code", path="frontend/src/ok.js", start=5, end=9),
                    self.ask("search_tickets", query="nothing like it"),
                ):
                    self.assertFalse(found.ok, found.text)

    def test_code_search_blocks_tests_settings_and_escape(self) -> None:
        for path in (
            "../hub/settings.py",
            "hub/settings.py",
            "server/tests/test_money.py",
            "server/../hub/settings.py",
            "server/migrations/0001_initial.py",
            "frontend/node_modules/solid-js/package.json",
            "frontend/src/../node_modules/solid-js/dist/solid.js",
            "/etc/hosts",
            ".env",
            "server/nope.py",
            "server/\x00.py",
        ):
            found = self.ask("read_code", path=path, start=1, end=10)
            self.assertFalse(found.ok, path)

    def test_reads_and_searches_allowed_code(self) -> None:
        found = self.ask("read_code", path="server/ticket/access.py", start=1, end=5000)
        self.assertEqual(
            ("general", "Hub code", "", True), (found.kind, found.label, found.url, found.ok)
        )
        self.assertIn("server/ticket/access.py:1:", found.text)
        long = self.ask("read_code", path="server/api.py", start=1, end=5000)
        self.assertNotIn("server/api.py:201:", long.text)
        hits = self.ask("search_code", query="DEF CAN_HANDLE")
        self.assertIn("server/ticket/access.py:", hits.text)
        self.assertNotIn("server/tests/", hits.text)
        self.assertLessEqual(len(self.ask("search_code", query="import").text.splitlines()), 30)
        self.assertIn("frontend/src/", self.ask("search_code", query="createSignal").text)


SECTIONS = (
    "membership-fees",
    "discounted-membership",
    "waiver-and-guardian",
    "accreditation",
    "college-id",
    "account-merge",
    "team-admins",
    "rosters-and-deadlines",
    "payments-and-refunds",
    "tournament-registration",
    "spirit-captain",
    "profile",
    "tickets",
    "staff-cards",
)


class TestPrepareActionTool(TestCase):
    def test_a_list_field_says_it_takes_a_list_of_ids(self) -> None:
        described = action_shapes()["prepare_action"][0]
        self.assertIn("- remove_players: ", described)
        self.assertIn("params: registrations (registration ids, a list)", described)
        self.assertIn("params: registration (registration)", described)
        self.assertIn("a JSON array of ids", described)


class TestGuide(TestCase):
    def test_guide_sections_parse(self) -> None:
        sections = guide_sections()
        self.assertEqual(tuple(sections), SECTIONS)
        for key, section in sections.items():
            self.assertEqual(section.id, key)
            self.assertTrue(section.title)
            self.assertTrue(section.url.startswith("/"), section.url)
            self.assertTrue(section.text, key)
            self.assertIn(f"{{#{key} {section.url}}}", guide_prompt())
            self.assertIn(section.text, guide_prompt())

    def test_guide_has_no_event_specifics(self) -> None:
        prompt = guide_prompt()
        self.assertNotRegex(prompt, r"\b(19|20)\d\d\b")
        self.assertNotRegex(prompt.lower(), r"late[ -]start")
        self.assertLessEqual(len(prompt.split()), 2600)

    def test_guide_sends_people_to_tickets_not_email(self) -> None:
        self.assertNotIn("@", guide_prompt())
        self.assertIn("raise a help ticket", guide_prompt())

    def test_guide_comments_do_not_reach_the_model(self) -> None:
        self.assertIn("<!-- from ticket #", GUIDE.read_text())
        for text in (guide_prompt(), *(s.text for s in guide_sections().values())):
            self.assertNotIn("<!--", text)
            self.assertNotIn("from ticket", text)

    def test_guide_urls_are_app_routes(self) -> None:
        app = (Path(settings.BASE_DIR) / "frontend/src/components/App.js").read_text()
        routes = [
            re.sub(r":\w+", "[^/]+", route)
            for route in re.findall(r'path=\{?"([^"]+)"', app)
            if route != "*"
        ]
        for section in guide_sections().values():
            self.assertTrue(any(re.fullmatch(route, section.url) for route in routes), section.url)
