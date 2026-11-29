from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from server.national_teams.wfdf import (
    NO_INDIA,
    ImportReport,
    WfdfError,
    import_event,
    install_base,
    list_installs,
)


def describe(url: str, report: ImportReport) -> str:
    parts = [report.event.name if report.event else url]
    if report.error:
        parts.append(f"error: {report.error}")
    else:
        parts.append(f"squads created: {', '.join(report.created) or 'none'}")
        parts.append(f"updated: {', '.join(report.updated) or 'none'}")
        parts.append(", ".join(f"{n} {status}" for status, n in sorted(report.counts.items())))
    if report.skipped:
        parts.append(f"skipped: {', '.join(report.skipped)}")
    return "; ".join(p for p in parts if p)


class Command(BaseCommand):
    help = "Import India's squads and rosters from results.wfdf.sport"

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("urls", nargs="*", help="results.wfdf.sport event links")
        parser.add_argument("--all", action="store_true", help="Every event on the index page")

    def handle(self, *args: Any, **options: Any) -> None:
        named = list(options["urls"])
        found = []
        if options["all"]:
            try:
                bases = {install_base(url) for url in named} - {None}
                found = [url for url in list_installs() if install_base(url) not in bases]
            except WfdfError as e:
                raise CommandError(str(e)) from e
        if not named and not found:
            raise CommandError("Give at least one event link, or --all")
        without_india = []
        for url in named + found:
            report = import_event(url)
            if url in found and report.error == NO_INDIA:
                without_india.append((install_base(url) or url).rstrip("/").rsplit("/", 1)[-1])
            else:
                self.stdout.write(describe(url, report))
        if without_india:
            self.stdout.write(f"No India team at: {', '.join(without_india)}")
