import datetime
from unittest.mock import patch

from django.db import IntegrityError, transaction
from django.test import TestCase

from server.core.models import User
from server.reminders.models import ReminderSent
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
