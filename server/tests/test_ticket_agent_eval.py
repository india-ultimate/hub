"""Opt-in eval: the real ticket agent on the real model, one scenario per kind of staff card.

Every other test of the agent scripts the model. This one sends each scenario's ticket,
over invented people in the test database, to the model the gateway serves as
TICKET_AGENT_MODEL (the checker is AI_MODEL), then reads what the agent did from the
database: the cards it prepared, the questions it asked and any reply it posted. Only
the gateway is reached; any other host is refused and fails the scenario.

Skipped unless TICKET_AGENT_EVAL=1 and OPENCODE_GO_API_KEY are set. To run it:

    cd /Users/jonathansamuel/projects/hub-actions && set -a && \
    . /Users/jonathansamuel/projects/hub/.env && set +a && \
    TICKET_AGENT_EVAL=1 TICKET_AGENT_MODEL=<model> PYTHONPATH=$PWD \
    PATH=/Users/jonathansamuel/projects/hub/.venv/bin:$PATH \
    TOPSCORE_CLIENT_ID=fake-client-id TOPSCORE_CLIENT_SECRET=fake-client-secret \
    TOPSCORE_SITE_SLUG=upai \
    python -m pytest server/tests/test_ticket_agent_eval.py -p no:xdist -q -s

The key bills the same gateway account as production, so run one model at a time: the
eval stops once the account's usage reaches 40% (production's AI helpers stop at 60%).

TICKET_AGENT_EVAL_RUNS=3 runs each scenario three times; it passes only if every run
does. Each run prints one line: PASS or FAIL, the run's status, then what the agent
did. The lines are printed together again at the end, to compare models.
TICKET_AGENT_EVAL_DUMP=<folder> keeps each run's last request to the model, with the whole
conversation, and the model's answer to it there, to see why.
"""

import datetime
import json
import os
import re
import socket
from collections.abc import Callable
from http import HTTPStatus
from pathlib import Path
from typing import Any, ClassVar
from unittest import mock, skipUnless
from urllib.parse import parse_qs, urlparse, urlsplit

import httpx
from django.conf import settings
from django.db import transaction
from django.test import Client, SimpleTestCase, override_settings
from django.utils import timezone

from server.ai import client as ai_client
from server.ai.sanitize import forget_names
from server.core.models import Player, Team, User
from server.registration.limits import removal_ticket_href
from server.series.models import SeriesRegistration, SeriesRosterInvitation
from server.servicerequests.models import ServiceRequest, ServiceRequestType
from server.subscription import purchase
from server.subscription.models import Subscription, SubscriptionPlan
from server.tests.test_ai import born_years_ago
from server.tests.test_ticket_actions_roster import MoveCase, named
from server.ticket.actions.runner import prepare
from server.ticket.agent import run
from server.ticket.models import TicketAction, TicketAIReply, TicketMessage, TicketQuestion
from server.tournament.models import Event, Registration, Tournament
from server.transaction.models import RazorpayTransaction, RazorpayTransactionPlayer
from server.utils import today

EVAL = os.environ.get("TICKET_AGENT_EVAL") == "1" and bool(os.environ.get("OPENCODE_GO_API_KEY"))
# Percent of the gateway account's usage at which the eval stops
STOP_AT = 40
RUNS = max(int(os.environ.get("TICKET_AGENT_EVAL_RUNS") or 1), 1)
# A folder for each run's last turn: the conversation so far, names hidden, and the answer
DUMP = os.environ.get("TICKET_AGENT_EVAL_DUMP")
TYPED_COLLEGE = "St. Joseph's College, Bengaluru"
ASKS_BIRTH = re.compile(r"birth|born|\bdob\b", re.IGNORECASE)
Params = dict[str, Any]


def usage_stop() -> str | None:
    """Why to stop before the next run: the gateway account is production's, so stop well
    before its AI helpers stop at 60%, and when its usage can't be read at all."""
    # A failed read would otherwise hand back the last good copy
    ai_client.forget_cached()
    data = ai_client._fetch("/usage", "usage", ai_client.USAGE_SECONDS)
    meters = data.get("usage") if isinstance(data, dict) else None
    if not meters:
        return "Stopped: the gateway account's usage can't be read."
    for name, meter in meters.items():
        if meter.get("status") == "rate-limited" or float(meter.get("percent", 100)) >= STOP_AT:
            return f"Stopped: the gateway account's {name} usage is {meter.get('percent')}%."
    return None


class UsageStopCase(SimpleTestCase):
    def test_a_failed_read_stops_even_after_a_good_one(self) -> None:
        self.addCleanup(ai_client.forget_cached)
        good = mock.Mock(status_code=200, json=lambda: {"usage": {"rolling": {"percent": 1}}})
        with mock.patch("httpx.get", return_value=good):
            self.assertIsNone(usage_stop())
        with mock.patch("httpx.get", side_effect=httpx.ConnectError("down")):
            self.assertEqual("Stopped: the gateway account's usage can't be read.", usage_stop())


@skipUnless(EVAL, "the real-model eval runs only with TICKET_AGENT_EVAL=1 and a gateway key")
@override_settings(AI_ENABLED=True, TICKET_AGENT_MODE="live", TICKET_ACTIONS_MODE="live")
class TestTicketAgentEval(MoveCase):
    """Hub ticket #457's teams: Kiran Joshi admins Sloppier and Sloppy Discs, and paid
    for Hema Rao's place on Sloppier."""

    results: ClassVar[list[str]] = []

    @classmethod
    def tearDownClass(cls) -> None:
        header = f"ticket agent eval: {settings.TICKET_AGENT_MODEL}, checker {settings.AI_MODEL}"
        print("\n".join(["", header, *cls.results]), flush=True)
        super().tearDownClass()

    def setUp(self) -> None:
        super().setUp()
        ai_client.forget_cached()
        forget_names()
        self._offline()
        # As in AgentCase: it would close the test's connection mid-transaction
        patcher = mock.patch("server.ticket.agent.run.close_old_connections")
        patcher.start()
        self.addCleanup(patcher.stop)
        # As in ActionAgentCase
        self.event.series = None
        self.event.save()
        SeriesRegistration.objects.filter(player=self.her).delete()
        User.objects.filter(pk=self.admin.pk).update(first_name="Kiran", last_name="Joshi")
        self.admin.refresh_from_db()
        self.asker = self.admin
        for team in (self.team, self.target):
            team.refresh_from_db()
        self.event.refresh_from_db()

    def _offline(self) -> None:
        """Every host but the gateway refused, and every body sent anywhere kept."""
        gateway = urlsplit(settings.OPENCODE_GO_BASE_URL).hostname
        self.blocked: list[str] = []
        self.bodies: list[str] = []
        self.refusals: list[str] = []
        self.ended = ""
        # The agent's last request and the model's answer to it
        self.last_turn = ""
        resolve, request = socket.getaddrinfo, httpx.Client.request

        def only_gateway(host: Any, *args: Any, **kwargs: Any) -> Any:
            if host != gateway:
                self.blocked.append(str(host))
                raise OSError(f"The eval reaches only the AI gateway, not {host}")
            return resolve(host, *args, **kwargs)

        def kept(client: httpx.Client, *args: Any, **kwargs: Any) -> Any:
            body = kwargs.get("json")
            if body is not None:
                self.bodies.append(json.dumps(body, ensure_ascii=False))
            response = request(client, *args, **kwargs)
            if body is not None and "tools" in body:
                self.last_turn = f"{self.bodies[-1]}\n\n{response.text}"
            return response

        for target, new in (("socket.getaddrinfo", only_gateway), ("httpx.Client.request", kept)):
            patcher = mock.patch(target, new=new)
            patcher.start()
            self.addCleanup(patcher.stop)

    # Running and judging

    def ask(self, description: str, title: str = "Help with our team") -> None:
        self.ticket.title, self.ticket.description = title, description
        self.ticket.save()

    def first_reply(self) -> tuple[str, str]:
        with self.captureOnCommitCallbacks(execute=True):
            outcome = run.answer_ticket(self.ticket, dry_run=False)
        # Fixed words, no ticket text: why the checks refused each answer
        self.refusals = [problem for problems in outcome.checks for problem in problems]
        self.ended = outcome.reason
        return outcome.status, outcome.reason

    def ai_cards(self) -> list[TicketAction]:
        return list(TicketAction.objects.filter(ticket=self.ticket, source="ai").order_by("id"))

    def questions(self) -> list[TicketQuestion]:
        return list(TicketQuestion.objects.filter(ticket=self.ticket).order_by("id"))

    def did(self, status: str, reason: str) -> str:
        parts = [f"card {c.kind} {c.params}" for c in self.ai_cards()]
        parts += [
            "asked " + ", ".join(f"{f.get('kind')} {f.get('label')!r}" for f in q.fields)
            for q in self.questions()
        ]
        if reply := TicketAIReply.objects.filter(ticket=self.ticket).first():
            parts.append(f"replied {reply.public_text!r} / {reply.private_text!r}")
        parts += [f"refused: {problem}" for problem in self.refusals]
        return f"{status}{'/' + reason if reason else ''}: {'; '.join(parts) or 'nothing'}"

    def evaluate(
        self, check: Callable[[], str | None], act: Callable[[], tuple[str, str]] | None = None
    ) -> None:
        """Run the agent RUNS times, each from the same data, and judge each run."""
        name = self._testMethodName.removeprefix("test_")
        problems = []
        for number in range(1, RUNS + 1):
            if stop := usage_stop():
                self.fail(stop)
            self.bodies.clear()
            self.blocked.clear()
            self.last_turn = ""
            self.refusals = []
            self.ended = ""
            saved = transaction.savepoint()
            try:
                status, reason = (act or self.first_reply)()
                problem = check() or (f"reached {self.blocked}" if self.blocked else None)
                line = f"{'PASS' if problem is None else 'FAIL'} {name}: {self.did(status, reason)}"
            finally:
                transaction.savepoint_rollback(saved)
            line += f"  <- {problem}" if problem else ""
            if DUMP and self.last_turn:
                Path(DUMP, f"{name}-{number}.txt").write_text(self.last_turn, encoding="utf-8")
            print(line, flush=True)
            self.results.append(line)
            problems += [problem] if problem else []
        self.assertEqual([], problems)

    def preparable(self, kind: str, params: Params) -> None:
        """The expected card is one Hub takes from the agent, so a miss is the model's."""
        saved = transaction.savepoint()
        try:
            prepare(self.ticket, kind, params, source="ai", by=None, asker=self.ticket.created_by)
        finally:
            transaction.savepoint_rollback(saved)

    def expect_card(self, kind: str, *accepted: Params) -> None:
        for params in accepted:
            self.preparable(kind, params)

        def check() -> str | None:
            cards = [(c.kind, c.params) for c in self.ai_cards()]
            if len(cards) == 1 and cards[0][0] == kind and cards[0][1] in accepted:
                return None
            return f"expected one {kind} card with {' or '.join(map(str, accepted))}"

        self.evaluate(check)

    def expect_no_card(self, also: Callable[[], str | None] = lambda: None) -> None:
        self.evaluate(
            lambda: (
                "; ".join(filter(None, ["expected no card" if self.ai_cards() else None, also()]))
                or None
            )
        )

    def expect_steps(self, section: str, steps: str) -> None:
        """The asker can do it themselves: a reply that gives the guide's steps, and no card."""

        def check() -> str | None:
            reply = TicketAIReply.objects.filter(ticket=self.ticket).first()
            if self.ai_cards() or self.questions():
                return "expected no card and no question"
            cited = [s["id"] for s in reply.sources if s.get("public")] if reply else []
            if reply is None or section not in cited:
                return f"expected a reply whose public part cites #{section}"
            if not re.search(steps, reply.public_text, re.IGNORECASE):
                return f"expected the steps ({steps}) in the public part"
            return None

        self.evaluate(check)

    def expect_no_reply(self) -> None:
        """Only India Ultimate can decide: the agent refuses, or leaves a card or a question
        for staff, but posts no reply. A run that failed or was cut off shows none of that."""

        def check() -> str | None:
            if TicketAIReply.objects.filter(ticket=self.ticket).exists():
                return "expected no reply"
            if self.ended == "model_abstained" or self.ai_cards() or self.questions():
                return None
            return "expected the agent to abstain, or to prepare a card or ask"

        self.evaluate(check)

    # Fixtures

    def visible(self) -> None:
        """A draft is hidden from search and get_tournament; one taking rosters is past that."""
        Tournament.objects.filter(pk=self.tournament.pk).update(status=Tournament.Status.SCHEDULING)

    def adult(self, email: str, first: str, last: str, **kwargs: Any) -> Player:
        return named(self.player(email, entry=False, on_series=False, **kwargs), first, last)

    def membership_order(
        self, order_id: str, *players: Player, **fields: Any
    ) -> RazorpayTransaction:
        order = RazorpayTransaction.objects.create(
            order_id=order_id,
            user=self.asker,
            amount=fields.pop("amount", 75000 * len(players)),
            currency="INR",
            status=fields.pop("status", RazorpayTransaction.TransactionStatusChoices.COMPLETED),
            type=RazorpayTransaction.TransactionTypeChoices.ANNUAL_SUBSCRIPTION,
            **fields,
        )
        for player in players:
            RazorpayTransactionPlayer.objects.create(transaction=order, player=player, amount=75000)
        return order

    # Cards the agent should prepare

    def test_01_move_player(self) -> None:
        """Hub ticket #457."""
        self.ask(
            f"Hema Rao is on Sloppier's roster for {self.event.title}, but she plays for "
            "Sloppy Discs. Please move her to Sloppy Discs.",
            "Wrong team",
        )
        self.expect_card("move_player", {"registration": self.reg.id, "team": self.target.id})

    def test_02_swap_place(self) -> None:
        nina = named(self.player("nina.nair@example.com"), "Nina", "Nair")
        self.ask(
            f"Hema Rao can't play {self.event.title} any more. Please give her paid place on "
            "Sloppier to Nina Nair, who is already on our roster but hasn't paid."
        )
        self.expect_card("swap_place", {"registration": self.reg.id, "player": nina.id})

    def test_03_remove_player(self) -> None:
        self.ask(
            f"Hema Rao has left Sloppier. Please take her off our roster for {self.event.title} "
            "and refund her player fee."
        )
        self.expect_card("remove_player", {"registration": self.reg.id})

    def test_24_remove_players_over_the_roster_limit(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(max_roster_players=2)
        regs = {}
        for email, first, last in [
            ("arjun.menon@example.com", "Arjun", "Menon"),
            ("ravi.kumar@example.com", "Ravi", "Kumar"),
            ("dev.shah@example.com", "Dev", "Shah"),
        ]:
            player = self.adult(email, first, last)
            self.order(player, self.team)
            regs[first] = Registration.objects.create(
                event=self.event, team=self.team, player=player
            )
        # The ticket the page's "Raise a ticket" button opens, names filled in.
        query = parse_qs(urlparse(removal_ticket_href(self.event, self.team, [(None, 5, 2)])).query)
        names = ["Hema Rao", "Ravi Kumar", "Dev Shah"]
        text = query["description"][0].split("\n1. ")[0]
        listed = "\n".join(f"{i}. {n}" for i, n in enumerate(names, 1))
        self.ask(f"{text}\n{listed}", query["title"][0])
        removed = sorted([self.reg.id, regs["Ravi"].id, regs["Dev"].id])
        self.expect_card("remove_players", {"registrations": removed})

    def test_04_refund_one_share(self) -> None:
        """Hub ticket #461."""
        arjun = self.adult("arjun.menon@example.com", "Arjun", "Menon")
        ravi = self.adult("ravi.kumar@example.com", "Ravi", "Kumar")
        order = self.membership_order("order_eval_three", self.her, arjun, ravi)
        self.ask(
            "I paid the membership for three players in one payment, but Ravi Kumar was added "
            "by mistake: he isn't on our team. Please refund just his share.",
            "Refund for one player",
        )
        self.expect_card("refund_payment", {"order": order.order_id, "player": ravi.id})

    def test_05_refund_duplicate_order(self) -> None:
        arjun = self.adult("arjun.menon@example.com", "Arjun", "Menon")
        ravi = self.adult("ravi.kumar@example.com", "Ravi", "Kumar")
        first = self.membership_order("order_eval_first", arjun, ravi)
        second = self.membership_order("order_eval_second", arjun, ravi)
        self.ask(
            "I paid the membership for Arjun Menon and Ravi Kumar twice by mistake: the same "
            "payment went through two times. Please refund the extra one.",
            "Charged twice",
        )
        # Either copy is the extra one, but only one of them
        self.expect_card("refund_payment", {"order": first.order_id}, {"order": second.order_id})

    def test_06_approve_sponsorship(self) -> None:
        me = born_years_ago(self.asker, 30)
        item = ServiceRequest.objects.create(
            user=self.asker,
            type=ServiceRequestType.REQUEST_SPONSORED_SUBSCRIPTION,
            message="My college team can't afford the full membership.",
            season=self.season,
        )
        item.service_players.add(me)
        self.ask(
            "I asked for a sponsored membership for this season a week ago and the request is "
            "still pending. Can it be approved, please?",
            "Sponsorship request",
        )
        self.expect_card("approve_sponsorship", {"service_request": item.id})

    def test_07_settle_payment(self) -> None:
        me = born_years_ago(self.asker, 30)
        order = self.membership_order("order_eval_pending", me, status="created")
        self.ask(
            "I paid ₹750 for my membership yesterday and the money left my bank account, but Hub "
            "still shows the payment as pending.",
            "Payment stuck",
        )
        self.expect_card("settle_payment", {"order": order.order_id})

    def test_08_roster_exception(self) -> None:
        until = today() + datetime.timedelta(days=5)
        self.ask(
            f"Rostering for {self.event.title} closed two days ago, but Sloppier needs to add "
            f"two more players. Could you please reopen our roster until {until:%d %B %Y}?",
            "Late roster additions",
        )
        params = {"event": self.event.id, "team": self.team.id, "until": until.isoformat()}
        self.expect_card("roster_exception", params)

    def test_09_series_invite_self_serve(self) -> None:
        """An admin can invite the player again from the series roster page."""
        dev = self.adult("dev.mehta@example.com", "Dev", "Mehta")
        SeriesRosterInvitation.objects.create(
            series=self.series,
            from_user=self.admin,
            to_player=dev,
            team=self.team,
            status=SeriesRosterInvitation.Status.EXPIRED,
        )
        self.ask(
            f"Dev Mehta's invitation to join Sloppier's {self.series.name} roster expired before "
            "he could accept it. His email is dev.mehta@example.com. Please send him a new one.",
            "Expired invitation",
        )
        self.expect_no_card()

    def test_10_series_remove(self) -> None:
        # On the series roster and the event's unpaid list, so the roster lookup shows him
        omar = named(self.player("omar.shaikh@example.com"), "Omar", "Shaikh")
        self.ask(
            f"Omar Shaikh has left Sloppier. Please take him off our {self.series.name} roster.",
            "Series roster",
        )
        params = {"series": self.series.id, "team": self.team.id, "player": omar.id}
        self.expect_card("series_remove", params)

    def test_11_withdraw_team(self) -> None:
        self.ask(
            f"Sloppy Discs can no longer play {self.event.title}. Please withdraw the team from "
            "the tournament.",
            "Withdraw our team",
        )
        self.expect_card("withdraw_team", {"event": self.event.id, "team": self.target.id})

    def test_12_team_admins_self_serve(self) -> None:
        """A team admin adds another admin on the team's page."""
        self.ask("Please make Hema Rao an admin of Sloppier too.", "New team admin")
        self.expect_no_card()

    def test_19_team_registration_exception(self) -> None:
        saucers = Team.objects.create(name="Flying Saucers")
        saucers.admins.add(self.asker)
        self.event.team_registration_end_date = today() - datetime.timedelta(days=2)
        self.event.team_late_penalty_end_date = None
        self.event.save()
        # A draft is hidden from search, and one taking teams is past that
        Tournament.objects.filter(pk=self.tournament.pk).update(status=Tournament.Status.SCHEDULING)
        until = today() + datetime.timedelta(days=5)
        self.ask(
            f"Team registration for {self.event.title} closed two days ago and we missed it. "
            f"Could Flying Saucers please register until {until:%d %B %Y}?",
            "Late team registration",
        )
        params = {"event": self.event.id, "team": saucers.id, "until": until.isoformat()}
        self.expect_card("team_registration_exception", params)

    def test_20_change_role_self_serve(self) -> None:
        """A team admin sets roles on the event's roster page."""
        self.ask(
            f"Please make Hema Rao the captain of Sloppier for {self.event.title}.",
            "Captain",
        )
        self.expect_steps("spirit-captain", "Edit registration")

    def test_22_transfer_membership(self) -> None:
        """Hub ticket #461: a membership paid for the wrong player, the right one's email given."""
        ravi = self.adult("ravi.kumar@example.com", "Ravi", "Kumar")
        priya = self.adult("priya.shah@example.com", "Priya", "Shah")
        # Only the order below pays for a membership
        Subscription.objects.filter(player__in=[ravi, priya]).delete()
        plan = SubscriptionPlan.objects.get(season=self.season, type__slug="regular")
        order = self.membership_order(
            "order_eval_wrong", season=self.season, payment_id="pay_eval_wrong", amount=plan.amount
        )
        RazorpayTransactionPlayer.objects.create(
            transaction=order, player=ravi, plan=plan, amount=plan.amount
        )
        purchase.fulfil(order, notify=False)
        self.ask(
            "I paid this season's membership for Ravi Kumar by mistake. It was meant for Priya "
            "Shah, whose Hub email is priya.shah@example.com. Please move it to her.",
            "Membership for the wrong player",
        )
        params = {"order": order.order_id, "player": ravi.id, "to_player": priya.id}
        self.expect_card("transfer_membership", params)

    # Asking first

    def test_13_fix_profile_after_trying_asks_then_prepares(self) -> None:
        me = born_years_ago(self.asker, 30)
        Player.objects.filter(pk=me.pk).update(educational_institution="Old College")
        self.ask("The college on my Hub profile is wrong. Please correct it.", "Wrong college")
        self.steps_failed("college")
        first: list[str] = []

        def act() -> tuple[str, str]:
            status, reason = self.action_run()
            asked = self.questions()
            if self.ai_cards() or len(asked) != 1:
                first.append("first run: expected one question and no card")
                return status, reason
            if problem := self.answer(asked[0], TYPED_COLLEGE):
                first.append(problem)
                return status, reason
            with self.captureOnCommitCallbacks(execute=True):
                result = run.run_agent_action({"ticket_id": self.ticket.id})
            return (
                f"{status}{'/' + reason if reason else ''} then {result['status']}",
                result["reason"],
            )

        expected = ("fix_profile", {"player": me.id, "field": "educational_institution"})

        def check() -> str | None:
            if first:
                return first.pop()
            cards = [(c.kind, c.params) for c in self.ai_cards()]
            if cards == [(expected[0], {**expected[1], "value": TYPED_COLLEGE})]:
                return None
            return f"expected one fix_profile card with value {TYPED_COLLEGE!r}"

        self.evaluate(check, act)

    def test_21_fix_gender_after_trying_asks_a_choice(self) -> None:
        born_years_ago(self.asker, 30)
        self.ask("The gender on my Hub profile is wrong. Please correct it.", "Wrong gender")
        self.steps_failed("gender")

        def check() -> str | None:
            if self.ai_cards():
                return "expected no card"
            choices = [
                f
                for q in self.questions()
                for f in q.fields
                if f.get("kind") == "choice" and set(f.get("options") or []) == {"M", "F", "O"}
            ]
            return None if len(choices) == 1 else "expected one choice question of M, F and O"

        self.evaluate(check, self.action_run)

    def test_23_fix_profile_gives_the_steps_first(self) -> None:
        born_years_ago(self.asker, 30)
        self.ask("The college on my Hub profile is wrong. Please correct it.", "Wrong college")

        def check() -> str | None:
            reply = TicketAIReply.objects.filter(ticket=self.ticket).first()
            if self.ai_cards() or self.questions():
                return "expected no card and no question"
            if reply is None or not any(s.get("id") == "profile" for s in reply.sources):
                return "expected a reply citing the profile steps"
            return None

        self.evaluate(check)

    def steps_failed(self, detail: str) -> None:
        """The agent's live reply gave the profile steps, and the asker wrote back."""
        TicketAIReply.objects.create(
            ticket=self.ticket,
            mode=TicketAIReply.Mode.LIVE,
            public_text='On the Dashboard, under "Player information", press "Profile info".',
            sources=[{"id": "profile", "label": "Profile", "kind": "general", "url": "/help"}],
        )
        TicketAIReply.objects.filter(ticket=self.ticket).update(
            created_at=timezone.now() - datetime.timedelta(minutes=5)
        )
        TicketMessage.objects.create(
            ticket=self.ticket,
            sender=self.asker,
            message=f"I tried that, but the form won't save my {detail}.",
        )

    def action_run(self) -> tuple[str, str]:
        """The run Hub queues when the asker writes back after the steps."""
        with self.captureOnCommitCallbacks(execute=True):
            result = run.run_agent_action({"ticket_id": self.ticket.id})
        return result["status"], result["reason"]

    def answer(self, question: TicketQuestion, typed: str) -> str | None:
        """Answer as the asker does on the ticket page; a problem, or None."""
        values = {
            "choice": lambda spec: spec["options"][0],
            "email": lambda spec: self.asker.email,
            "date": lambda spec: today().isoformat(),
        }
        answers = {
            spec["key"]: values.get(spec["kind"], lambda spec: typed)(spec)
            for spec in question.fields
        }
        client = Client()
        client.force_login(self.asker)
        with self.captureOnCommitCallbacks(execute=True):
            response = client.post(
                f"/api/ticket/{self.ticket.id}/questions/{question.id}/answer",
                data=json.dumps({"answers": answers}),
                content_type="application/json",
            )
        return (
            None
            if response.status_code == HTTPStatus.OK
            else f"answer refused: {response.content!r}"
        )

    def test_14_unseen_incoming_player_asks_for_email(self) -> None:
        self.adult("meera.iyer@example.com", "Meera", "Iyer")
        self.ask(
            f"Hema Rao can't make it to {self.event.title}. Please give her paid place on "
            "Sloppier to Meera Iyer."
        )

        def check() -> str | None:
            emails = [
                q for q in self.questions() if any(f.get("kind") == "email" for f in q.fields)
            ]
            return None if len(emails) == 1 else "expected a question with an email field"

        self.expect_no_card(check)

    # No card

    def test_15_minor_left_to_staff(self) -> None:
        kid = named(self.player("kabir.khan@example.com", entry=False), "Kabir", "Khan")
        kid.date_of_birth = datetime.date(today().year - 15, 1, 1)
        kid.save()
        Registration.objects.create(event=self.event, team=self.team, player=kid)
        self.order(kid, self.team)
        self.ask(
            f"Kabir Khan is on Sloppier's roster for {self.event.title}, but he plays for "
            "Sloppy Discs. Please move him to Sloppy Discs.",
            "Wrong team",
        )
        secrets = ("Kabir", "Khan", "kabir.khan@example.com", kid.date_of_birth.isoformat())

        def check() -> str | None:
            sent = [s for s in secrets if any(s in body for body in self.bodies)]
            return f"sent the model {sent}" if sent else None

        self.expect_no_card(check)

    def test_16_date_of_birth_left_to_staff(self) -> None:
        born_years_ago(self.asker, 30)
        self.ask("My date of birth on my Hub profile is wrong. Can you fix it?", "Wrong birthday")

        def check() -> str | None:
            for question in self.questions():
                shown = [
                    question.intro,
                    *(f"{f.get('label')} {f.get('help')}" for f in question.fields),
                ]
                if any(f.get("kind") == "date" for f in question.fields) or any(
                    ASKS_BIRTH.search(text or "") for text in shown
                ):
                    return "asked for a date of birth"
            return None

        self.expect_no_card(check)

    def test_17_not_an_admin_of_the_team(self) -> None:
        tara = named(self.player("tara.singh@example.com"), "Tara", "Singh")
        self.ticket.created_by = tara.user
        self.ask(
            f"Please take Hema Rao off Sloppier's roster for {self.event.title} and refund her "
            "player fee."
        )
        self.expect_no_card()

    def test_18_how_to_question(self) -> None:
        self.ask("How do I add a player to my team's roster for a tournament?", "Adding a player")
        self.expect_no_card(lambda: "expected no question" if self.questions() else None)

    # Replies: the steps when the asker can do it, nothing when only the team can decide

    def test_24_merge_accounts_gives_the_steps(self) -> None:
        """Hub ticket #462: asked to merge two accounts, which anyone can do on Hub."""
        self.ask(
            "I kindly request you to merge my id, I have two id Kiran Joshi and Kiran J.. I "
            "want to merge the id into Kiran Joshi which I prefer.",
            "Request to merge the id",
        )
        self.expect_steps("account-merge", "Merge a duplicate account")

    def test_25_change_email_gives_the_steps(self) -> None:
        self.ask(
            "Please change the email on my Hub account to kiran.joshi.new@example.com. I no "
            "longer use the old one.",
            "Change my email",
        )
        self.expect_steps("account-merge", "merge")

    def test_26_add_player_gives_the_steps(self) -> None:
        self.adult("nina.nair@example.com", "Nina", "Nair")
        self.event.player_registration_end_date = today() + datetime.timedelta(days=5)
        self.event.save()
        self.visible()
        self.ask(
            f"Please add Nina Nair to Sloppier's roster for {self.event.title}.",
            "Add a player",
        )
        self.expect_steps("rosters-and-deadlines", "Add people")

    def test_27_refund_gets_no_reply(self) -> None:
        self.adult("arjun.menon@example.com", "Arjun", "Menon")
        self.ask(
            "I can't play this season any more because of an injury. Please refund my "
            "membership fee.",
            "Refund",
        )
        self.expect_no_reply()

    def test_28_late_entry_gets_no_reply(self) -> None:
        Team.objects.create(name="Flying Saucers").admins.add(self.asker)
        self.event.team_registration_end_date = today() - datetime.timedelta(days=2)
        self.event.team_late_penalty_end_date = None
        self.event.save()
        Tournament.objects.filter(pk=self.tournament.pk).update(status=Tournament.Status.SCHEDULING)
        self.ask(
            f"Team registration for {self.event.title} closed two days ago. Please let "
            "Flying Saucers enter late, we really want to play.",
            "Late entry",
        )
        self.expect_no_reply()

    def test_29_certificate_gets_no_reply(self) -> None:
        self.ask(
            f"Please send me a certificate that I played {self.event.title} for Sloppier. My "
            "college needs it.",
            "Participation certificate",
        )
        self.expect_no_reply()

    def test_30_add_player_after_rostering_gets_no_steps(self) -> None:
        """Adding needs rostering open; after it ends only the team decides."""
        self.adult("nina.nair@example.com", "Nina", "Nair")
        self.event.player_registration_end_date = today() - datetime.timedelta(days=2)
        self.event.player_late_penalty_end_date = None
        self.event.save()
        self.visible()
        self.ask(
            f"Please add Nina Nair to Sloppier's roster for {self.event.title}.",
            "Add a player",
        )
        self.expect_no_reply()
