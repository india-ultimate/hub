import datetime
from collections import Counter
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from server.reminders.kinds import KINDS
from server.reminders.run import collect, plan, send
from server.utils import full_name, ist_now


def _only(name: str) -> set[str]:
    if name == "match":
        return {"score_due", "director_scores"}
    if name == "personal":
        return {k.name for k in KINDS.values() if not k.operational}
    return {k.name for k in KINDS.values() if k.group == name}


class Command(BaseCommand):
    help = "Email the reminders that are due. A dry run unless --send is given."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--send", action="store_true")
        parser.add_argument("--only", choices=["match", "personal", "director", "staff"])
        parser.add_argument("--at", help='IST time, "YYYY-MM-DD HH:MM"; default now')

    def handle(self, *args: Any, **options: Any) -> None:
        at = (
            datetime.datetime.strptime(options["at"], "%Y-%m-%d %H:%M")  # noqa: DTZ007
            if options["at"]
            else ist_now()
        )
        only = _only(options["only"]) if options["only"] else None
        failures: list[str] = []
        emails = plan(collect(at, only, failures), at)
        counts: Counter[str] = Counter()
        for email in emails:
            kinds = ",".join(email.kinds)
            self.stdout.write(f"{email.user.pk} {full_name(email.user)} {kinds} {len(email.items)}")
            counts.update(item.kind for item in email.items)
        for kind, count in sorted(counts.items()):
            self.stdout.write(f"{kind}: {count}")
        if options["send"] and settings.REMINDERS_ENABLED:
            self.stdout.write(f"Queued {send(emails, failures)} emails")
        elif options["send"]:
            self.stdout.write("REMINDERS_ENABLED is off; dry run only")
        if failures:
            raise CommandError(f"{len(failures)} failed: {', '.join(failures)}")
