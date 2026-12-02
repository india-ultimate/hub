import datetime
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings

from server.core.models import Guardianship, Player, User
from server.reminders import tokens
from server.reminders.emails import build
from server.reminders.kinds import KINDS, RULES, Kind, register
from server.reminders.models import PausedTournament, ReminderOptOut, ReminderSent
from server.reminders.run import Email, Item, collect, current_step, plan, recipients_for, send
from server.task.models import Task
from server.tests.base import create_event, create_tournament
from server.utils import ist_now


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
