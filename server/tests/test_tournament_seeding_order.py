"""A director's seeding order survives teams being added or removed."""

from typing import Any

from server.core.models import Team
from server.tests.base import ApiBaseTestCase, create_event
from server.tournament.models import Tournament
from server.tournament.utils import build_pool, update_tournament_seeding


class SeedingOrderTests(ApiBaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)
        self.tournament = Tournament.objects.create(event=create_event("Nationals"))
        self.teams = {name: Team.objects.create(name=name) for name in "ABCDEF"}

    def add(self, *names: str) -> None:
        self.tournament.teams.add(*(self.teams[name] for name in names))
        self.tournament.refresh_from_db()

    def order(self) -> list[str]:
        self.tournament.refresh_from_db()
        by_id = {team.id: name for name, team in self.teams.items()}
        seeding = self.tournament.initial_seeding
        return [by_id[int(seeding[key])] for key in sorted(seeding, key=int)]

    def set_order(self, *names: str) -> Any:
        return self.client.put(
            f"/api/tournament/update/{self.tournament.id}",
            {"seeding": {i + 1: self.teams[name].id for i, name in enumerate(names)}},
            content_type="application/json",
        )

    def test_adding_a_team_keeps_a_seeded_order(self) -> None:
        self.add("A", "B", "C")
        self.assertEqual(self.set_order("C", "A", "B").status_code, 200)
        self.add("D")
        self.assertEqual(self.order(), ["C", "A", "B", "D"])

    def test_removing_a_team_moves_later_seeds_up(self) -> None:
        self.add("A", "B", "C", "D")
        self.assertEqual(self.set_order("C", "A", "B", "D").status_code, 200)
        self.tournament.teams.remove(self.teams["A"])
        self.assertEqual(self.order(), ["C", "B", "D"])
        self.assertEqual(self.tournament.current_seeding, self.tournament.initial_seeding)

    def test_adding_a_team_keeps_an_unseeded_order(self) -> None:
        self.tournament.seeded = False
        self.tournament.save()
        self.add("A", "B", "C")
        ok, _ = update_tournament_seeding(
            self.tournament,
            {i + 1: self.teams[name].id for i, name in enumerate("BAC")},
            drawn=True,
        )
        self.assertTrue(ok)
        self.add("D")
        self.assertEqual(self.order(), ["B", "A", "C", "D"])

    def test_a_new_unseeded_tournament_still_draws(self) -> None:
        self.tournament.seeded = False
        self.tournament.save()
        self.add(*"ABCDEF")
        self.assertEqual(sorted(self.order()), list("ABCDEF"))

    def test_removing_a_team_a_pool_holds_is_still_guarded(self) -> None:
        self.add("A", "B", "C", "D")
        build_pool(self.tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4])
        self.tournament.teams.remove(self.teams["B"])
        response = self.client.post(f"/api/tournament/start/{self.tournament.id}")
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn("no longer", response.json()["message"])
