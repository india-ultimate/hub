"""Hot request paths bump precise scopes and never the epoch.

The epoch flushes every cached page, so a write on a path a live tournament
or a registration takes every day must reach a hook, or `net.covered`.
"""

import datetime
import json
from collections.abc import Callable
from functools import partial
from typing import Any
from unittest import mock

from django.core.cache import cache
from django.test import override_settings

from server.cache import store
from server.core.models import Player, Team, UCPerson, User
from server.registration.models import RosterEntry
from server.series.models import Role
from server.tests.base import create_pool, fake_id, fake_order, start_tournament
from server.tests.test_cache_store import LOCMEM, CacheTestCase
from server.tests.test_registration_api import ApiCase
from server.tests.test_subscription_model import make_player
from server.tournament.models import (
    Event,
    Match,
    MatchEvent,
    MatchStats,
    Registration,
    Tournament,
    TournamentField,
    UCRegistration,
)
from server.transaction.models import RazorpayTransaction
from server.utils import today

SCORE = {"team_1_score": 7, "team_2_score": 3}
SPIRIT = {"rules": 2, "fouls": 2, "fair": 2, "positive": 2, "communication": 2}


class FlowMixin:
    """Runs a flow and says which epoch bumps and which scope bumps it made."""

    client: Any

    def run_flow(self, flow: Callable[[], Any]) -> tuple[list[str], set[str]]:
        epochs: list[str] = []
        scopes: set[str] = set()
        real_epoch, real_bump = store.bump_epoch, store.bump

        def epoch(table: str) -> None:
            epochs.append(table)
            real_epoch(table)

        def bump(scope: str) -> None:
            scopes.add(scope)
            real_bump(scope)

        CacheTestCase.commit()  # An earlier write's marker would hide this flow's.
        with (
            mock.patch.object(store, "bump_epoch", epoch),
            mock.patch.object(store, "bump", bump),
            self.captureOnCommitCallbacks(execute=True),  # type: ignore[attr-defined]
        ):
            flow()
        return epochs, scopes

    def assert_precise(self, flow: Callable[[], Any], *scopes: str) -> None:
        epochs, bumped = self.run_flow(flow)
        self.assertEqual([], epochs)  # type: ignore[attr-defined]
        self.assertLessEqual(set(scopes), bumped)  # type: ignore[attr-defined]

    def send(self, method: str, url: str, data: Any = None, status: int = 200) -> Any:
        r = getattr(self.client, method)(url, data or {}, content_type="application/json")
        self.assertEqual(status, r.status_code, r.content)  # type: ignore[attr-defined]
        return r


class LiveCase(FlowMixin, CacheTestCase):
    """A live pool tournament, a director and the two teams' admins."""

    def setUp(self) -> None:
        super().setUp()
        self.match.delete()
        for stage in (
            self.pool,
            self.cross_pool,
            self.bracket,
            self.position_pool,
            self.swiss_round,
        ):
            stage.delete()
        stage = create_pool("P", self.tournament, [1, 2, 3, 4])
        start_tournament(self.tournament)
        self.tid = str(self.tournament.id)
        self.matches = list(Match.objects.filter(pool=stage, team_1=self.team_1).order_by("id"))
        self.live = self.matches[0]
        self.rival = User.objects.create(username="rival@x.com", email="rival@x.com")
        person = UCPerson.objects.create(email="rival@x.com", slug="rival")
        self.rival_player = Player.objects.create(
            user=self.rival, date_of_birth="1990-01-01", ultimate_central_id=person.id
        )
        UCRegistration.objects.create(
            event=self.event, team=self.team_2, person=person, roles=["admin"]
        )
        self.settle()

    def settle(self) -> None:
        CacheTestCase.commit()

    def as_director(self) -> None:
        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)

    def as_volunteer(self) -> None:
        self.tournament.volunteers.add(self.user)
        self.client.force_login(self.user)


class TestScores(LiveCase):
    def test_a_director_posting_a_score(self) -> None:
        self.as_director()
        self.assert_precise(
            lambda: self.send("post", f"/api/match/{self.live.id}/score", SCORE), self.tid
        )

    def test_a_team_submitting_then_the_rival_agreeing(self) -> None:
        url = f"/api/match/{self.live.id}/submit-score"
        self.client.force_login(self.user)
        self.assert_precise(lambda: self.send("post", url, SCORE), self.tid)
        self.client.force_login(self.rival)
        self.assert_precise(lambda: self.send("post", url, SCORE), self.tid)
        self.live.refresh_from_db()
        self.assertEqual(Match.Status.COMPLETED, self.live.status)

    def test_a_team_submitting_a_different_score(self) -> None:
        url = f"/api/match/{self.live.id}/submit-score"
        self.client.force_login(self.user)
        self.send("post", url, SCORE)
        self.client.force_login(self.rival)
        self.assert_precise(
            lambda: self.send("post", url, {"team_1_score": 1, "team_2_score": 9}), self.tid
        )
        self.live.refresh_from_db()
        self.assertNotEqual(Match.Status.COMPLETED, self.live.status)

    def test_spirit_scores_submitted_by_both_teams(self) -> None:
        self.as_director()
        self.send("post", f"/api/match/{self.live.id}/score", SCORE)
        url = f"/api/match/{self.live.id}/submit-spirit-score"
        nominee = str(self.rival_player.ultimate_central_id)
        nominated = {**SPIRIT, "mvp_id": nominee, "msp_id": nominee}
        self.client.force_login(self.user)
        self.assert_precise(
            lambda: self.send(
                "post",
                url,
                {"opponent": nominated, "self": SPIRIT, "team_id": self.team_1.id},
            ),
            self.tid,
        )
        self.client.force_login(self.rival)
        self.assert_precise(
            lambda: self.send(
                "post", url, {"opponent": SPIRIT, "self": SPIRIT, "team_id": self.team_2.id}
            ),
            self.tid,
        )

    def test_a_director_replacing_spirit_scores_and_moving_a_match(self) -> None:
        self.as_director()
        match = self.matches[1]
        url = f"/api/match/{match.id}/update"
        field = TournamentField.objects.create(tournament=self.tournament, name="Z")
        self.settle()
        body = {"spirit_score_team_1": SPIRIT, "self_spirit_score_team_2": SPIRIT}
        self.assert_precise(lambda: self.send("post", url, body), self.tid)
        self.assert_precise(lambda: self.send("post", url, body), self.tid)
        moved = {"time": "2030-01-01T10:00:00", "field_id": field.id, "duration_mins": 70}
        self.assert_precise(lambda: self.send("post", url, moved), self.tid)

    def test_a_director_changing_fields(self) -> None:
        self.as_director()
        made: dict[str, Any] = {}

        def create() -> None:
            body = {"name": "New", "is_broadcasted": False}
            made["id"] = self.send("post", f"/api/tournament/{self.tid}/field", body).json()["id"]

        self.assert_precise(create, self.tid)
        url = f"/api/tournament/field/{made['id']}"
        rename = {"name": "Renamed", "tournament_id": self.tournament.id}
        self.assert_precise(lambda: self.send("put", url, rename), self.tid)
        self.assert_precise(lambda: self.send("delete", url), self.tid)

    def test_a_director_deleting_a_match(self) -> None:
        self.as_director()
        match = self.matches[2]
        stats = MatchStats.objects.create(
            match=match,
            tournament=self.tournament,
            initial_possession=self.team_1,
            current_possession=self.team_1,
        )
        scored = MatchEvent.objects.create(
            stats=stats, team=self.team_1, type=MatchEvent.EventType.SCORE, scored_by=self.player
        )
        scored.players.add(self.player)
        self.settle()
        self.assert_precise(lambda: self.send("delete", f"/api/match/{match.id}"), self.tid)


class TestLiveStats(LiveCase):
    def setUp(self) -> None:
        super().setUp()
        MatchStats.objects.filter(match=self.live).delete()
        self.as_volunteer()
        self.stats = f"/api/match/{self.live.id}/stats"
        self.pid = self.player.id
        self.settle()

    def stat_event(self, kind: str, **body: Any) -> Any:
        return self.send(
            "post", f"{self.stats}/event", {"type": kind, "team_id": self.team_1.id, **body}
        )

    def test_a_volunteer_keeping_stats_for_a_match(self) -> None:
        start = {"initial_possession_team_id": self.team_1.id, "initial_ratio": "MALE"}
        self.assert_precise(lambda: self.send("post", self.stats, start), self.tid)
        scored = {"scored_by_id": self.pid, "assisted_by_id": self.pid}
        self.assert_precise(lambda: self.stat_event(MatchEvent.EventType.SCORE, **scored), self.tid)
        block = {"block_by_id": self.pid}
        self.assert_precise(lambda: self.stat_event(MatchEvent.EventType.BLOCK, **block), self.tid)
        for action in ("switch-offense", "event/undo", "event/undo", "half-time", "full-time"):
            self.assert_precise(partial(self.send, "post", f"{self.stats}/{action}"), self.tid)

    def test_starting_stats_already_kept_shows_those_stats(self) -> None:
        first = {"initial_possession_team_id": self.team_1.id, "initial_ratio": "MALE"}
        self.send("post", self.stats, first)

        again = self.send(
            "post", self.stats, {**first, "initial_possession_team_id": self.team_2.id}
        )

        self.assertEqual(self.team_1.id, again.json()["initial_possession"]["id"])
        self.assertEqual(1, MatchStats.objects.filter(match=self.live).count())


class FreeEventCase(FlowMixin, CacheTestCase):
    """An open tournament that costs nothing to enter, and a team its admin runs."""

    def setUp(self) -> None:
        super().setUp()
        day = today()
        self.open_event = Event.objects.create(
            title="Open event",
            start_date=day + datetime.timedelta(days=20),
            end_date=day + datetime.timedelta(days=22),
            team_registration_start_date=day - datetime.timedelta(days=1),
            team_registration_end_date=day + datetime.timedelta(days=10),
            player_registration_start_date=day - datetime.timedelta(days=1),
            player_registration_end_date=day + datetime.timedelta(days=10),
        )
        self.open_tournament = Tournament.objects.create(event=self.open_event)
        self.team = Team.objects.create(name="Payers")
        self.team.admins.add(self.user)
        self.tid = str(self.open_tournament.id)
        self.client.force_login(self.user)
        CacheTestCase.commit()


class TestTeamRegistration(FreeEventCase):
    def test_a_team_registering_and_leaving(self) -> None:
        url = f"/api/tournament/{self.tid}/%s-team"
        body = {"team_id": self.team.id}
        self.assert_precise(lambda: self.send("put", url % "register", body), self.tid)
        self.assert_precise(lambda: self.send("put", url % "deregister", body), self.tid)


class TestPayments(FreeEventCase):
    def order(self, data: dict[str, Any], amount: int) -> str:
        with mock.patch(
            "server.transaction.client.razorpay.create_order", return_value=fake_order(amount)
        ):
            r = self.send("post", "/api/transactions/razorpay", data)
        return str(r.json()["order_id"])

    def pay(self, order_id: str) -> None:
        payment = {
            "razorpay_order_id": order_id,
            "razorpay_payment_id": f"pay_{fake_id(16)}",
            "razorpay_signature": fake_id(64),
        }
        with mock.patch("server.transaction.client.razorpay.verify_payment", return_value=True):
            self.send("post", "/api/transactions/razorpay/callback", payment)

    def test_a_paid_team_fee_registers_the_team(self) -> None:
        Event.objects.filter(pk=self.open_event.pk).update(team_fee=500000)
        order = self.order({"team_id": self.team.id, "event_id": self.open_event.id}, 500000)
        self.assert_precise(lambda: self.pay(order), self.tid)
        self.assertIn(self.team, self.open_tournament.teams.all())

    def test_paid_player_fees_roster_the_players(self) -> None:
        Event.objects.filter(pk=self.open_event.pk).update(player_fee=100000)
        self.open_tournament.teams.add(self.team)
        friend = make_player("friend@example.com")
        data = {
            "team_id": self.team.id,
            "event_id": self.open_event.id,
            "player_ids": [self.player.id, friend.id],
        }
        order = self.order(data, 200000)
        self.assert_precise(lambda: self.pay(order), self.tid, f"p{friend.id}")
        self.assertEqual(2, Registration.objects.filter(event=self.open_event).count())
        self.assertEqual(
            "completed", RazorpayTransaction.objects.get(order_id=order).status.lower()
        )


@override_settings(CACHES=LOCMEM)
class TestRoster(FlowMixin, ApiCase):
    def setUp(self) -> None:
        super().setUp()
        store.reset()
        cache.clear()
        Event.objects.filter(pk=self.event.pk).update(player_fee=0)
        self.tid = str(self.event.tournament.id)
        self.web.force_login(self.admin)
        self.client = self.web
        CacheTestCase.commit()

    def test_adding_and_removing_a_player_on_a_free_tournament(self) -> None:
        p = self.player("a@x.com", entry=False)
        self.assert_precise(
            lambda: self.send("post", f"{self.base}/roster", {"player_id": p.id}, 201),
            self.tid,
            f"p{p.id}",
        )
        self.assert_precise(
            lambda: self.client.delete(f"{self.base}/roster/{p.id}"), self.tid, f"p{p.id}"
        )
        self.assertFalse(Registration.objects.filter(player=p).exists())

    def test_a_roster_role_change(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(player_fee=1000)
        p = self.player("a@x.com", on_series=False)
        body = {"role": Role.COACH}
        epochs, _ = self.run_flow(lambda: self.send("put", f"{self.base}/roster/{p.id}/role", body))
        self.assertEqual([], epochs)
        self.assertTrue(RosterEntry.objects.filter(player=p).exists())


class TestProfiles(FlowMixin, CacheTestCase):
    def test_a_player_editing_their_profile(self) -> None:
        self.client.force_login(self.user)
        profile = {
            "player_id": self.player.id,
            "phone": "+1234567890",
            "date_of_birth": "1990-01-01",
            "gender": "F",
            "match_up": "F",
            "city": "Bangalore",
            "first_name": "Nora",
            "last_name": "Quinn",
        }
        self.assert_precise(
            lambda: self.send("put", "/api/registration", profile), f"p{self.player.id}"
        )

    def test_a_team_admin_editing_the_team(self) -> None:
        self.team_1.admins.add(self.user)
        self.client.force_login(self.user)
        epochs, scopes = self.run_flow(
            lambda: self.send(
                "put", "/api/teams/edit-name", {"id": str(self.team_1.id), "name": "Renamed"}
            )
        )
        self.assertEqual(["server_team"], epochs)  # The new slug may name an unlinked page.
        self.assertIn(str(self.tournament.id), scopes)
        details = {"team_details": json.dumps({"id": str(self.team_1.id), "city": "Pune"})}
        epochs, scopes = self.run_flow(lambda: self.client.post("/api/teams/edit", details))
        self.assertEqual([], epochs)
        self.assertIn(str(self.tournament.id), scopes)
