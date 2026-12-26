import datetime
import re
from io import StringIO
from typing import Any
from unittest.mock import patch

from django.conf import settings
from django.core.management import CommandError, call_command
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings

from server.accreditation.models import Accreditation
from server.core.models import Guardianship, Player, Team, User
from server.registration.models import RosterEntry
from server.registration.state import Reason, build_context
from server.reminders import tokens
from server.reminders.api import _state, _upcoming
from server.reminders.emails import build
from server.reminders.kinds import KINDS, REASONS, RULES, Kind, register
from server.reminders.models import PausedTournament, ReminderOptOut, ReminderSent
from server.reminders.run import Email, Item, collect, current_step, plan, recipients_for, send
from server.season.models import Season
from server.subscription.models import Subscription, SubscriptionPlan, SubscriptionType
from server.task.helpers import html_to_text
from server.task.models import Task
from server.tests.base import create_event, create_tournament
from server.tests.test_payment_accounts import open_event
from server.ticket.models import Ticket
from server.tournament.models import (
    Event,
    Match,
    MatchScore,
    Registration,
    SpiritScore,
    Tournament,
    TournamentField,
)
from server.transaction.models import RazorpayRefund, RazorpayTransaction, RazorpayTransactionPlayer
from server.utils import ist_now, today


class TestReminderModels(TestCase):
    def test_reminder_sent_is_unique_per_step(self) -> None:
        user = User.objects.create(username="a@x.com", email="a@x.com")
        ReminderSent.objects.create(user=user, kind="team_ready", key="1", step="7")
        ReminderSent.objects.create(user=user, kind="team_ready", key="1", step="3")
        with self.assertRaises(IntegrityError), transaction.atomic():
            ReminderSent.objects.create(user=user, kind="team_ready", key="1", step="7")

    def test_ist_now_is_utc_plus_530(self) -> None:
        frozen = datetime.datetime(2026, 12, 3, 2, 30, tzinfo=datetime.UTC)
        with patch("django.utils.timezone.now", return_value=frozen):
            self.assertEqual(ist_now(), datetime.datetime(2026, 12, 3, 8, 0))  # noqa: DTZ001


def _kind(
    name: str, *, operational: bool = False, quiet: bool = True, group: str = "playing"
) -> Kind:
    return Kind(
        name, group, operational, quiet, lambda items: f"{name} subject", "emails/_link.html"
    )


def _day(days: int = 0, hour: int = 10) -> datetime.datetime:
    day = ist_now().date() + datetime.timedelta(days=days)
    return datetime.datetime.combine(day, datetime.time(hour))


class TestRunner(TestCase):
    def setUp(self) -> None:
        self.user = User.objects.create(
            username="a@x.com", email="a@x.com", first_name="Asha", last_name="Rao"
        )
        patcher = patch.dict(KINDS)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.dict(RULES)
        patcher.start()
        self.addCleanup(patcher.stop)
        # 23:45 in India: the IST day must still hold every digest sent "today".
        frozen = datetime.datetime(2026, 12, 2, 18, 15, tzinfo=datetime.UTC)
        clock = patch("django.utils.timezone.now", return_value=frozen)
        clock.start()
        self.addCleanup(clock.stop)

    def _register(self, kind: Kind, items: list[Item]) -> None:
        register(kind, lambda at: items)

    def _item(self, kind: str, key: str = "1", step: str = "7", **extra: object) -> Item:
        return Item(self.user, kind, key, step, {}, **extra)  # type: ignore[arg-type]

    def _emails(self) -> list[Task]:
        return list(Task.objects.filter(type=Task.TaskType.SEND_EMAIL))

    def _run(self, at: datetime.datetime) -> int:
        return send(plan(collect(at), at))

    def test_dry_run_writes_nothing(self) -> None:
        self._register(_kind("k"), [self._item("k")])
        out = StringIO()
        with override_settings(REMINDERS_ENABLED=True):
            call_command("send_reminders", "--at", _day().strftime("%Y-%m-%d %H:%M"), stdout=out)
        self.assertIn(f"{self.user.pk} Asha Rao k 1", out.getvalue())
        self.assertEqual(ReminderSent.objects.count(), 0)
        self.assertEqual(self._emails(), [])

    def test_send_writes_log_and_queues_once(self) -> None:
        self._register(_kind("k"), [self._item("k")])
        self.assertEqual(self._run(_day()), 1)
        self.assertEqual(self._run(_day()), 0)
        self.assertEqual(len(self._emails()), 1)
        self.assertEqual(ReminderSent.objects.count(), 1)

    def test_opted_out_user_skipped(self) -> None:
        self._register(_kind("k"), [self._item("k")])
        ReminderOptOut.objects.create(user=self.user, group="playing")
        self.assertEqual(self._run(_day()), 0)

    def test_paused_tournament_skipped(self) -> None:
        tournament = create_tournament(create_event("T"))
        PausedTournament.objects.create(tournament=tournament)
        self._register(_kind("k"), [self._item("k", tournament_id=tournament.pk)])
        self.assertEqual(self._run(_day()), 0)

    def test_quiet_hours_hold_personal_not_match_day(self) -> None:
        self._register(_kind("k"), [self._item("k")])
        self._register(_kind("m", operational=True, quiet=False), [self._item("m")])
        emails = plan(collect(_day(hour=22)), _day(hour=22))
        self.assertEqual([e.kinds for e in emails], [["m"]])

    def test_one_personal_digest_per_day(self) -> None:
        self._register(_kind("a"), [self._item("a")])
        self._register(_kind("b"), [self._item("b")])
        self.assertEqual(self._run(_day()), 1)
        self.assertEqual(ReminderSent.objects.count(), 2)
        self._register(_kind("c"), [self._item("c")])
        self.assertEqual(self._run(_day(hour=15)), 0)
        self.assertEqual(self._run(_day(days=1)), 1)

    def test_operational_separate_from_digest(self) -> None:
        self._register(_kind("a"), [self._item("a")])
        self._register(_kind("o", operational=True), [self._item("o")])
        self.assertEqual(self._run(_day()), 2)

    def test_personal_and_director_items_make_two_emails(self) -> None:
        self._register(_kind("a"), [self._item("a")])
        self._register(_kind("d", operational=True, group="director"), [self._item("d")])
        self.assertEqual(self._run(_day()), 2)
        self.assertEqual(len(self._emails()), 2)

    def test_duplicate_items_make_one_email_and_log_row(self) -> None:
        self._register(_kind("k"), [self._item("k"), self._item("k")])
        self.assertEqual(self._run(_day()), 1)
        self.assertEqual(len(self._emails()), 1)
        self.assertEqual(ReminderSent.objects.count(), 1)

    def test_guardian_gets_one_digest_for_two_wards(self) -> None:
        guardian = User.objects.create(username="g@x.com", email="g@x.com")
        items = []
        for n in range(2):
            ward = User.objects.create(username=f"w{n}", email=f"w{n}")
            player = Player.objects.create(user=ward, date_of_birth=_day().date())
            Guardianship.objects.create(user=guardian, player=player, relation="MO")
            items += [Item(user, "k", str(player.pk), "7", {}) for user in recipients_for(player)]
        self._register(_kind("k"), items)
        self.assertEqual([e.user for e in plan(items, _day())], [guardian])
        self.assertEqual(self._run(_day()), 1)

    def test_switch_off_sends_nothing(self) -> None:
        self._register(_kind("k"), [self._item("k")])
        with override_settings(REMINDERS_ENABLED=False):
            call_command("send_reminders", "--send", stdout=StringIO())
        self.assertEqual(ReminderSent.objects.count(), 0)
        self.assertEqual(self._emails(), [])

    def test_only_runs_that_group(self) -> None:
        self._register(_kind("p"), [self._item("p")])
        self._register(_kind("d", operational=True, group="director"), [self._item("d")])
        out = StringIO()
        with override_settings(REMINDERS_ENABLED=True):
            call_command(
                "send_reminders",
                "--only",
                "director",
                "--at",
                _day().strftime("%Y-%m-%d %H:%M"),
                stdout=out,
            )
        self.assertIn("d: 1", out.getvalue())
        self.assertNotIn("p: 1", out.getvalue())

    def test_deactivated_user_skipped(self) -> None:
        self._register(_kind("k"), [self._item("k")])
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.user.refresh_from_db()
        self.assertEqual(self._run(_day()), 0)

    def test_urgent_item_goes_out_in_quiet_hours(self) -> None:
        self._register(_kind("k", operational=True), [self._item("k", urgent=True)])
        self.assertEqual(self._run(_day(hour=7)), 1)

    def test_send_command_queues_when_enabled(self) -> None:
        self._register(_kind("k"), [self._item("k")])
        with override_settings(REMINDERS_ENABLED=True):
            call_command("send_reminders", "--send", "--at", _day().strftime("%Y-%m-%d %H:%M"))
        self.assertEqual(len(self._emails()), 1)

    def test_unsubscribe_headers_and_footer(self) -> None:
        other = User.objects.create(username="o@x.com", email="o@x.com")
        self._register(_kind("k"), [self._item("k")])
        message = build(Email(self.user, ["k"], [self._item("k")]))
        self.assertEqual(
            message.extra_headers["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click"
        )
        header = message.extra_headers["List-Unsubscribe"]
        self.assertIn("/api/reminders/unsubscribe/one-click?t=", header)
        self.assertIn("<mailto:operations@indiaultimate.org>", header)
        token = header.split("t=")[1].split(">")[0]
        self.assertEqual(tokens.read(token), (self.user.pk, "playing"))
        self.assertIsNone(tokens.read(token + "x"))
        self.assertIn("Turn these off", message.body)
        self.assertIn("/settings/emails", message.body)
        self.assertNotIn(other.email, message.body)

    def test_mixed_group_email_uses_the_settings_page(self) -> None:
        self._register(_kind("k"), [])
        self._register(_kind("j", group="director"), [])
        message = build(Email(self.user, ["k", "j"], [self._item("k"), self._item("j", "2")]))
        self.assertNotIn("List-Unsubscribe-Post", message.extra_headers)
        self.assertEqual(
            message.extra_headers["List-Unsubscribe"],
            f"<{settings.PUBLIC_URL}/settings/emails>, <mailto:operations@indiaultimate.org>",
        )
        self.assertNotIn("/reminders/unsubscribe?t=", str(message.alternatives[0][0]))
        self.assertIn(f"{settings.PUBLIC_URL}/settings/emails", str(message.alternatives[0][0]))

    def test_a_rule_that_raises_does_not_stop_the_others(self) -> None:
        def boom(at: datetime.datetime) -> list[Item]:
            raise RuntimeError("bad rule")

        register(_kind("bad"), boom)
        self._register(_kind("k"), [self._item("k")])
        failures: list[str] = []
        with self.assertLogs("server.reminders.run", "ERROR"):
            items = collect(_day(), failures=failures)
        self.assertEqual([i.kind for i in items], ["k"])
        self.assertEqual(failures, ["bad"])

    def test_an_email_that_raises_does_not_stop_the_others(self) -> None:
        other = User.objects.create(username="o@x.com", email="o@x.com")
        self._register(_kind("k"), [self._item("k"), Item(other, "k", "1", "7", {})])
        emails = plan(collect(_day()), _day())
        real = build

        def flaky(email: Email) -> Any:
            if email.user == self.user:
                raise RuntimeError("bad email")
            return real(email)

        failures: list[str] = []
        with (
            patch("server.reminders.run.build", flaky),
            self.assertLogs("server.reminders.run", "ERROR"),
        ):
            queued = send(emails, failures)
        self.assertEqual(queued, 1)
        self.assertEqual(failures, [f"user {self.user.pk}"])
        self.assertEqual(list(ReminderSent.objects.values_list("user", flat=True)), [other.pk])

    def test_command_fails_after_processing_everything(self) -> None:
        def boom(at: datetime.datetime) -> list[Item]:
            raise RuntimeError("bad rule")

        register(_kind("bad"), boom)
        self._register(_kind("k"), [self._item("k")])
        with (
            override_settings(REMINDERS_ENABLED=True),
            self.assertLogs("server.reminders.run", "ERROR"),
            self.assertRaises(CommandError),
        ):
            call_command(
                "send_reminders",
                "--send",
                "--at",
                _day().strftime("%Y-%m-%d %H:%M"),
                stdout=StringIO(),
            )
        self.assertEqual(len(self._emails()), 1)

    def test_send_keeps_headers_through_queue(self) -> None:
        self._register(_kind("k"), [self._item("k")])
        self._run(_day())
        self.assertIn("List-Unsubscribe", self._emails()[0].data["headers"])

    def test_current_step_window(self) -> None:
        start = datetime.datetime(2026, 12, 10, 8)  # noqa: DTZ001
        steps = [(str(n), start - datetime.timedelta(days=n)) for n in (7, 3, 1)]
        day = datetime.timedelta(days=1)
        self.assertEqual(current_step(steps, start, start - 2 * day), "3")
        self.assertIsNone(current_step(steps, start, start - 8 * day))
        self.assertIsNone(current_step(steps, start, start + day))


def _start(days: int) -> dict[str, datetime.date]:
    day = today() + datetime.timedelta(days=days)
    return {"start_date": day, "end_date": day + datetime.timedelta(days=2)}


def _at(event: Event, days_before: int, hour: int = 8) -> datetime.datetime:
    day = event.start_date - datetime.timedelta(days=days_before)
    return datetime.datetime.combine(day, datetime.time(hour))


def _person(email: str, first: str = "Pat") -> Player:
    user = User.objects.create(username=email, email=email, first_name=first, last_name="Roe")
    return Player.objects.create(user=user, date_of_birth="2000-01-01", match_up="MXD")


def _accredit(player: Player, expiry: datetime.date | None = None) -> Accreditation:
    return Accreditation.objects.create(
        player=player,
        level="STD",
        date=datetime.date(2026, 1, 1),
        expiry_date=expiry or today() + datetime.timedelta(days=200),
        certificate="c.pdf",
    )


class TestRosterDeadline(TestCase):
    def setUp(self) -> None:
        deadline = today() + datetime.timedelta(days=10)
        self.event = open_event(
            **_start(20),
            player_registration_end_date=deadline,
            player_late_penalty_end_date=deadline + datetime.timedelta(days=5),
            player_late_penalty=10000,
        )
        self.tournament = Tournament.objects.create(event=self.event)
        self.admin = User.objects.create(
            username="admin@x.com", email="admin@x.com", first_name="Ada", last_name="Lee"
        )
        self.team = Team.objects.create(name="Hawks")
        self.team.admins.add(self.admin)
        self.tournament.teams.add(self.team)
        RosterEntry.objects.create(
            event=self.event, team=self.team, player=_person("u@x.com", "Una")
        )

    def _at(self, days_before: int, hour: int = 8) -> datetime.datetime:
        day = self.event.player_registration_end_date - datetime.timedelta(days=days_before)
        return datetime.datetime.combine(day, datetime.time(hour))

    def _items(self, days_before: int = 3) -> list[Item]:
        return collect(self._at(days_before), {"roster_deadline"})

    def _run(self, days_before: int) -> int:
        at = self._at(days_before)
        return send(plan(collect(at, {"roster_deadline"}), at))

    def test_due_three_days_before_with_counts_and_dates(self) -> None:
        (item,) = self._items()
        deadline = self.event.player_registration_end_date
        self.assertEqual(item.user, self.admin)
        self.assertEqual(item.step, "3")
        self.assertEqual(item.key, f"t{self.tournament.pk}:team{self.team.pk}:deadline")
        self.assertEqual(item.context["unpaid"], 1)
        self.assertEqual(item.context["deadline"], deadline)
        self.assertEqual(item.context["late_end"], deadline + datetime.timedelta(days=5))
        self.assertEqual(item.context["penalty"], "₹100")
        self.assertEqual(item.context["team"], "Hawks")
        self.assertEqual(
            item.context["roster_url"],
            f"{settings.PUBLIC_URL}/tournament/{self.event.slug}/team/{self.team.slug}/registration",
        )
        at = self._at(3)
        (email,) = plan([item], at)
        body = str(build(email).body)
        self.assertIn("₹100 per player", body)
        self.assertIn("1 player", body)

    def test_penalty_shows_like_the_registration_page(self) -> None:
        for paise, text in ((15050, "₹150.50"), (100000, "₹1,000")):
            Event.objects.filter(pk=self.event.pk).update(player_late_penalty=paise)
            (item,) = self._items()
            self.assertEqual(item.context["penalty"], text)
            (email,) = plan([item], self._at(3))
            self.assertIn(f"{text} per player", str(build(email).body))

    def test_player_held_up_by_a_subscription_still_counts(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(is_subscription_needed=True)
        (item,) = self._items()
        self.assertEqual(item.context["unpaid"], 1)

    def test_leftover_entry_of_a_paid_player_is_not_owing(self) -> None:
        paid = RosterEntry.objects.get().player
        Registration.objects.create(event=self.event, team=self.team, player=paid, role="DFLT")
        self.assertEqual(self._items(), [])

    def test_free_row_held_up_never_pays_a_late_fee(self) -> None:
        RosterEntry.objects.all().delete()
        Event.objects.filter(pk=self.event.pk).update(non_player_fee=0, is_subscription_needed=True)
        RosterEntry.objects.create(
            event=self.event, team=self.team, player=_person("c@x.com"), role="COACH"
        )
        self.assertEqual(self._items(), [])

    def test_row_in_another_admins_checkout_is_not_owing(self) -> None:
        entry = RosterEntry.objects.get()
        order = RazorpayTransaction.objects.create(
            order_id="order_held",
            amount=self.event.player_fee,
            currency="INR",
            status="created",
            user=User.objects.create(username="o@x.com", email="o@x.com"),
            event=self.event,
            team=self.team,
            type="player-reg",
        )
        RazorpayTransaction.objects.filter(pk=order.pk).update(payment_date=ist_now())
        RosterEntry.objects.filter(pk=entry.pk).update(held_by_order=order)
        self.assertEqual(self._items(), [])

    def test_nothing_when_late_end_equals_the_deadline(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(
            player_late_penalty_end_date=self.event.player_registration_end_date
        )
        self.assertEqual(self._items(), [])

    def test_edges_of_the_first_and_last_windows(self) -> None:
        self.assertEqual(
            collect(self._at(3, 0).replace(hour=7, minute=59), {"roster_deadline"}), []
        )
        (item,) = collect(self._at(0, 0).replace(hour=23, minute=59), {"roster_deadline"})
        self.assertEqual(item.step, "1")

    def test_subject(self) -> None:
        (item,) = self._items()
        self.assertEqual(
            KINDS["roster_deadline"].subject([item]),
            f"1 player still to pay before the late fee at {self.event.title}",
        )
        self.assertEqual(
            KINDS["roster_deadline"].subject([item, item]),
            f"2 players still to pay before the late fee at {self.event.title}",
        )

    def test_nothing_when_everyone_has_paid(self) -> None:
        RosterEntry.objects.all().delete()
        Registration.objects.create(
            event=self.event, team=self.team, player=_person("p@x.com"), role="DFLT"
        )
        self.assertEqual(self._items(), [])

    def test_nothing_without_a_late_penalty(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(player_late_penalty=0)
        self.assertEqual(self._items(), [])

    def test_nothing_without_a_late_end_date(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(player_late_penalty_end_date=None)
        self.assertEqual(self._items(), [])

    def test_nothing_after_the_deadline_day(self) -> None:
        self.assertEqual(len(self._items(0)), 1)
        after = self._at(-1, 0)
        self.assertEqual(collect(after, {"roster_deadline"}), [])

    def test_nothing_before_three_days(self) -> None:
        self.assertEqual(self._items(4), [])

    def test_each_step_sent_once(self) -> None:
        self.assertEqual(self._run(3), 1)
        self.assertEqual(self._run(3), 0)
        self.assertEqual(self._run(2), 0)
        self.assertEqual(self._run(1), 1)
        self.assertEqual(self._run(1), 0)
        steps = ReminderSent.objects.filter(kind="roster_deadline").values_list("step", flat=True)
        self.assertEqual(sorted(steps), ["1", "3"])

    def test_team_admin_opt_out_stops_it(self) -> None:
        ReminderOptOut.objects.create(user=self.admin, group="team_admin")
        self.assertEqual(self._run(3), 0)

    def test_paused_tournament_stops_it(self) -> None:
        PausedTournament.objects.create(tournament=self.tournament)
        self.assertEqual(self._run(3), 0)

    def test_completed_tournament_is_skipped(self) -> None:
        Tournament.objects.filter(pk=self.tournament.pk).update(status=Tournament.Status.COMPLETED)
        self.assertEqual(self._items(), [])


class TestTeamAndPlayerReady(TestCase):
    def setUp(self) -> None:
        self.event = open_event(**_start(3))
        self.tournament = Tournament.objects.create(event=self.event)
        self.admin = User.objects.create(
            username="admin@x.com", email="admin@x.com", first_name="Ada", last_name="Lee"
        )
        self.team = self._team("Hawks", self.admin)
        self.captain = _person("cap@x.com", "Cap")
        _accredit(self.captain)

    def _team(self, name: str, admin: User | None) -> Team:
        team = Team.objects.create(name=name)
        if admin:
            team.admins.add(admin)
        self.tournament.teams.add(team)
        return team

    def _roster(self, player: Player, role: str = "DFLT", team: Team | None = None) -> None:
        Registration.objects.create(
            event=self.event, team=team or self.team, player=player, role=role
        )

    def _run(self, at: datetime.datetime) -> int:
        return send(plan(collect(at, {"team_ready", "player_ready"}), at))

    def _items(self, kind: str) -> list[Item]:
        return collect(_at(self.event, 3), {kind})

    def _bodies(self, at: datetime.datetime) -> list[str]:
        return [str(build(email).body) for email in plan(collect(at), at)]

    def test_team_status_is_computed_once_per_collect(self) -> None:
        self._roster(self.captain)
        with patch("server.reminders.rules.teams.build_context", wraps=build_context) as spy:
            collect(_at(self.event, 3))
            self.assertEqual(spy.call_count, 1)
            collect(_at(self.event, 3))
            self.assertEqual(spy.call_count, 2)

    def test_team_without_score_role_reminds_admin(self) -> None:
        self._roster(self.captain)
        (item,) = self._items("team_ready")
        self.assertEqual(item.user, self.admin)
        self.assertEqual(item.key, f"t{self.tournament.pk}:team{self.team.pk}")
        self.assertEqual(item.tournament_id, self.tournament.pk)
        self.assertTrue(item.context["no_score_role"])
        self.assertEqual(item.step, "3")
        self.assertEqual(
            item.context["roster_url"],
            f"{settings.PUBLIC_URL}/tournament/{self.event.slug}/team/{self.team.slug}/registration",
        )

    def test_team_with_captain_and_all_ready_gets_nothing(self) -> None:
        self._roster(self.captain, "CAP")
        self.assertEqual(self._items("team_ready"), [])

    def test_fixed_between_runs_not_sent(self) -> None:
        self._roster(self.captain)
        at = _at(self.event, 3)
        self.assertEqual(self._run(at), 1)
        Registration.objects.filter(player=self.captain).update(role="CAP")
        self.assertEqual(self._run(at), 0)

    def test_admin_of_two_teams_gets_one_email(self) -> None:
        other = self._team("Kites", self.admin)
        self._roster(self.captain)
        self._roster(_person("b@x.com"), team=other)
        self.assertEqual(len(self._items("team_ready")), 2)
        at = _at(self.event, 3)
        self.assertEqual([e.user for e in plan(collect(at, {"team_ready"}), at)], [self.admin])

    def test_accreditation_line_says_it_is_needed_to_play(self) -> None:
        self._roster(self.captain, "CAP")
        self._roster(_person("noacc@x.com"))
        (item,) = self._items("team_ready")
        self.assertEqual(item.context["no_accreditation"], 1)
        self.assertFalse(item.context["no_score_role"])
        self.assertIn("need one to play", " ".join(self._bodies(_at(self.event, 3))))

    def test_expired_accreditation_with_stale_flag_counts(self) -> None:
        self._roster(self.captain, "CAP")
        yesterday = today() - datetime.timedelta(days=1)
        Accreditation.objects.filter(player=self.captain).update(
            is_valid=True, expiry_date=yesterday
        )
        (item,) = self._items("team_ready")
        self.assertEqual(item.context["no_accreditation"], 1)

    def test_accreditation_skips_non_playing_roles(self) -> None:
        self._roster(self.captain, "CAP")
        coach = _person("coach@x.com", "Coby")
        Registration.objects.create(
            event=self.event, team=self.team, player=coach, role="COACH", is_playing=False
        )
        self.assertEqual(self._items("team_ready"), [])

    def test_accreditation_follows_the_playing_rule_for_listed_players(self) -> None:
        self._roster(self.captain, "CAP")
        player = _person("p2@x.com", "Pia")
        RosterEntry.objects.create(event=self.event, team=self.team, player=player, role="COACH")
        (item,) = self._items("team_ready")
        self.assertEqual(item.context["no_accreditation"], 0)

    def test_accreditation_must_last_through_the_last_day(self) -> None:
        self._roster(self.captain, "CAP")
        player = _person("p2@x.com", "Pia")
        _accredit(player, expiry=self.event.start_date)
        self._roster(player)
        (item,) = self._items("team_ready")
        self.assertEqual(item.context["no_accreditation"], 1)

    def test_accreditation_expiring_before_the_start_counts(self) -> None:
        self._roster(self.captain, "CAP")
        player = _person("p2@x.com", "Pia")
        _accredit(player, expiry=self.event.start_date - datetime.timedelta(days=1))
        self._roster(player)
        (item,) = self._items("team_ready")
        self.assertEqual(item.context["no_accreditation"], 1)

    def test_listed_unpaid_player_counts(self) -> None:
        self._roster(self.captain, "CAP")
        RosterEntry.objects.create(event=self.event, team=self.team, player=_person("u@x.com"))
        names = {i.context["unpaid"] for i in self._items("team_ready")}
        self.assertEqual(names, {1})

    def test_free_event_accepted_player_is_not_added_not_unpaid(self) -> None:
        Event.objects.filter(pk=self.event.pk).update(player_fee=0)
        self.event.refresh_from_db()
        self._roster(self.captain, "CAP")
        RosterEntry.objects.create(event=self.event, team=self.team, player=_person("f@x.com"))
        context = self._items("team_ready")[0].context
        self.assertEqual((context["unpaid"], context["not_added"]), (0, 1))
        self.assertIn("accepted but not added", " ".join(self._bodies(_at(self.event, 3))))

    def test_rostered_with_leftover_entry_counts_once(self) -> None:
        self._roster(self.captain, "CAP")
        other = _person("dup@x.com")
        self._roster(other)
        RosterEntry.objects.create(event=self.event, team=self.team, player=other)
        (item,) = self._items("team_ready")
        self.assertEqual(item.context["no_accreditation"], 1)

    def _needs_membership(self) -> Player:
        self.event.is_subscription_needed = True
        self.event.save()
        player = _person("pl@x.com", "Pia")
        _accredit(player)
        RosterEntry.objects.create(event=self.event, team=self.team, player=player)
        return player

    def test_player_missing_waiver_gets_reminder(self) -> None:
        player = self._needs_membership()
        at = _at(self.event, 2)
        season = Season.objects.get(name="Season 2026-2027")
        plan_ = SubscriptionPlan.objects.get(
            season=season, type=SubscriptionType.objects.get(slug="regular")
        )
        Subscription.objects.create(
            player=player,
            season=season,
            plan=plan_,
            is_active=True,
            start_date=season.start_date,
            end_date=season.end_date,
        )
        (item,) = collect(at, {"player_ready"})
        self.assertEqual(item.user, player.user)
        self.assertEqual(item.key, f"t{self.tournament.pk}:p{player.pk}")
        self.assertEqual(item.context["todo"][0]["text"], "Waiver not signed")
        self.assertEqual(
            item.context["todo"][0]["url"], f"{settings.PUBLIC_URL}/waiver/{player.pk}"
        )
        self.assertEqual(item.step, "2")

    def test_admin_only_reason_gives_the_player_no_link(self) -> None:
        self._roster(self.captain, "CAP")
        player = self._needs_membership()
        invite = Reason("action.invite", "action", "Not on series roster")
        with patch("server.reminders.rules.teams.entry_reasons", return_value={player.pk: invite}):
            (team,) = collect(_at(self.event, 2), {"team_ready"})
            players = collect(_at(self.event, 2), {"player_ready"})
        self.assertEqual(team.context["cant_play"], ["Pia Roe"])
        self.assertEqual(players, [])

    def test_player_on_two_teams_is_reminded_for_the_first(self) -> None:
        self._roster(self.captain, "CAP")
        later = self._team("Owls", self.admin)
        player = _person("pl@x.com", "Pia")
        RosterEntry.objects.create(event=self.event, team=later, player=player)
        RosterEntry.objects.create(event=self.event, team=self.team, player=player)
        (item,) = collect(_at(self.event, 2), {"player_ready"})
        self.assertEqual(item.context["team"], "Hawks")

    def test_listed_player_without_membership_is_in_team_cant_play(self) -> None:
        self._roster(self.captain, "CAP")
        self._needs_membership()
        (item,) = self._items("team_ready")
        self.assertEqual(item.context["cant_play"], ["Pia Roe"])

    def test_minor_reminder_goes_to_guardian(self) -> None:
        guardian = User.objects.create(username="g@x.com", email="g@x.com")
        ward = _person("ward", "Wren")
        Guardianship.objects.create(user=guardian, player=ward, relation="MO")
        self._roster(ward)
        items = self._items("player_ready")
        self.assertEqual([i.user for i in items], [guardian])
        self.assertEqual(items[0].context["player"], "Wren Roe")
        self.assertTrue(items[0].context["no_accreditation"])

    def test_team_without_admins_still_checks_players(self) -> None:
        self._roster(self.captain, "CAP")
        bare = self._team("Bare", None)
        self._roster(_person("x@x.com"), team=bare)
        self.assertEqual(self._items("team_ready"), [])
        self.assertEqual(len(self._items("player_ready")), 1)

    def test_t3_window_then_t1(self) -> None:
        self._roster(self.captain)
        self.assertEqual(self._run(_at(self.event, 3)), 1)
        self.assertEqual(self._run(_at(self.event, 2)), 0)
        self.assertEqual(self._run(_at(self.event, 1)), 1)
        steps = ReminderSent.objects.filter(kind="team_ready").values_list("step", flat=True)
        self.assertEqual(sorted(steps), ["1", "3"])

    def test_nothing_before_the_first_step_or_after_start(self) -> None:
        self._roster(self.captain)
        self.assertEqual(self._items("team_ready")[0].step, "3")
        self.assertEqual(collect(_at(self.event, 8), {"team_ready"}), [])
        self.assertEqual(collect(_at(self.event, 0), {"team_ready"}), [])

    def test_paused_tournament_sends_nothing(self) -> None:
        self._roster(self.captain)
        PausedTournament.objects.create(tournament=self.tournament)
        self.assertEqual(self._run(_at(self.event, 3)), 0)

    def test_completed_tournament_is_skipped(self) -> None:
        self._roster(self.captain)
        Tournament.objects.filter(pk=self.tournament.pk).update(status=Tournament.Status.COMPLETED)
        self.assertEqual(self._items("team_ready"), [])

    def test_subjects(self) -> None:
        self._roster(self.captain)
        (item,) = self._items("team_ready")
        self.assertEqual(
            KINDS["team_ready"].subject([item]), f"1 thing to do before {self.event.title}"
        )
        self.assertEqual(
            KINDS["player_ready"].subject([item]), f"Get ready to play at {self.event.title}"
        )


class TestDirectorReady(TestCase):
    def setUp(self) -> None:
        self.event = open_event(**_start(3))
        self.tournament = Tournament.objects.create(event=self.event)
        self.director = User.objects.create(
            username="dir@x.com", email="dir@x.com", first_name="Dee", last_name="Ray"
        )
        self.tournament.directors.add(self.director)
        self.team = Team.objects.create(name="Hawks")
        self.tournament.teams.add(self.team)

    def _items(self, at: datetime.datetime) -> list[Item]:
        return collect(at, {"director_ready"})

    def _match(self, hour: int) -> Match:
        time = datetime.datetime.combine(
            self.event.start_date, datetime.time(hour), tzinfo=datetime.UTC
        )
        return Match.objects.create(
            tournament=self.tournament,
            sequence_number=1,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
            time=time,
            field=TournamentField.objects.get_or_create(tournament=self.tournament, name="F1")[0],
        )

    def test_director_gets_readiness_t7(self) -> None:
        self.event.start_date = today() + datetime.timedelta(days=7)
        self.event.save()
        (item,) = self._items(_at(self.event, 7))
        self.assertEqual(item.user, self.director)
        self.assertEqual(item.step, "7")
        self.assertEqual(item.key, f"t{self.tournament.pk}")
        self.assertEqual(item.tournament_id, self.tournament.pk)
        self.assertEqual(
            item.context["teams"], [{"name": "Hawks", "issues": ["no one can enter scores"]}]
        )
        self.assertTrue(item.context["no_volunteers"])
        self.assertFalse(item.context["not_live"])
        self.assertEqual(
            KINDS["director_ready"].subject([item]),
            f"{self.event.title}: {item.context['count']} things to check",
        )
        at = _at(self.event, 7)
        (email,) = plan([item], at)
        body = str(build(email).body)
        self.assertIn("Live stats need at least one volunteer", body)
        self.assertIn("Pause reminders for this tournament", body)
        self.assertIn(f"{settings.PUBLIC_URL}/tournament-manager", body)

    def test_director_t1_at_18_not_08(self) -> None:
        (early,) = self._items(_at(self.event, 1, 8))
        self.assertEqual(early.step, "7")
        (item,) = self._items(_at(self.event, 1, 18))
        self.assertEqual(item.step, "1")

    def test_unscheduled_matches_and_accreditation_sections(self) -> None:
        Match.objects.create(
            tournament=self.tournament,
            sequence_number=1,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
        )
        player = _person("p@x.com")
        Registration.objects.create(event=self.event, team=self.team, player=player, role="CAP")
        self.tournament.volunteers.add(self.director)
        (item,) = self._items(_at(self.event, 1, 18))
        self.assertEqual(item.context["unscheduled"], 1)
        self.assertEqual(item.context["accreditation"], [{"name": "Hawks", "count": 1}])
        self.assertEqual(item.context["teams"], [])
        self.assertFalse(item.context["no_volunteers"])

    def test_start_step_only_if_not_live(self) -> None:
        self._match(9)
        at = _at(self.event, 0, 8)
        (item,) = self._items(at)
        self.assertEqual(item.step, "start")
        self.assertTrue(item.context["not_live"])
        self.assertEqual(self._items(_at(self.event, 0, 9)), [])
        Tournament.objects.filter(pk=self.tournament.pk).update(status=Tournament.Status.LIVE)
        (item,) = self._items(at)
        self.assertEqual(item.step, "1")

    def test_start_step_for_an_8am_match_is_sent_at_7(self) -> None:
        self._match(8)
        at = _at(self.event, 0, 7)
        (item,) = self._items(at)
        self.assertEqual((item.step, item.urgent), ("start", True))
        self.assertEqual(len(plan([item], at)), 1)

    def test_start_step_sends_with_only_the_not_live_line(self) -> None:
        self._match(9)
        player = _person("c@x.com")
        _accredit(player)
        Registration.objects.create(event=self.event, team=self.team, player=player, role="CAP")
        self.tournament.volunteers.add(self.director)
        (item,) = self._items(_at(self.event, 0, 8))
        self.assertEqual((item.step, item.context["count"]), ("start", 1))

    def test_all_clear_sends_nothing(self) -> None:
        player = _person("c@x.com")
        _accredit(player)
        Registration.objects.create(event=self.event, team=self.team, player=player, role="CAP")
        self.tournament.volunteers.add(self.director)
        self.assertEqual(self._items(_at(self.event, 1, 18)), [])


class TestMatchDay(TestCase):
    def setUp(self) -> None:
        self.event = open_event(**_start(0))
        self.tournament = Tournament.objects.create(event=self.event, status=Tournament.Status.LIVE)
        self.director = User.objects.create(
            username="dir@x.com", email="dir@x.com", first_name="Dee", last_name="Ray"
        )
        self.tournament.directors.add(self.director)
        self.admin = User.objects.create(username="adm@x.com", email="adm@x.com")
        self.hawks = Team.objects.create(name="Hawks")
        self.owls = Team.objects.create(name="Owls")
        self.hawks.admins.add(self.admin)
        self.tournament.teams.add(self.hawks, self.owls)
        self.cap = _person("cap@x.com", "Cap")
        Registration.objects.create(event=self.event, team=self.hawks, player=self.cap, role="CAP")
        self.owls_cap = _person("ocap@x.com", "Ola")
        Registration.objects.create(
            event=self.event, team=self.owls, player=self.owls_cap, role="CAP"
        )

    def _match(self, hour: int = 10, **fields: object) -> Match:
        values: dict[str, object] = {
            "tournament": self.tournament,
            "sequence_number": 1,
            "placeholder_seed_1": 1,
            "placeholder_seed_2": 2,
            "status": Match.Status.SCHEDULED,
            "team_1": self.hawks,
            "team_2": self.owls,
            "time": datetime.datetime.combine(
                self.event.start_date, datetime.time(hour), tzinfo=datetime.UTC
            ),
            "duration_mins": 60,
            **fields,
        }
        return Match.objects.create(**values)

    def _at(self, hour: int, minute: int = 0) -> datetime.datetime:
        return datetime.datetime.combine(self.event.start_date, datetime.time(hour, minute))

    def _items(self, kind: str, at: datetime.datetime) -> list[Item]:
        return collect(at, {kind})

    def _score(self, a: int, b: int) -> MatchScore:
        return MatchScore.objects.create(score_team_1=a, score_team_2=b, entered_by=self.cap)

    def test_score_due_30_min_after_slot_to_team_without_suggestion(self) -> None:
        match = self._match(10)
        match.suggested_score_team_1 = self._score(5, 3)
        match.save()
        (item,) = self._items("score_due", self._at(11, 30))
        self.assertEqual(item.user, self.owls_cap.user)
        self.assertEqual(item.key, f"m{match.pk}:team{self.owls.pk}")
        self.assertEqual(item.step, "due")
        self.assertEqual(item.tournament_id, self.tournament.pk)
        self.assertEqual(
            item.context["score_url"], f"{settings.PUBLIC_URL}/tournament/{self.event.slug}"
        )

    def test_no_score_reminder_before_30_min(self) -> None:
        self._match(10)
        self.assertEqual(self._items("score_due", self._at(11, 29)), [])

    def test_score_reminder_once(self) -> None:
        self._match(10)
        at = self._at(11, 30)
        self.assertEqual(send(plan(collect(at, {"score_due"}), at)), 2)
        later = self._at(12)
        self.assertEqual(send(plan(collect(later, {"score_due"}), later)), 0)

    def test_score_reminder_falls_back_to_admins(self) -> None:
        match = self._match(10)
        match.suggested_score_team_2 = self._score(5, 3)
        match.save()
        Registration.objects.filter(team=self.hawks).update(role="DFLT")
        at = self._at(11, 30)
        (item,) = self._items("score_due", at)
        self.assertEqual(item.user, self.admin)
        self.assertFalse(item.context["can_submit"])
        (email,) = plan([item], at)
        body = str(build(email).body)
        roster = f"/tournament/{self.event.slug}/team/{self.hawks.slug}/registration"
        self.assertIn("No one on the Hawks roster", body)
        self.assertIn(roster, body)
        self.assertNotIn("Enter the score", body)

    def test_disagree_flags_director_once(self) -> None:
        match = self._match(10)
        match.suggested_score_team_1 = self._score(5, 3)
        match.suggested_score_team_2 = self._score(5, 4)
        match.save()
        at = self._at(10, 30)
        (item,) = self._items("director_scores", at)
        self.assertEqual((item.user, item.step), (self.director, "disagree"))
        self.assertEqual(send(plan(collect(at, {"director_scores"}), at)), 1)
        self.assertEqual(send(plan(collect(at, {"director_scores"}), at)), 0)

    def test_late_after_two_hours(self) -> None:
        match = self._match(10)
        self.assertEqual(self._items("director_scores", self._at(12, 59)), [])
        (item,) = self._items("director_scores", self._at(13))
        self.assertEqual((item.step, item.key), ("late", f"m{match.pk}"))
        match.status = Match.Status.COMPLETED
        match.save()
        self.assertEqual(self._items("director_scores", self._at(13)), [])

    def test_yet_to_fix_match_is_not_late(self) -> None:
        self._match(10, status=Match.Status.YET_TO_FIX)
        self.assertEqual(self._items("director_scores", self._at(13)), [])

    def test_null_time_or_missing_team_skipped(self) -> None:
        self._match(10, time=None)
        self._match(10, team_2=None)
        for kind in ("score_due", "director_scores", "spirit_due"):
            self.assertEqual(self._items(kind, self._at(13)), [])
        tomorrow = self._at(9) + datetime.timedelta(days=1)
        self.assertEqual(self._items("spirit_due", tomorrow), [])

    def test_only_live_tournaments_get_score_reminders(self) -> None:
        self._match(10)
        Tournament.objects.filter(pk=self.tournament.pk).update(status=Tournament.Status.SCHEDULING)
        self.assertEqual(self._items("score_due", self._at(12)), [])

    def test_spirit_due_next_morning_lists_matches(self) -> None:
        self._match(10, status=Match.Status.COMPLETED)
        other = self._match(12, status=Match.Status.COMPLETED, sequence_number=2)
        # The Owls' spirit score for the Hawks is in; the Hawks still owe the Owls theirs.
        other.spirit_score_team_1 = SpiritScore.objects.create(
            rules=2, fouls=2, fair=2, positive=2, communication=2
        )
        other.save()
        morning = self._at(8) + datetime.timedelta(days=1)
        items = self._items("spirit_due", morning)
        by_user = {i.user: i for i in items}
        self.assertEqual(
            by_user[self.cap.user].context["matches"], ["against Owls", "against Owls"]
        )
        self.assertEqual(by_user[self.owls_cap.user].context["matches"], ["against Hawks"])
        self.assertEqual({i.step for i in items}, {self.event.start_date.isoformat()})
        self.assertEqual(
            self._items("spirit_due", self._at(7, 59) + datetime.timedelta(days=1)), []
        )
        self.assertEqual(self._items("spirit_due", self._at(21) + datetime.timedelta(days=1)), [])
        self.assertEqual(self._items("spirit_due", self._at(10)), [])

    def test_spirit_fallback_admin_is_told_to_fix_the_roster(self) -> None:
        self._match(10, status=Match.Status.COMPLETED)
        Registration.objects.filter(team=self.hawks).update(role="DFLT")
        at = self._at(8) + datetime.timedelta(days=1)
        (item,) = [i for i in self._items("spirit_due", at) if i.user == self.admin]
        body = str(build(plan([item], at)[0]).body)
        self.assertIn("No one on the Hawks roster", body)
        self.assertIn(f"/team/{self.hawks.slug}/registration", body)
        self.assertNotIn("Give spirit scores", body)

    def test_spirit_due_for_completed_tournament_after_last_day(self) -> None:
        self.event.end_date = self.event.start_date
        self.event.save()
        self._match(10, status=Match.Status.COMPLETED)
        Tournament.objects.filter(pk=self.tournament.pk).update(status=Tournament.Status.COMPLETED)
        morning = self._at(8) + datetime.timedelta(days=1)
        self.assertEqual(len(self._items("spirit_due", morning)), 2)

    def test_score_due_ignores_quiet_hours(self) -> None:
        self._match(19, duration_mins=105)
        at = self._at(21, 15)
        self.assertEqual(send(plan(collect(at, {"score_due"}), at)), 2)

    def test_score_email_hides_opponent_score(self) -> None:
        match = self._match(10)
        match.suggested_score_team_1 = self._score(13, 7)
        match.save()
        at = self._at(11, 30)
        (email,) = plan(collect(at, {"score_due"}), at)
        body = str(build(email).body)
        self.assertIn("Enter the score", body)
        self.assertNotIn("No one on", body)
        self.assertIn("Hawks vs Owls", body)
        # Links carry signed tokens, which can hold any digits.
        self.assertNotIn("13", re.sub(r"\S+://\S+", "", body))
        self.assertNotIn("x.com", body.replace("indiaultimate", ""))


class TestStaffDaily(TestCase):
    def setUp(self) -> None:
        self.staff = User.objects.create(
            username="s@x.com", email="s@x.com", first_name="Sam", last_name="Ops", is_staff=True
        )
        self.at = _day(hour=10)

    def _items(self) -> list[Item]:
        return collect(self.at, {"staff_daily"})

    def _ticket(self, title: str, age_days: int) -> Ticket:
        ticket = Ticket.objects.create(
            title=title, description="d", created_by=self.staff, category_id="Other"
        )
        stamp = datetime.datetime.combine(self.at.date(), datetime.time(4), tzinfo=datetime.UTC)
        Ticket.objects.filter(pk=ticket.pk).update(created_at=stamp - datetime.timedelta(age_days))
        return ticket

    def test_staff_daily_skipped_when_empty(self) -> None:
        self.assertEqual(self._items(), [])

    def test_staff_daily_lists_stale_tickets_and_accreditation_counts(self) -> None:
        self._ticket("Old one", 3)
        self._ticket("Fresh one", 0)
        event = open_event(**_start(5))
        tournament = Tournament.objects.create(event=event)
        team = Team.objects.create(name="Hawks")
        tournament.teams.add(team)
        Registration.objects.create(event=event, team=team, player=_person("p@x.com"), role="DFLT")
        (item,) = self._items()
        self.assertEqual((item.key, item.step), ("staff", self.at.date().isoformat()))
        self.assertEqual(item.context["stale_tickets"]["count"], 1)
        self.assertEqual(item.context["new_tickets"]["count"], 1)
        self.assertEqual(item.context["accreditation"][0]["count"], 1)
        at = self.at
        (email,) = plan([item], at)
        body = str(build(email).body)
        self.assertIn("Old one", body)
        self.assertIn("need one to play", body)
        self.assertNotIn("p@x.com", body)

    def test_new_tickets_count_from_the_last_staff_daily(self) -> None:
        self._ticket("Seen", 0)
        sent = ReminderSent.objects.create(
            user=self.staff, kind="staff_daily", key="staff", step="old"
        )
        stamp = datetime.datetime.combine(self.at.date(), datetime.time(5), tzinfo=datetime.UTC)
        ReminderSent.objects.filter(pk=sent.pk).update(sent_at=stamp)
        self._ticket("Later", 0)
        Ticket.objects.filter(title="Later").update(created_at=stamp + datetime.timedelta(1))
        (item,) = self._items()
        self.assertEqual(item.context["new_tickets"]["count"], 1)

    def test_staff_daily_only_active_staff(self) -> None:
        self._ticket("Old one", 3)
        User.objects.create(username="i@x.com", email="i@x.com", is_staff=True, is_active=False)
        User.objects.create(username="n@x.com", email="n@x.com")
        self.assertEqual([i.user for i in self._items()], [self.staff])

    def test_staff_daily_waits_for_nine(self) -> None:
        self._ticket("Old one", 3)
        self.assertEqual(collect(_day(hour=8), {"staff_daily"}), [])

    def _failed_refund(self, order_id: str, age_days: int) -> RazorpayRefund:
        order = RazorpayTransaction.objects.create(
            order_id=order_id,
            payment_id="pay_" + order_id,
            amount=75000,
            currency="INR",
            user=self.staff,
            status=RazorpayTransaction.TransactionStatusChoices.COMPLETED,
        )
        refund = RazorpayRefund.objects.create(
            transaction=order,
            amount=75000,
            status=RazorpayRefund.Status.FAILED,
            error="Not enough balance",
            reason="Paid twice",
        )
        stamp = datetime.datetime.combine(self.at.date(), datetime.time(4), tzinfo=datetime.UTC)
        RazorpayRefund.objects.filter(pk=refund.pk).update(
            created_at=stamp - datetime.timedelta(age_days)
        )
        return refund

    def test_failed_refunds_list_only_the_new_ones(self) -> None:
        self._failed_refund("order_old", 3)
        self._failed_refund("order_new", 0)

        (item,) = self._items()

        self.assertEqual(1, item.context["refunds"]["count"])
        body = str(build(plan([item], self.at)[0]).body)
        self.assertIn("order_new", body)
        self.assertIn("Not enough balance", body)
        self.assertNotIn("order_old", body)

    def test_a_refund_that_failed_late_is_new_when_it_failed(self) -> None:
        refund = self._failed_refund("order_late", 3)
        stamp = datetime.datetime.combine(self.at.date(), datetime.time(4), tzinfo=datetime.UTC)
        RazorpayRefund.objects.filter(pk=refund.pk).update(failed_at=stamp)

        (item,) = self._items()

        self.assertEqual(1, item.context["refunds"]["count"])

    def test_old_failed_refunds_alone_send_no_email(self) -> None:
        self._failed_refund("order_old", 3)
        self.assertEqual(self._items(), [])

    def test_a_failed_refund_that_later_went_through_is_left_out(self) -> None:
        refund = self._failed_refund("order_retried", 0)
        RazorpayRefund.objects.create(
            transaction=refund.transaction,
            amount=75000,
            status=RazorpayRefund.Status.PROCESSED,
            reason="Paid twice",
        )
        self.assertEqual(self._items(), [])

    def test_a_refund_for_someone_else_in_the_order_does_not_hide_a_failure(self) -> None:
        refund = self._failed_refund("order_two", 0)
        mine, theirs = (
            RazorpayTransactionPlayer.objects.create(
                transaction=refund.transaction, player=_person(email), amount=37500
            )
            for email in ("a@x.com", "b@x.com")
        )
        RazorpayRefund.objects.filter(pk=refund.pk).update(line=mine, amount=37500)
        RazorpayRefund.objects.create(
            transaction=refund.transaction,
            line=theirs,
            amount=37500,
            status=RazorpayRefund.Status.PROCESSED,
            reason="Paid twice",
        )

        (item,) = self._items()

        self.assertEqual(1, item.context["refunds"]["count"])


class TestMembershipAndAccreditation(TestCase):
    def setUp(self) -> None:
        self.today = datetime.date(2040, 6, 1)
        self.player = _person("m@x.com", "Mia")
        self.season = Season.objects.create(
            name="S1", start_date=datetime.date(2039, 7, 1), end_date=datetime.date(2040, 6, 15)
        )
        self.next = Season.objects.create(
            name="S2", start_date=datetime.date(2040, 6, 16), end_date=datetime.date(2041, 6, 15)
        )
        self._sub(self.season)

    def _sub(self, season: Season, active: bool = True) -> Subscription:
        return Subscription.objects.create(
            player=self.player,
            season=season,
            is_active=active,
            start_date=season.start_date,
            end_date=season.end_date,
        )

    def _at(self, day: datetime.date, hour: int = 10) -> datetime.datetime:
        return datetime.datetime.combine(day, datetime.time(hour))

    def _items(self, day: datetime.date) -> list[Item]:
        return collect(self._at(day), {"membership_ending"})

    def test_membership_ending_14_days_before_unless_renewed(self) -> None:
        end = self.season.end_date
        self.assertEqual(self._items(end - datetime.timedelta(15)), [])
        (item,) = self._items(end - datetime.timedelta(14))
        self.assertEqual((item.key, item.step), (f"s{self.season.id}:p{self.player.id}", "before"))
        self.assertEqual(item.user, self.player.user)
        self.assertEqual(
            item.context["url"], f"{settings.PUBLIC_URL}/subscription/{self.player.id}"
        )
        self._sub(self.next)
        self.assertEqual(self._items(end - datetime.timedelta(14)), [])

    def test_membership_ending_after_only_if_not_renewed(self) -> None:
        day = self.season.end_date + datetime.timedelta(7)
        Subscription.objects.update(is_active=False)
        self.assertEqual([i.step for i in self._items(day)], ["after"])
        self._sub(self.next)
        self.assertEqual(self._items(day), [])

    def test_membership_before_needs_a_next_season_and_an_active_subscription(self) -> None:
        day = self.season.end_date - datetime.timedelta(14)
        Subscription.objects.update(is_active=False)
        self.assertEqual(self._items(day), [])
        Subscription.objects.update(is_active=True)
        self.next.delete()
        self.assertEqual(self._items(day), [])

    def test_membership_after_needs_a_current_season(self) -> None:
        day = self.season.end_date + datetime.timedelta(7)
        Subscription.objects.update(is_active=False)
        self.next.delete()
        self.assertEqual(self._items(day), [])

    def _accredit_on(self, expiry: datetime.date) -> Accreditation:
        return Accreditation.objects.create(
            player=self.player,
            level="STD",
            date=datetime.date(2026, 1, 1),
            expiry_date=expiry,
            certificate="c.pdf",
        )

    def test_accreditation_expiring_30_and_0(self) -> None:
        accreditation = self._accredit_on(self.today + datetime.timedelta(30))
        at = self._at(self.today)
        (item,) = collect(at, {"accreditation_expiring"})
        self.assertEqual(
            (item.key, item.step), (f"a{accreditation.id}:{accreditation.expiry_date}", "30")
        )
        self.assertEqual(
            item.context["url"], f"{settings.PUBLIC_URL}/accreditation/{self.player.id}"
        )
        self.assertEqual(
            collect(self._at(self.today - datetime.timedelta(1)), {"accreditation_expiring"}), []
        )
        self.assertEqual(
            collect(self._at(self.today + datetime.timedelta(8)), {"accreditation_expiring"}), []
        )
        Accreditation.objects.update(expiry_date=self.today)
        (item,) = collect(at, {"accreditation_expiring"})
        self.assertEqual(item.step, "0")
        (email,) = plan([item], at)
        self.assertIn("You need a current one to play", str(build(email).body))


class TestReminderApi(TestCase):
    def setUp(self) -> None:
        self.user = User.objects.create(username="p@x.com", email="p@x.com")
        self.event = open_event(**_start(3))
        self.tournament = Tournament.objects.create(event=self.event)

    def _groups(self, response: Any) -> dict[str, bool]:
        return {row["group"]: row["on"] for row in response.json()}

    def test_preferences_lists_only_relevant_groups(self) -> None:
        self.client.force_login(self.user)
        self.assertEqual(
            self._groups(self.client.get("/api/reminders/preferences")),
            {"playing": True, "match_day": True, "announcements": True},
        )
        Team.objects.create(name="Hawks").admins.add(self.user)
        self.tournament.directors.add(self.user)
        self.user.is_staff = True
        self.user.save()
        self.assertEqual(
            set(self._groups(self.client.get("/api/reminders/preferences"))),
            {"playing", "match_day", "team_admin", "director", "staff", "announcements"},
        )

    def test_toggle_preference(self) -> None:
        self.client.force_login(self.user)
        r = self.client.put(
            "/api/reminders/preferences",
            {"group": "playing", "on": False},
            content_type="application/json",
        )
        self.assertEqual(self._groups(r)["playing"], False)
        self.assertTrue(ReminderOptOut.objects.filter(user=self.user, group="playing").exists())
        r = self.client.put(
            "/api/reminders/preferences",
            {"group": "playing", "on": True},
            content_type="application/json",
        )
        self.assertEqual(self._groups(r)["playing"], True)
        self.assertFalse(ReminderOptOut.objects.exists())
        r = self.client.put(
            "/api/reminders/preferences",
            {"group": "staff", "on": False},
            content_type="application/json",
        )
        self.assertEqual(r.status_code, 400)

    def test_unsubscribe_token_turns_off_and_back_on(self) -> None:
        token = tokens.mint(self.user, "playing")
        r = self.client.post(
            "/api/reminders/unsubscribe",
            {"token": token, "on": False},
            content_type="application/json",
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["group"], "playing")
        self.assertFalse(r.json()["on"])
        self.assertTrue(ReminderOptOut.objects.filter(user=self.user, group="playing").exists())
        r = self.client.post(
            "/api/reminders/unsubscribe",
            {"token": token, "on": True},
            content_type="application/json",
        )
        self.assertTrue(r.json()["on"])
        self.assertFalse(ReminderOptOut.objects.exists())

    def test_unsubscribe_get_reads_without_changing(self) -> None:
        token = tokens.mint(self.user, "playing")
        r = self.client.get(f"/api/reminders/unsubscribe?t={token}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(
            r.json(),
            {
                "group": "playing",
                "label": "Getting ready to play",
                "phrase": "player reminders",
                "on": True,
            },
        )
        self.assertFalse(ReminderOptOut.objects.exists())
        ReminderOptOut.objects.create(user=self.user, group="playing")
        self.assertFalse(self.client.get(f"/api/reminders/unsubscribe?t={token}").json()["on"])
        self.assertEqual(self.client.get("/api/reminders/unsubscribe?t=nonsense").status_code, 400)

    def test_bad_token_400(self) -> None:
        r = self.client.post(
            "/api/reminders/unsubscribe",
            {"token": "nonsense", "on": False},
            content_type="application/json",
        )
        self.assertEqual(r.status_code, 400)
        r = self.client.post("/api/reminders/unsubscribe/one-click?t=nonsense")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(ReminderOptOut.objects.exists())

    def test_one_click_post(self) -> None:
        token = tokens.mint(self.user, "match_day")
        r = Client(enforce_csrf_checks=True).post(
            f"/api/reminders/unsubscribe/one-click?t={token}",
            "List-Unsubscribe=One-Click",
            content_type="application/x-www-form-urlencoded",
        )
        self.assertEqual(r.status_code, 200)
        self.assertTrue(ReminderOptOut.objects.filter(user=self.user, group="match_day").exists())

    def test_tournament_reminders_requires_manager(self) -> None:
        url = f"/api/reminders/tournaments/{self.tournament.pk}"
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(
            self.client.put(url, {"paused": True}, content_type="application/json").status_code,
            403,
        )
        self.assertFalse(PausedTournament.objects.exists())
        self.tournament.directors.add(self.user)
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["paused"])
        self.assertTrue(r.json()["next"])

    def test_pause_stops_tournament_items(self) -> None:
        self.tournament.directors.add(self.user)
        self.tournament.teams.add(Team.objects.create(name="Hawks"))
        at = _at(self.event, 7)
        self.assertTrue(plan(collect(at, {"director_ready"}), at))
        self.client.force_login(self.user)
        url = f"/api/reminders/tournaments/{self.tournament.pk}"
        r = self.client.put(url, {"paused": True}, content_type="application/json")
        self.assertTrue(r.json()["paused"])
        self.assertTrue(PausedTournament.objects.filter(paused_by=self.user).exists())
        self.assertEqual(plan(collect(at, {"director_ready"}), at), [])
        r = self.client.put(url, {"paused": False}, content_type="application/json")
        self.assertFalse(r.json()["paused"])
        self.assertTrue(plan(collect(at, {"director_ready"}), at))


class TestEmailPolish(TestCase):
    def setUp(self) -> None:
        self.user = User.objects.create(username="a@x.com", email="a@x.com", first_name="Asha")

    def _item(self, kind: str, **context: Any) -> Item:
        if kind == "score_due":
            context = {
                "match": "Hammers vs Rhinos",
                "tournament": "Nationals",
                "team": "Hammers",
                "can_submit": True,
                "score_url": "https://hub.test/x",
                **context,
            }
        return Item(self.user, kind, "1", "7", context)

    def test_html_to_text_writes_out_a_link_whose_closing_tag_is_wrapped(self) -> None:
        text = html_to_text('<a href="https://hub.example/t/1" class="btn"\n  >View</a\n>')
        self.assertEqual("View: https://hub.example/t/1\n", text)

    def test_html_to_text_puts_each_list_item_on_its_own_line(self) -> None:
        text = html_to_text("<p>Hi</p><ul><li>against Delhi</li><li>against <b>Pune</b></li></ul>")
        self.assertEqual(text, "Hi\n\n- against Delhi\n- against Pune\n")

    def test_one_group_footer_says_why(self) -> None:
        message = build(Email(self.user, ["score_due"], [self._item("score_due")]))
        self.assertIn(REASONS["match_day"], message.body)
        self.assertNotIn("a team, roster or tournament you are part of", message.body)

    def test_mixed_group_footer_stays_generic(self) -> None:
        items = [self._item("score_due"), self._item("staff_daily")]
        message = build(Email(self.user, ["score_due", "staff_daily"], items))
        self.assertIn("a team, roster or tournament you are part of", message.body)

    def test_greeting_without_first_name(self) -> None:
        self.user.first_name = ""
        message = build(Email(self.user, ["score_due"], [self._item("score_due")]))
        self.assertTrue(message.body.count("Hi there,"))
        self.assertIn('<p style="margin:0 0 16px;">Hi there,</p>', str(message.alternatives[0][0]))

    def test_greeting_with_first_name_has_no_leading_space(self) -> None:
        message = build(Email(self.user, ["score_due"], [self._item("score_due")]))
        self.assertIn('<p style="margin:0 0 16px;">Hi Asha,</p>', str(message.alternatives[0][0]))

    def test_director_subject_pluralises(self) -> None:
        subject = KINDS["director_ready"].subject
        one = self._item("director_ready", tournament="Nationals", count=1)
        two = self._item("director_ready", tournament="Nationals", count=2)
        self.assertEqual(subject([one]), "Nationals: 1 thing to check")
        self.assertEqual(subject([two]), "Nationals: 2 things to check")


class TestPanelState(TestCase):
    def setUp(self) -> None:
        self.tournament = Tournament.objects.create(event=open_event(title="Nationals"))

    def test_due_now_counts_distinct_people(self) -> None:
        asha = User.objects.create(username="a@x.com", email="a@x.com")
        ravi = User.objects.create(username="r@x.com", email="r@x.com")
        pk = self.tournament.pk
        items = [
            Item(asha, "team_ready", "1", "7", {}, pk),
            Item(asha, "team_ready", "2", "7", {}, pk),
            Item(ravi, "team_ready", "3", "7", {}, pk),
        ]
        with patch("server.reminders.api.collect", return_value=items):
            state = _state(self.tournament)
        due = [r for r in state["next"] if r["when_ist"] == "now"]
        self.assertEqual([(r["kind"], r["count"]) for r in due], [("team_ready", 2)])

    def test_sent_24h_sorted_by_label(self) -> None:
        user = User.objects.create(username="a@x.com", email="a@x.com")
        for kind in ("team_ready", "director_ready", "player_ready"):
            ReminderSent.objects.create(
                user=user, kind=kind, key=f"t{self.tournament.pk}", step="7"
            )
        labels = [r["label"] for r in _state(self.tournament)["sent_24h"]]
        self.assertEqual(labels, sorted(labels))
        self.assertEqual(len(labels), 3)

    def test_sent_24h_counts_only_this_tournament(self) -> None:
        user = User.objects.create(username="a@x.com", email="a@x.com")
        pk = self.tournament.pk
        match = Match.objects.create(
            tournament=self.tournament,
            sequence_number=1,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
        )
        for key in (f"t{pk}:team1", f"m{match.pk}:team1", f"t{pk}0:team1", f"m{match.pk}0:team1"):
            ReminderSent.objects.create(user=user, kind="score_due", key=key, step="due")
        self.assertEqual(
            _state(self.tournament)["sent_24h"],
            [{"kind": "score_due", "label": "Score reminder", "count": 2}],
        )

    def test_upcoming_reads_the_rule_times_including_the_start(self) -> None:
        start = self.tournament.event.start_date
        Match.objects.create(
            tournament=self.tournament,
            sequence_number=1,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
            time=datetime.datetime.combine(start, datetime.time(9), tzinfo=datetime.UTC),
        )
        before = datetime.datetime.combine(start - datetime.timedelta(days=30), datetime.time())
        rows = [(r["kind"], r["when_ist"]) for r in _upcoming(self.tournament, before)]
        self.assertIn(("director_ready", f"{start} 08:00"), rows)
        labels = [r["label"] for r in _upcoming(self.tournament, before)]
        self.assertIn("Directors' check before the first match", labels)
        self.assertIn(("director_ready", f"{start - datetime.timedelta(days=1)} 18:00"), rows)
        self.assertIn(("team_ready", f"{start - datetime.timedelta(days=3)} 08:00"), rows)
        event = self.tournament.event
        event.player_late_penalty = 10000
        event.player_late_penalty_end_date = (
            event.player_registration_end_date + datetime.timedelta(days=5)
        )
        event.save()
        deadline = event.player_registration_end_date
        rows = [(r["kind"], r["when_ist"]) for r in _upcoming(self.tournament, before)]
        for days in (3, 1):
            self.assertIn(
                ("roster_deadline", f"{deadline - datetime.timedelta(days=days)} 08:00"), rows
            )
        self.assertEqual(rows, sorted(rows, key=lambda row: row[1]))

    def test_due_now_leaves_out_sent_and_opted_out(self) -> None:
        asha = User.objects.create(username="a@x.com", email="a@x.com")
        ravi = User.objects.create(username="r@x.com", email="r@x.com")
        pk = self.tournament.pk
        items = [
            Item(asha, "team_ready", "1", "7", {}, pk),
            Item(ravi, "team_ready", "2", "7", {}, pk),
        ]
        ReminderSent.objects.create(user=asha, kind="team_ready", key="1", step="7")
        ReminderOptOut.objects.create(user=ravi, group="team_admin")
        gone = User.objects.create(username="g@x.com", email="g@x.com", is_active=False)
        items.append(Item(gone, "team_ready", "3", "7", {}, pk))
        with patch("server.reminders.api.collect", return_value=items):
            state = _state(self.tournament)
        self.assertEqual([r for r in state["next"] if r["when_ist"] == "now"], [])

    def test_collect_can_be_limited_to_one_tournament(self) -> None:
        self.tournament.status = Tournament.Status.LIVE
        self.tournament.save()
        Tournament.objects.create(event=open_event(title="Other"), status=Tournament.Status.LIVE)
        with patch("server.reminders.rules.matches._matches", return_value=[]) as spy:
            collect(ist_now(), {"score_due"}, tournament_id=self.tournament.pk)
        self.assertEqual([c.args[0] for c in spy.call_args_list], [self.tournament])

    def test_panel_only_runs_the_tournament_rules(self) -> None:
        with patch("server.reminders.api.collect", return_value=[]) as spy:
            _state(self.tournament)
        self.assertEqual(spy.call_args.kwargs["tournament_id"], self.tournament.pk)
        only = spy.call_args.kwargs["only"]
        self.assertIn("team_ready", only)
        self.assertNotIn("staff_daily", only)
        self.assertNotIn("membership_ending", only)
