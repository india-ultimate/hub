"""Ops give a paid place to another player, on the same registration."""

import datetime
from typing import Any

from django.contrib.auth.models import Permission
from django.core import mail
from django.test import override_settings

from server.core.models import Player, Team, User
from server.registration.models import RosterEntry, RosterSwap
from server.registration.swap import blocked, swap_check, swap_player
from server.series.models import Role, SeriesRegistration
from server.tests.base import not_none
from server.tests.test_registration_state import StateTestCase
from server.tests.test_team_merge import STATIC
from server.tournament.models import Registration
from server.utils import today


class OpsSwapCase(StateTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.ops = User.objects.create_user("ops@x.com", "ops@x.com", "pw", is_staff=True)
        # Rostering has closed: the case Ops are asked to handle.
        self.event.player_registration_start_date = today() - datetime.timedelta(days=10)
        self.event.player_registration_end_date = today() - datetime.timedelta(days=2)
        self.event.player_late_penalty_end_date = None
        self.event.save()

    def paid(self, email: str, **kwargs: object) -> Registration:
        p = self.player(email, entry=False)
        return Registration.objects.create(event=self.event, team=self.team, player=p, **kwargs)


class TestSwapCheck(OpsSwapCase):
    def test_after_the_deadline_is_allowed(self) -> None:
        reg, new = self.paid("o@x.com"), self.player("n@x.com", entry=False)
        self.assertIsNone(swap_check(reg, new, self.ops))

    def test_a_player_cannot_take_a_non_players_cheaper_place(self) -> None:
        self.event.non_player_fee = 30000
        self.event.save()
        reg, new = self.paid("o@x.com", is_playing=False), self.player("n@x.com", entry=False)
        self.assertEqual("limit.swap_fee", not_none(swap_check(reg, new, self.ops)).code)

    def test_no_membership_is_a_reason(self) -> None:
        reg, new = self.paid("o@x.com"), self.player("n@x.com", entry=False, tier=None)
        reason = swap_check(reg, new, self.ops)
        self.assertIsNotNone(reason)


class TestBlocked(OpsSwapCase):
    def test_already_registered_names_the_team_and_row(self) -> None:
        reg = self.paid("o@x.com")
        other = Team.objects.create(name="Away")
        new = self.player("n@x.com", entry=False)
        theirs = Registration.objects.create(event=self.event, team=other, player=new)
        message = not_none(blocked(reg, new))
        self.assertIn("Away", message)
        self.assertIn(str(theirs.pk), message)

    def test_the_same_player_is_blocked(self) -> None:
        reg = self.paid("o@x.com")
        self.assertIsNotNone(blocked(reg, reg.player))

    def test_ultimate_central_rosters_are_blocked(self) -> None:
        self.tournament.use_uc_registrations = True
        self.tournament.save()
        reg, new = self.paid("o@x.com"), self.player("n@x.com", entry=False)
        self.assertIsNotNone(blocked(reg, new))

    def test_a_free_player_is_not_blocked(self) -> None:
        reg, new = self.paid("o@x.com"), self.player("n@x.com", entry=False)
        self.assertIsNone(blocked(reg, new))


class TestSwapPlayer(OpsSwapCase):
    def test_swap_keeps_the_row_and_records_it(self) -> None:
        reg = self.paid("o@x.com")
        old = reg.player
        new = self.player("n@x.com", entry=False)
        with self.captureOnCommitCallbacks(execute=True):
            swap_player(reg, new, self.ops)
        reg.refresh_from_db()
        self.assertEqual(new, reg.player)
        self.assertEqual(1, Registration.objects.filter(event=self.event).count())
        swap = RosterSwap.objects.get()
        self.assertEqual((old, new, self.ops), (swap.out_player, swap.in_player, swap.by))
        self.assertTrue(RosterEntry.objects.filter(event=self.event, player=old).exists())
        self.assertIn(self.team, new.teams.all())
        self.assertEqual(["o@x.com"], mail.outbox[-1].to)

    def test_the_new_players_series_row_backs_the_place(self) -> None:
        reg = self.paid("o@x.com")
        old_row = SeriesRegistration.objects.get(player=reg.player)
        reg.series_registration = old_row
        reg.save()
        new = self.player("n@x.com", entry=False)
        swap_player(reg, new, self.ops)
        reg.refresh_from_db()
        self.assertEqual(SeriesRegistration.objects.get(player=new), reg.series_registration)
        old_row.delete()  # The old player leaving the series must not take the place.
        self.assertTrue(Registration.objects.filter(pk=reg.pk).exists())

    def test_old_link_goes_unless_something_else_holds_it(self) -> None:
        reg = self.paid("o@x.com")
        old: Player = reg.player
        # The series roster still puts them on the team.
        swap_player(reg, self.player("n@x.com", entry=False), self.ops)
        self.assertIn(self.team, old.teams.all())
        SeriesRegistration.objects.filter(player=old).delete()
        self.assertNotIn(self.team, old.teams.all())

    def test_old_link_goes_with_nothing_else(self) -> None:
        old = make_unrostered(self)
        reg = Registration.objects.create(event=self.event, team=self.team, player=old)
        swap_player(reg, self.player("n@x.com", entry=False), self.ops)
        self.assertNotIn(self.team, old.teams.all())


def make_unrostered(case: OpsSwapCase) -> Player:
    return case.player("solo@x.com", entry=False, on_series=False)


@override_settings(STORAGES=STATIC)
class TestRegistrationAdmin(OpsSwapCase):
    def setUp(self) -> None:
        super().setUp()
        self.ops.user_permissions.add(
            *Permission.objects.filter(
                codename__in=["view_registration", "change_registration", "add_registration"]
            )
        )
        self.client.force_login(self.ops)
        self.reg = self.paid("o@x.com")
        self.old = self.reg.player
        self.new = self.player("n@x.com", entry=False)
        self.page = f"/admin/server/registration/{self.reg.pk}/change/"

    def save(self, player: Player, **extra: str) -> Any:
        data = {
            "event": str(self.event.pk),
            "player": str(player.pk),
            "role": self.reg.role,
            "is_playing": "on" if self.reg.is_playing else "",
            "points": "",
            "series_registration": "",
            **extra,
        }
        return self.client.post(self.page, {k: v for k, v in data.items() if v}, follow=True)

    def test_changing_the_player_swaps_the_place(self) -> None:
        with self.captureOnCommitCallbacks(execute=True):
            page = self.save(self.new)
        self.reg.refresh_from_db()
        self.assertEqual(self.new, self.reg.player)
        self.assertEqual(1, RosterSwap.objects.count())
        old_name, new_name = self.old.user.get_full_name(), self.new.user.get_full_name()
        self.assertContains(page, f"Swapped {old_name} for {new_name} on {self.team.name}")
        self.assertEqual(["o@x.com"], mail.outbox[-1].to)

    def test_a_failed_check_shows_and_swap_anyway_saves(self) -> None:
        self.event.non_player_fee = 30000
        self.event.save()
        Registration.objects.filter(pk=self.reg.pk).update(is_playing=False)
        self.reg.refresh_from_db()
        page = self.save(self.new)
        self.assertContains(page, "the player fee is higher")
        self.assertContains(page, "tick Swap anyway")
        self.assertEqual(0, RosterSwap.objects.count())
        self.save(self.new, swap_anyway="on")
        self.reg.refresh_from_db()
        self.assertEqual(self.new, self.reg.player)

    def test_already_registered_cannot_be_overridden(self) -> None:
        other = Team.objects.create(name="Away")
        Registration.objects.create(event=self.event, team=other, player=self.new)
        page = self.save(self.new, swap_anyway="on")
        self.assertContains(page, "Delete that one first")
        self.reg.refresh_from_db()
        self.assertEqual(self.old, self.reg.player)

    def test_other_edits_dont_swap(self) -> None:
        with self.captureOnCommitCallbacks(execute=True):
            self.save(self.old, role=Role.CAPTAIN)
        self.reg.refresh_from_db()
        self.assertEqual(Role.CAPTAIN, self.reg.role)
        self.assertEqual(0, RosterSwap.objects.count())
        self.assertEqual([], mail.outbox)

    def test_the_change_page_explains_the_swap(self) -> None:
        page = self.client.get(self.page)
        self.assertContains(page, "To give this paid place to someone else")
        self.assertContains(page, 'name="swap_anyway"')

    def test_the_add_page_points_to_the_swap(self) -> None:
        page = self.client.get("/admin/server/registration/add/")
        self.assertContains(page, "change the player there")
        self.assertNotContains(page, 'name="swap_anyway"')
