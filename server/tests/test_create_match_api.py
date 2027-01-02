"""Adding one match by hand from the classic tournament manager."""

from __future__ import annotations

from typing import Any

from server.tests.base import ApiBaseTestCase
from server.tests.test_seed_source import make
from server.tournament import utils
from server.tournament.models import (
    Bracket,
    CrossPool,
    Match,
    Pool,
    PositionPool,
    SwissRound,
    TournamentField,
)


class CreateMatchApiTests(ApiBaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)
        self.tournament = make(8)
        self.field = TournamentField.objects.create(tournament=self.tournament, name="Field 1")
        self.pool = utils.build_pool(
            self.tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4]
        )

    def _post(self, **body: Any) -> Any:
        payload = {
            "stage": "pool",
            "stage_id": self.pool.id,
            "seq_num": 2,
            "time": "2027-01-08T09:00",
            "field_id": self.field.id,
            "seed_1": 3,
            "seed_2": 1,
            **body,
        }
        return self.client.post(
            f"/api/tournament/match/{self.tournament.id}", payload, content_type="application/json"
        )

    def test_a_pool_match_is_added(self) -> None:
        response = self._post()

        self.assertEqual(response.status_code, 200, response.content)
        match = Match.objects.get(id=response.json()["id"])
        self.assertEqual((match.pool_id, match.name), (self.pool.id, "A1 v A3"))

    def test_a_stage_from_another_tournament_is_refused(self) -> None:
        other = make(8)
        stages: dict[str, Pool | Bracket | SwissRound | CrossPool | PositionPool] = {
            "pool": utils.build_pool(other, name="Z", sequence_number=1, seeding=[1, 2, 3, 4]),
            # The prod case: tournament 58's games landed in tournament 57's cross pool.
            "cross_pool": CrossPool.objects.create(tournament=other),
            "position_pool": utils.build_position_pool(
                other, name="P", sequence_number=4, seeding=[1, 2, 3, 4]
            ),
            "bracket": utils.build_bracket(other, name="1-4", sequence_number=2),
            "swiss_round": utils.build_swiss_round(
                other, name="S", sequence_number=3, seeding=[5, 6, 7, 8], num_rounds=2
            ),
        }
        before = Match.objects.count()

        for hour, (stage, theirs) in enumerate(stages.items(), start=10):
            with self.subTest(stage):
                time = f"2027-01-08T{hour}:00"
                response = self._post(stage=stage, stage_id=theirs.id, time=time)
                self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(Match.objects.count(), before)

    def test_a_slot_already_taken_is_a_plain_400(self) -> None:
        self.assertEqual(self._post().status_code, 200)

        response = self._post(seed_1=2, seed_2=4)

        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn("already has a game", response.json()["message"])

    def test_seeds_and_round_start_at_one(self) -> None:
        for body in ({"seed_1": -1}, {"seed_2": 0}, {"seq_num": -3}):
            with self.subTest(body):
                response = self._post(**body)
                self.assertEqual(response.status_code, 400, response.content)
                self.assertIn("start at 1", response.json()["message"])

    def test_an_unknown_stage_is_refused(self) -> None:
        before = Match.objects.count()

        response = self._post(stage="foo")

        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(Match.objects.count(), before)
