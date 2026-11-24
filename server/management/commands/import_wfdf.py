from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from server.national_teams.wfdf import ImportReport, WfdfError, import_event, list_installs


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
        urls = list(options["urls"])
        if options["all"]:
            try:
                urls += list_installs()
            except WfdfError as e:
                raise CommandError(str(e)) from e
        if not urls:
            raise CommandError("Give at least one event link, or --all")
        for url in urls:
            self.stdout.write(describe(url, import_event(url)))
