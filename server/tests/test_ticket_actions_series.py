"""The cards that resend a series roster invitation or take a player off a series roster."""

from unittest import mock

from django.contrib.admin.models import LogEntry
from django.db.models import QuerySet
from django.test import override_settings

from server.core.models import Player, User
from server.series.models import Role, Series, SeriesRegistration, SeriesRosterInvitation
from server.tests.test_registration_state import StateTestCase
from server.tests.test_ticket_actions_framework import grant, shown
from server.tests.utils import sent_emails
from server.ticket.actions.base import ActionInvalid
from server.ticket.actions.runner import ActionRefused, prepare, run_action
from server.ticket.models import Ticket, TicketAction
from server.tournament.models import Registration


@override_settings(EMAIL_SECRET_KEY="test-invite-key")  # noqa: S106
class SeriesCase(StateTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.staff = grant(
            User.objects.create_user("ops@x.com", "ops@x.com", "pw", is_staff=True),
            "change_seriesrosterinvitation",
            "delete_seriesregistration",
        )
        self.ticket = Ticket.objects.create(
            title="Roster", description="Please", created_by=self.admin, is_private=True
        )

    def card(self, kind: str, player: Player) -> TicketAction:
        params = {"series": self.series.id, "team": self.team.id, "player": player.id}
        return prepare(self.ticket, kind, params, source="staff", by=self.staff, asker=None)

    def run_card(self, row: TicketAction) -> TicketAction:
        with self.captureOnCommitCallbacks(execute=True):
            return run_action(row.id, self.staff, {})

    def blocks(self, row: TicketAction) -> list[str]:
        return [c["text"] for c in shown(row, self.staff)["checks"] if c["level"] == "block"]


class TestSeriesInvite(SeriesCase):
    def test_invite_resends_in_admin_name(self) -> None:
        p = self.player("p@x.com", on_series=False, entry=False)
        old = SeriesRosterInvitation.objects.create(
            series=self.series, from_user=self.admin, to_player=p, team=self.team, role=Role.COACH
        )
        row = self.card("series_invite", p)
        checks = shown(row, self.staff)["checks"]
        self.assertIn("Sent in the name of", " ".join(c["text"] for c in checks))
        self.assertEqual("done", self.run_card(row).status)
        old.refresh_from_db()
        self.assertEqual(SeriesRosterInvitation.Status.REVOKED, old.status)
        new = SeriesRosterInvitation.objects.exclude(pk=old.pk).get()
        self.assertEqual((Role.COACH, self.admin), (new.role, new.from_user))
        (email,) = [m for m in sent_emails() if m.to == ["p@x.com"]]
        self.assertIn(self.admin.username, email.body)
        self.assertNotIn(self.staff.username, email.body)

    def test_invite_blocked_when_not_eligible(self) -> None:
        p = self.player("p@x.com", entry=False)  # already on this team's roster
        self.assertEqual(
            [f"{p.user.get_full_name()} is already on Home's roster."],
            self.blocks(self.card("series_invite", p)),
        )
        self.series.series_roster_max_players = 1
        self.series.save()
        q = self.player("q@x.com", on_series=False, entry=False)
        self.assertIn("roster is full", self.blocks(self.card("series_invite", q))[0])

    def test_invite_asker_must_admin_the_team(self) -> None:
        p = self.player("p@x.com", on_series=False, entry=False)
        outsider = User.objects.create_user("o@x.com", "o@x.com", "pw")
        params = {"series": self.series.id, "team": self.team.id, "player": p.id}
        with self.assertRaises(ActionInvalid):
            prepare(
                self.ticket, "series_invite", params, source="staff", by=self.staff, asker=outsider
            )

    def how(self, p: Player) -> str:
        return (
            f'Open {self.series.name} and press "Roster" next to Home. If '
            f'{p.user.get_full_name()}\'s invitation is still pending, press "Revoke" on it, '
            'then use "Invite a player" to invite them again.'
        )

    def test_agent_sends_an_admin_to_reinvite(self) -> None:
        p = self.player("p@x.com", on_series=False, entry=False)
        SeriesRosterInvitation.objects.create(
            series=self.series, from_user=self.admin, to_player=p, team=self.team
        )
        params = {"series": self.series.id, "team": self.team.id, "player": p.id}
        with self.assertRaises(ActionInvalid) as refused:
            prepare(self.ticket, "series_invite", params, source="ai", by=None, asker=self.admin)
        text = str(refused.exception)
        self.assertIn(f"The asker can do this themselves: {self.how(p)}", text)
        self.assertIn("#rosters-and-deadlines", text)
        checks = shown(self.card("series_invite", p), self.staff)["checks"]
        warn = {
            "level": "warn",
            "text": f"They can do this themselves: {self.how(p)}",
            "staff_only": True,
        }
        self.assertIn(warn, checks)
        self.assertNotIn("themselves", str(shown(self.card("series_invite", p), self.admin)))

    def test_no_reinvite_warning_when_hub_would_refuse(self) -> None:
        self.series.series_roster_max_players = 1
        self.series.save()
        self.player("r@x.com", entry=False)  # fills the roster
        q = self.player("q@x.com", on_series=False, entry=False)
        self.assertNotIn("themselves", str(shown(self.card("series_invite", q), self.staff)))
        # Nor for an asker who isn't the team's admin
        p = self.player("p@x.com", on_series=False, entry=False)
        Ticket.objects.filter(pk=self.ticket.pk).update(created_by=p.user)
        self.ticket.refresh_from_db()
        self.assertNotIn("themselves", str(shown(self.card("series_invite", p), self.staff)))

    def test_stale_invite_already_accepted(self) -> None:
        p = self.player("p@x.com", on_series=False, entry=False)
        row = self.card("series_invite", p)
        self.assertEqual([], self.blocks(row))
        SeriesRegistration.objects.create(series=self.series, team=self.team, player=p)
        self.assertEqual(1, len(self.blocks(row)))
        with self.assertRaises(ActionRefused):
            self.run_card(row)
        self.assertFalse(SeriesRosterInvitation.objects.exists())

    def sender(self, p: Player) -> User:
        self.run_card(self.card("series_invite", p))
        new = SeriesRosterInvitation.objects.get(status=SeriesRosterInvitation.Status.PENDING)
        return new.from_user

    def test_sender_is_who_sent_the_last_invitation_while_still_an_admin(self) -> None:
        second = User.objects.create_user("second@x.com", "second@x.com", "pw")
        self.team.admins.add(second)
        p = self.player("p@x.com", on_series=False, entry=False)
        SeriesRosterInvitation.objects.create(
            series=self.series, from_user=second, to_player=p, team=self.team
        )
        self.assertEqual(second, self.sender(p))

    def test_sender_is_the_asker_once_the_last_sender_is_no_admin(self) -> None:
        gone = User.objects.create_user("gone@x.com", "gone@x.com", "pw")
        p = self.player("p@x.com", on_series=False, entry=False)
        SeriesRosterInvitation.objects.create(
            series=self.series, from_user=gone, to_player=p, team=self.team
        )
        self.assertEqual(self.admin, self.sender(p))

    def test_never_sent_in_another_admins_name(self) -> None:
        # The email shows the sender's username, often their email
        second = User.objects.create_user("second@x.com", "second@x.com", "pw")
        self.team.admins.add(second)
        p = self.player("p@x.com", on_series=False, entry=False)
        Ticket.objects.filter(pk=self.ticket.pk).update(created_by=p.user)
        self.ticket.refresh_from_db()
        row = self.card("series_invite", p)
        self.assertEqual(["Ask a team admin to resend it."], self.blocks(row))
        with self.assertRaisesMessage(ActionRefused, "Ask a team admin to resend it."):
            self.run_card(row)
        self.assertFalse(SeriesRosterInvitation.objects.exists())
        self.assertEqual([], [m for m in sent_emails() if m.to == ["p@x.com"]])

    def test_invite_blocks_a_team_with_no_admin(self) -> None:
        p = self.player("p@x.com", on_series=False, entry=False)
        row = self.card("series_invite", p)
        self.team.admins.clear()
        self.assertEqual(["Ask a team admin to resend it."], self.blocks(row))
        with self.assertRaises(ActionRefused):
            self.run_card(row)

    def test_the_creator_does_not_see_who_it_is_sent_as(self) -> None:
        User.objects.filter(pk=self.admin.pk).update(first_name="Ann", last_name="Admin")
        p = self.player("p@x.com", on_series=False, entry=False)
        data = shown(self.card("series_invite", p), self.admin)
        self.assertNotIn("Sent in the name of", str(data["checks"]))

    def test_invite_shows_the_helpers_own_reason(self) -> None:
        p = self.player("p@x.com", on_series=False, entry=False)
        Series.objects.filter(pk=self.series.pk).update(category=Series.Category.SCHOOL)
        self.series.refresh_from_db()
        (text,) = self.blocks(self.card("series_invite", p))
        self.assertEqual("You can only register with school teams in this series", text)

    def test_own_pending_invitation_does_not_fill_the_roster(self) -> None:
        self.series.series_roster_max_players = 1
        self.series.save()
        p = self.player("p@x.com", on_series=False, entry=False)
        SeriesRosterInvitation.objects.create(
            series=self.series, from_user=self.admin, to_player=p, team=self.team
        )
        self.assertEqual([], self.blocks(self.card("series_invite", p)))

    def test_invite_money_matches_remove(self) -> None:
        p = self.player("p@x.com", on_series=False, entry=False)
        self.assertEqual(
            ["No money moves"], shown(self.card("series_invite", p), self.staff)["money"]
        )


class TestSeriesRemove(SeriesCase):
    def test_remove_deletes(self) -> None:
        p = self.player("p@x.com", entry=False)
        row = self.card("series_remove", p)
        data = shown(row, self.staff)
        self.assertEqual(("on", "off"), (data["changes"][0]["before"], data["changes"][0]["after"]))
        self.assertEqual("done", self.run_card(row).status)
        self.assertFalse(SeriesRegistration.objects.filter(player=p).exists())
        self.assertEqual(
            1, len([m for m in sent_emails() if "roster" in m.subject and m.to == ["p@x.com"]])
        )

    def test_a_failed_email_keeps_the_removal(self) -> None:
        p = self.player("p@x.com", entry=False)
        with mock.patch("server.ticket.actions.series.tell", side_effect=RuntimeError("smtp")):
            row = self.run_card(self.card("series_remove", p))
        self.assertEqual("done", row.status)

    def test_remove_locks_the_roster_row_before_checking_it(self) -> None:
        # Deleting it cascades to any event registration a checkout adds meanwhile
        p = self.player("p@x.com", entry=False)
        row = self.card("series_remove", p)
        lock = QuerySet.select_for_update
        with mock.patch.object(
            QuerySet, "select_for_update", autospec=True, side_effect=lock
        ) as spy:
            self.run_card(row)
        self.assertIn(SeriesRegistration, [call.args[0].model for call in spy.call_args_list])

    def test_remove_writes_admin_history(self) -> None:
        p = self.player("p@x.com", entry=False)
        self.run_card(self.card("series_remove", p))
        self.assertTrue(LogEntry.objects.filter(object_id=str(p.pk), user=self.staff).exists())

    def test_remove_does_not_tell_the_asker(self) -> None:
        p = self.player("p@x.com", entry=False)
        Ticket.objects.filter(pk=self.ticket.pk).update(created_by=p.user)
        self.ticket.refresh_from_db()
        self.run_card(self.card("series_remove", p))
        self.assertEqual(
            [], [m for m in sent_emails() if "roster" in m.subject and m.to == ["p@x.com"]]
        )

    def test_remove_blocks_when_event_registration_hangs_off_it(self) -> None:
        p = self.player("p@x.com", entry=False)
        Registration.objects.create(
            event=self.event,
            team=self.team,
            player=p,
            series_registration=SeriesRegistration.objects.get(player=p),
        )
        (text,) = self.blocks(self.card("series_remove", p))
        self.assertIn("Remove them from it first.", text)
        self.assertIn(self.event.title, text)

    def test_stale_remove_already_gone(self) -> None:
        p = self.player("p@x.com", entry=False)
        row = self.card("series_remove", p)
        SeriesRegistration.objects.filter(player=p).delete()
        self.assertIn("isn't on", self.blocks(row)[0])
        with self.assertRaises(ActionRefused):
            self.run_card(row)
