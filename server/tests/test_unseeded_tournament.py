from __future__ import annotations

import json
from collections.abc import Iterable
from http import HTTPStatus
from typing import TYPE_CHECKING
from unittest.mock import patch

from django.test import override_settings

from server.core.models import Team, User
from server.tests.base import ApiBaseTestCase, create_pool
from server.tests.test_subscription_admin import ADMIN_STORAGES
from server.tournament.models import Match, Pool, SwissRound, Tournament

if TYPE_CHECKING:
    from django.test.client import _MonkeyPatchedWSGIResponse as Response


def reverse_order(team_ids: Iterable[int]) -> list[int]:
    return sorted(team_ids, reverse=True)


class TestUnseededTournament(ApiBaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.user.is_staff = True
        self.user.save()
        self.client.force_login(self.user)

    def _put_seeded(self, seeded: bool) -> Response:
        return self.client.put(
            f"/api/tournament/{self.tournament.id}/seeded",
            {"seeded": seeded},
            content_type="application/json",
        )

    def _draw(self) -> Response:
        return self.client.post(f"/api/tournament/{self.tournament.id}/draw")

    def _go_live(self) -> None:
        self.tournament.status = Tournament.Status.LIVE
        self.tournament.save()

    def _unseed_reversed(self) -> None:
        self.assertEqual(self._put_seeded(False).status_code, HTTPStatus.OK)
        with patch("server.tournament.utils.draw_order", reverse_order):
            self.assertEqual(self._draw().status_code, HTTPStatus.OK)
        self.tournament.refresh_from_db()

    def test_default_is_seeded(self) -> None:
        self.assertTrue(self.tournament.seeded)
        response = self.client.get(f"/api/tournament?id={self.tournament.id}")
        self.assertTrue(response.json()["seeded"])

    def test_switch_to_unseeded_keeps_the_order(self) -> None:
        # A director who already set their order must not lose it to a draw.
        self.tournament.refresh_from_db()
        before = dict(self.tournament.initial_seeding)
        self.assertTrue(before)
        with patch("server.tournament.utils.draw_order", reverse_order):
            response = self._put_seeded(False)
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertFalse(response.json()["seeded"])
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.initial_seeding, before)
        self.assertEqual(self.tournament.current_seeding, before)

    def test_switch_to_unseeded_draws_when_there_is_no_order_yet(self) -> None:
        Tournament.objects.filter(pk=self.tournament.pk).update(
            initial_seeding={}, current_seeding={}
        )
        with patch("server.tournament.utils.draw_order", reverse_order):
            self.assertEqual(self._put_seeded(False).status_code, HTTPStatus.OK)
        self.tournament.refresh_from_db()
        expected = {str(i): t for i, t in enumerate(reverse_order(t.id for t in self.teams), 1)}
        self.assertEqual(self.tournament.initial_seeding, expected)
        self.assertEqual(self.tournament.current_seeding, expected)

    def test_switch_to_unseeded_fills_in_teams_the_order_misses(self) -> None:
        # Only the clear() gap in the reseed signal leaves an order short of a team.
        ids = [t.id for t in self.teams]
        partial = {str(i): t for i, t in enumerate(ids[1:], 1)}
        Tournament.objects.filter(pk=self.tournament.pk).update(
            initial_seeding=partial, current_seeding=partial
        )
        with patch("server.tournament.utils.draw_order", reverse_order):
            self.assertEqual(self._put_seeded(False).status_code, HTTPStatus.OK)
        self.tournament.refresh_from_db()
        expected = {str(i): t for i, t in enumerate([*ids[1:], ids[0]], 1)}
        self.assertEqual(self.tournament.initial_seeding, expected)

    def test_switch_to_unseeded_places_a_team_a_doubled_order_hides(self) -> None:
        # The admin form can save a team twice in the order.
        ids = [t.id for t in self.teams]
        doubled = {"1": ids[0], "2": ids[0], **{str(i): t for i, t in enumerate(ids[1:-1], 3)}}
        Tournament.objects.filter(pk=self.tournament.pk).update(
            initial_seeding=doubled, current_seeding=doubled
        )
        self.assertEqual(self._put_seeded(False).status_code, HTTPStatus.OK)
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.initial_seeding, {str(i): t for i, t in enumerate(ids, 1)})

    def test_switch_to_unseeded_draws_over_an_order_it_cannot_read(self) -> None:
        ids = [t.id for t in self.teams]
        for bad in ({"a": ids[0]}, {"1": None}, [ids[0]]):
            self.tournament.seeded = True
            self.tournament.save(update_fields=["seeded"])
            Tournament.objects.filter(pk=self.tournament.pk).update(initial_seeding=bad)
            self.assertEqual(self._put_seeded(False).status_code, HTTPStatus.OK, bad)
            self.tournament.refresh_from_db()
            self.assertEqual(sorted(self.tournament.initial_seeding.values()), sorted(ids), bad)

    def test_switch_to_unseeded_closes_gaps_in_the_seed_numbers(self) -> None:
        ids = [t.id for t in self.teams]
        gappy = {str(i): t for i, t in enumerate(ids[:-1], 1)} | {"20": ids[-1]}
        Tournament.objects.filter(pk=self.tournament.pk).update(
            initial_seeding=gappy, current_seeding=gappy
        )
        self.assertEqual(self._put_seeded(False).status_code, HTTPStatus.OK)
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.initial_seeding, {str(i): t for i, t in enumerate(ids, 1)})

    def test_switch_to_unseeded_brings_stale_pools_up_to_date(self) -> None:
        # Adding a team to a seeded event reseeds it without touching its pools.
        create_pool("A", self.tournament, [1, 2, 3, 4])
        Pool.objects.update(initial_seeding={"1": 0, "2": 0, "3": 0, "4": 0})
        self.tournament.refresh_from_db()
        order = {int(k): v for k, v in self.tournament.initial_seeding.items()}

        self.assertEqual(self._put_seeded(False).status_code, HTTPStatus.OK)

        pool = Pool.objects.get(tournament=self.tournament)
        self.assertEqual(
            {int(k): v for k, v in pool.initial_seeding.items()},
            {s: order[s] for s in (1, 2, 3, 4)},
        )

    def test_redraw_changes_order(self) -> None:
        self._unseed_reversed()
        before = dict(self.tournament.initial_seeding)
        with patch("server.tournament.utils.draw_order", sorted):
            self.assertEqual(self._draw().status_code, HTTPStatus.OK)
        self.tournament.refresh_from_db()
        self.assertNotEqual(self.tournament.initial_seeding, before)

    def test_a_director_can_set_an_unseeded_order(self) -> None:
        self._unseed_reversed()
        order = {str(i): t.id for i, t in enumerate(self.teams, 1)}
        response = self.client.put(
            f"/api/tournament/update/{self.tournament.id}",
            {"seeding": order},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.initial_seeding, order)
        self.assertFalse(self.tournament.seeded)

    def test_switch_refused_when_live(self) -> None:
        self._go_live()
        self.assertEqual(self._put_seeded(False).status_code, 400)
        self.tournament.refresh_from_db()
        self.assertTrue(self.tournament.seeded)

    def test_draw_refused_when_live(self) -> None:
        self._unseed_reversed()
        self._go_live()
        before = dict(self.tournament.initial_seeding)
        self.assertEqual(self._draw().status_code, 400)
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.initial_seeding, before)

    def test_non_manager_forbidden(self) -> None:
        other = User.objects.create(username="other@foo.com", email="other@foo.com")
        self.client.force_login(other)
        self.assertEqual(self._put_seeded(False).status_code, 401)
        self.assertEqual(self._draw().status_code, 401)
        self.tournament.refresh_from_db()
        self.assertTrue(self.tournament.seeded)

    def test_redraw_resyncs_pools_and_swiss_and_lots(self) -> None:
        create_pool("A", self.tournament, [1, 2, 3, 4])
        response = self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {"num_rounds": 3, "seeding": [5, 6, 7, 8], "sequence_number": 1, "name": "S"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        old_lots = dict(SwissRound.objects.get().lots)

        self._unseed_reversed()

        draw = {int(k): v for k, v in self.tournament.initial_seeding.items()}
        pool = Pool.objects.get(tournament=self.tournament)
        self.assertEqual(
            {int(k): v for k, v in pool.initial_seeding.items()}, {s: draw[s] for s in (1, 2, 3, 4)}
        )
        swiss = SwissRound.objects.get()
        self.assertEqual(
            {int(k): v for k, v in swiss.initial_seeding.items()},
            {s: draw[s] for s in (5, 6, 7, 8)},
        )
        self.assertEqual(set(swiss.lots), {str(draw[s]) for s in (5, 6, 7, 8)})
        self.assertNotEqual(set(swiss.lots), set(old_lots))

        self.assertEqual(
            self.client.post(f"/api/tournament/start/{self.tournament.id}").status_code, 200
        )
        r1 = Match.objects.filter(swiss_round=swiss, sequence_number=1)
        self.assertEqual(
            {frozenset((m.team_1_id, m.team_2_id)) for m in r1},
            {frozenset((draw[5], draw[8])), frozenset((draw[6], draw[7]))},
        )

    def test_odd_unseeded_round_one_bye_is_last_drawn_seed(self) -> None:
        self.tournament.teams.remove(self.teams[7])
        self._unseed_reversed()
        response = self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {"num_rounds": 3, "seeding": [1, 2, 3, 4, 5, 6, 7], "sequence_number": 1, "name": "S"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(
            self.client.post(f"/api/tournament/start/{self.tournament.id}").status_code, 200
        )

        draw = {int(k): v for k, v in self.tournament.initial_seeding.items()}
        bye_team = draw[7]
        swiss = SwissRound.objects.get()
        in_r1 = {
            t
            for m in Match.objects.filter(swiss_round=swiss, sequence_number=1)
            for t in (m.team_1_id, m.team_2_id)
        }
        self.assertNotIn(bye_team, in_r1)
        self.assertEqual(len(in_r1), 6)
        bye_stats = swiss.results[str(bye_team)]
        self.assertEqual(
            (bye_stats["wins"], bye_stats["draws"], bye_stats["GF"], bye_stats["GA"]), (0, 1, 0, 0)
        )

    def test_team_added_joins_the_end_of_an_unseeded_order(self) -> None:
        self.tournament.teams.remove(self.teams[7])
        self._unseed_reversed()
        self.tournament.refresh_from_db()
        before = [self.tournament.initial_seeding[str(i)] for i in range(1, 8)]
        self.tournament.teams.add(self.teams[7])
        self.tournament.refresh_from_db()
        expected = {str(i): t for i, t in enumerate([*before, self.teams[7].id], 1)}
        self.assertEqual(self.tournament.initial_seeding, expected)

    def test_team_added_resyncs_stages_and_the_event_can_start(self) -> None:
        self.tournament.teams.remove(self.teams[7])
        self.assertEqual(self._put_seeded(False).status_code, HTTPStatus.OK)
        self.tournament.refresh_from_db()
        create_pool("A", self.tournament, [1, 2, 3])
        response = self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {"num_rounds": 3, "seeding": [4, 5, 6, 7], "sequence_number": 1, "name": "S"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        team_admin = User.objects.create(username="ta@foo.com", email="ta@foo.com")
        self.teams[7].admins.add(team_admin)
        self.client.force_login(team_admin)
        with patch("server.api.is_today_in_between_dates", return_value=True):
            response = self.client.put(
                f"/api/tournament/{self.tournament.id}/register-team",
                {"team_id": self.teams[7].id},
                content_type="application/json",
            )
        self.assertEqual(response.status_code, HTTPStatus.OK, response.content)
        self.client.force_login(self.user)

        self.tournament.refresh_from_db()
        draw = {int(k): v for k, v in self.tournament.initial_seeding.items()}
        self.assertEqual(sorted(draw.values()), sorted(t.id for t in self.teams))
        pool = Pool.objects.get()
        self.assertEqual(
            {int(k): v for k, v in pool.initial_seeding.items()}, {s: draw[s] for s in (1, 2, 3)}
        )
        self.assertEqual(set(pool.results), {str(draw[s]) for s in (1, 2, 3)})
        swiss = SwissRound.objects.get()
        self.assertEqual(
            {int(k): v for k, v in swiss.initial_seeding.items()},
            {s: draw[s] for s in (4, 5, 6, 7)},
        )
        self.assertEqual(set(swiss.lots), {str(draw[s]) for s in (4, 5, 6, 7)})

        self.assertEqual(
            self.client.post(f"/api/tournament/start/{self.tournament.id}").status_code, 200
        )
        match = Match.objects.filter(pool=pool).order_by("id")[0]
        self.assertIn(str(match.team_1_id), pool.results)
        response = self.client.post(
            f"/api/match/{match.id}/score",
            {"team_1_score": 15, "team_2_score": 10},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, HTTPStatus.OK, response.content)
        pool.refresh_from_db()
        self.assertEqual(pool.results[str(match.team_1_id)]["wins"], 1)
        self.assertEqual(pool.results[str(match.team_2_id)]["losses"], 1)

    def _stage_pool_and_swiss(self) -> None:
        create_pool("A", self.tournament, [1, 2, 3])
        response = self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {"num_rounds": 3, "seeding": [4, 5, 6, 7], "sequence_number": 1, "name": "S"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)

    def _assert_stages_follow_the_draw(self, teams: list[Team]) -> None:
        self.tournament.refresh_from_db()
        draw = {int(k): v for k, v in self.tournament.initial_seeding.items()}
        self.assertEqual(sorted(draw.values()), sorted(t.id for t in teams))
        self.assertEqual(len(draw), len(teams))
        pool = Pool.objects.get()
        self.assertEqual(
            {int(k): v for k, v in pool.initial_seeding.items()}, {s: draw[s] for s in (1, 2, 3)}
        )
        self.assertEqual(set(pool.results), {str(draw[s]) for s in (1, 2, 3)})
        swiss = SwissRound.objects.get()
        self.assertEqual(
            {int(k): v for k, v in swiss.initial_seeding.items()},
            {s: draw[s] for s in (4, 5, 6, 7)},
        )
        self.assertEqual(set(swiss.results), {str(draw[s]) for s in (4, 5, 6, 7)})
        self.assertEqual(set(swiss.lots), set(swiss.results))

    def test_adding_a_team_with_the_real_draw_is_a_permutation(self) -> None:
        self.tournament.teams.remove(self.teams[7])
        self.assertEqual(self._put_seeded(False).status_code, HTTPStatus.OK)
        self.tournament.refresh_from_db()
        self._stage_pool_and_swiss()

        self.tournament.teams.add(self.teams[7])

        self._assert_stages_follow_the_draw(self.teams)

    def test_removing_a_team_with_the_real_draw_is_a_permutation(self) -> None:
        self.assertEqual(self._put_seeded(False).status_code, HTTPStatus.OK)
        self.tournament.refresh_from_db()
        self._stage_pool_and_swiss()

        self.tournament.teams.remove(self.teams[7])

        self._assert_stages_follow_the_draw(self.teams[:7])

    def test_team_added_no_redraw_when_live(self) -> None:
        self.tournament.teams.remove(self.teams[7])
        self._unseed_reversed()
        self._go_live()
        with patch("server.tournament.models.draw_order") as draw:
            self.tournament.teams.add(self.teams[7])
        draw.assert_not_called()

    def test_switch_back_to_seeded_keeps_order(self) -> None:
        self._unseed_reversed()
        before = dict(self.tournament.initial_seeding)
        response = self._put_seeded(True)
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.tournament.refresh_from_db()
        self.assertTrue(self.tournament.seeded)
        self.assertEqual(self.tournament.initial_seeding, before)

    def _stage_and_drop_a_team(self) -> None:
        create_pool("A", self.tournament, [1, 2, 3, 4])
        response = self.client.post(
            f"/api/tournament/swiss-round/{self.tournament.id}",
            {"num_rounds": 3, "seeding": [5, 6, 7, 8], "sequence_number": 1, "name": "S"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self._unseed_reversed()
        self.team_admin = User.objects.create(username="ta@foo.com", email="ta@foo.com")
        self.teams[7].admins.add(self.team_admin)
        self.client.force_login(self.team_admin)
        with patch("server.api.is_today_in_between_dates", return_value=True):
            response = self.client.put(
                f"/api/tournament/{self.tournament.id}/deregister-team",
                {"team_id": self.teams[7].id},
                content_type="application/json",
            )
        self.assertEqual(response.status_code, HTTPStatus.OK, response.content)
        self.client.force_login(self.user)
        self.tournament.refresh_from_db()

    def test_dropping_a_team_does_not_crash_and_leaves_a_permutation(self) -> None:
        self._stage_and_drop_a_team()
        self.assertEqual(
            sorted(self.tournament.initial_seeding.values()),
            sorted(t.id for t in self.teams[:7]),
        )
        self.assertEqual(self.tournament.initial_seeding, self.tournament.current_seeding)

    def test_redraw_refused_with_a_clear_message_when_a_stage_uses_a_missing_seed(self) -> None:
        self._stage_and_drop_a_team()
        before = dict(self.tournament.initial_seeding)
        response = self._draw()
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assertEqual(
            response.json()["message"],
            "A pool or Swiss group uses seed 8, but the tournament has 7 teams. "
            "Edit or delete it, then try again.",
        )
        self.tournament.refresh_from_db()
        self.assertEqual(self.tournament.initial_seeding, before)

    def test_start_refused_when_a_stage_uses_a_dropped_team(self) -> None:
        with (
            patch("server.tournament.utils.draw_order", reverse_order),
            patch("server.tournament.models.draw_order", reverse_order),
        ):
            self._stage_and_drop_a_team()
        response = self.client.post(f"/api/tournament/start/{self.tournament.id}")
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assertEqual(
            response.json()["message"],
            "Pool A uses a team that is no longer in the tournament (seed 1). "
            "Edit or delete the pool, then start.",
        )
        self.tournament.refresh_from_db()
        self.assertNotEqual(self.tournament.status, Tournament.Status.LIVE)
        self.assertFalse(Match.objects.filter(team_1__isnull=False).exists())

    def test_manual_update_refused_the_same_way_when_seeded(self) -> None:
        self._stage_and_drop_a_team()
        self.tournament.seeded = True
        self.tournament.save()
        response = self.client.put(
            f"/api/tournament/update/{self.tournament.id}",
            {"seeding": {str(i): t.id for i, t in enumerate(self.teams[:7], 1)}},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assertIn("uses seed 8, but the tournament has 7 teams", response.json()["message"])

    def test_failed_draw_rolls_back_the_switch(self) -> None:
        Tournament.objects.filter(pk=self.tournament.pk).update(initial_seeding={})
        with patch(
            "server.tournament.utils.update_tournament_seeding",
            return_value=(False, {"message": "nope"}),
        ):
            response = self._put_seeded(False)
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assertEqual(response.json()["message"], "nope")
        self.tournament.refresh_from_db()
        self.assertTrue(self.tournament.seeded)


@override_settings(STORAGES=ADMIN_STORAGES)
class TestSeededReadOnlyInAdmin(ApiBaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        staff = User.objects.create_superuser("staff@x.com", "staff@x.com", "pw")
        self.client.force_login(staff)
        self.url = f"/admin/server/tournament/{self.tournament.pk}/change/"

    def test_change_page_shows_seeded_as_text(self) -> None:
        page = self.client.get(self.url).content.decode()
        self.assertFalse('name="seeded"' in page)
        self.assertTrue("Seeding section of the tournament manager" in page)

    def test_posting_the_form_does_not_change_seeded(self) -> None:
        t = self.tournament
        data = {
            "event": t.event_id,
            "status": t.status,
            "teams": [team.id for team in self.teams],
            "initial_seeding": json.dumps(t.initial_seeding),
            "current_seeding": json.dumps(t.current_seeding),
            "spirit_ranking": "[]",
            "use_uc_registrations": "on",
            # An unticked checkbox is left out of the post, which means False.
            "partners-TOTAL_FORMS": 0,
            "partners-INITIAL_FORMS": 0,
        }
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, HTTPStatus.FOUND, response.content[:3000])
        t.refresh_from_db()
        self.assertTrue(t.seeded)
