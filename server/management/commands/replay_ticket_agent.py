import os
from argparse import ArgumentTypeError
from collections import Counter
from typing import Any, TextIO

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.utils import timezone

from server.ai.client import enabled
from server.ticket.access import can_handle
from server.ticket.agent.checks import Answer
from server.ticket.agent.run import RunOutcome, _skip_reason, answer_ticket
from server.ticket.models import Ticket, TicketMessage
from server.utils import KOLKATA

# Skips that would repeat on every ticket after this one
STOP = ("budget", "ai_limit", "model_trains")

HEADER = """# Ticket agent replay, {date}

**This file contains private information.** It quotes tickets, staff replies and
account details. Don't share or commit it.

Personal answers reflect today's data: the lookups run as each asker now, not
as things were when the ticket was raised, and may already include the fix
staff made, so they can look better than they would have live. Old-ticket search is limited to
tickets and replies from before it. Nothing was saved to a ticket or emailed.

Model: {model}
"""


def _ids(value: str) -> list[int]:
    try:
        return [int(part) for part in value.split(",")]
    except ValueError as error:
        raise ArgumentTypeError("ids are numbers separated by commas") from error


def _quoted(text: str) -> str:
    return "\n".join(f"> {line}" for line in text.splitlines())


def _staff_reply(ticket: Ticket) -> TicketMessage | None:
    messages = ticket.messages.filter(is_deleted=False).exclude(sender=ticket.created_by_id)
    return next(
        (m for m in messages.select_related("sender") if can_handle(m.sender, ticket)), None
    )


def _eligible(ids: list[int] | None, limit: int) -> list[tuple[Ticket, str]]:
    tickets = Ticket.objects.filter(status=Ticket.Status.RESOLVED).select_related("created_by")
    if ids:
        tickets = tickets.filter(id__in=ids)
    found: list[tuple[Ticket, str]] = []
    for ticket in tickets.order_by("-created_at", "-id").iterator():
        if len(found) >= limit:
            break
        if not _skip_reason(ticket, ticket.created_by, dry_run=True) and (
            reply := _staff_reply(ticket)
        ):
            found.append((ticket, reply.message))
    return found


def _parts(answer: Answer, sources: list[dict[str, Any]]) -> list[str]:
    labels = {source["id"]: source for source in sources}
    lines = []
    for part, sentences in (("Public", answer.public), ("Private", answer.private)):
        if sentences:
            lines.append(f"\n{part} answer:")
        for sentence in sentences:
            cited = "; ".join(
                f"{labels[key]['label']} {labels[key]['url']}".strip() if key in labels else key
                for key in sentence.sources
            )
            lines.append(f"- {' '.join(sentence.text.split())} [{cited}]")
    return lines


def _entry(ticket: Ticket, outcome: RunOutcome, staff_reply: str) -> str:
    status = "answered" if outcome.status == "posted" else outcome.status
    reason = f" ({outcome.reason})" if outcome.reason else ""
    lines = [
        f"\n## Ticket #{ticket.id}",
        _quoted(ticket.title),
        f"\nOutcome: {status}{reason}, {outcome.tokens} tokens, {outcome.seconds} s",
    ]
    if outcome.answer:
        lines += _parts(outcome.answer, outcome.sources)
    else:
        problems = [problem for check in outcome.checks for problem in check]
        if problems:
            lines.append("\nThe checks said:")
            lines += [f"- {problem}" for problem in problems]
        if outcome.refused:
            lines.append("\nRefused answer (not posted):")
            lines += _parts(*outcome.refused)
    lines += ["\nFirst staff reply:", _quoted(staff_reply)]
    return "\n".join(lines) + "\n"


class Command(BaseCommand):
    help = (
        "Run the ticket agent over old resolved tickets, saving and sending nothing, "
        "and write its answers next to what staff replied."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--ids", type=_ids, help="Only these ticket ids, e.g. 1,2")
        parser.add_argument("--limit", type=int, default=100)
        parser.add_argument("--out", required=True, help="Report file; must not exist yet.")
        parser.add_argument("--yes", action="store_true", help="Send them to the AI service.")

    def handle(self, *args: Any, **options: Any) -> None:
        if not enabled():
            raise CommandError("AI is off or has no key.")
        tickets = _eligible(options["ids"], options["limit"])
        self.stdout.write(
            f"{len(tickets)} ticket{'' if len(tickets) == 1 else 's'} will be sent to the AI service."
        )
        if not options["yes"]:
            self.stdout.write("Nothing was sent. Re-run with --yes to go on.")
            return
        try:
            descriptor = os.open(options["out"], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except OSError as error:
            raise CommandError(f"Cannot create {options['out']}: {error.strerror}") from error
        with os.fdopen(descriptor, "w", encoding="utf-8") as report:
            self._replay(tickets, report)
        self.stdout.write(f"Wrote {options['out']}")

    def _replay(self, tickets: list[tuple[Ticket, str]], report: TextIO) -> None:
        counts: Counter[str] = Counter()
        refused = tokens = 0
        seconds = 0.0
        date = f"{timezone.now().astimezone(KOLKATA):%d %B %Y}"
        report.write(HEADER.format(date=date, model=settings.TICKET_AGENT_MODEL))
        report.flush()
        try:
            for ticket, staff_reply in tickets:
                outcome = answer_ticket(ticket, dry_run=True)
                if outcome.status == "skipped" and outcome.reason in STOP:
                    report.write(f"\nStopped early: {outcome.reason}\n")
                    self.stderr.write(f"Stopped early: {outcome.reason}")
                    break
                counts[outcome.status] += 1
                refused += outcome.status != "posted" and any(outcome.checks)
                tokens += outcome.tokens
                seconds += outcome.seconds
                report.write(_entry(ticket, outcome, staff_reply))
                report.flush()
        finally:
            report.write(
                f"\n## Totals\n\nanswered {counts['posted']}, abstained {counts['abstained']}, "
                f"limit {counts['limit']}, failed {counts['failed']}, "
                f"skipped {counts['skipped']}, not run {len(tickets) - sum(counts.values())}, "
                f"of {len(tickets)} chosen\n"
                f"Turned down by the checks or the checker: {refused}\n"
                f"tokens {tokens}, seconds {seconds:.1f}\n"
            )
