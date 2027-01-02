"""Staff give the agent a Google Sheets link; Hub reads the sheet itself, safely."""

import csv as stdlib_csv
import datetime
import json
import threading
import time
from collections.abc import Iterator
from typing import Any
from unittest import mock

import httpx
from django.test import TestCase

from server.ai.sanitize import forget_names
from server.core.models import Team, User
from server.tests.base import create_event
from server.tournament.models import Match, Tournament, TournamentField
from server.tournament.utils import build_pool
from server.tournament_agent import sheets
from server.tournament_agent.catalog import default_model_id
from server.tournament_agent.clients.opencode import OpenCodeGoClient
from server.tournament_agent.models import AgentProposal, TournamentAgentSession
from server.tournament_agent.policy import BASE_READS
from server.tournament_agent.services.agent import BASE_PROMPT, TournamentAgentService
from server.tournament_agent.tools import TOOL_DEFINITIONS, ToolContext, dispatch_tool

SHEET_ID = "1kSQvmjpFRZ37ieL-V3OKsiPROd_Oz__yIhI8t0Y8Fek"
LINK = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit?gid=1313777554#gid=1313777554"
EXPORT = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid=1313777554"


def serve(*responses: httpx.Response) -> tuple[httpx.MockTransport, list[str]]:
    """A transport that answers in turn and records every URL asked for."""
    asked: list[str] = []
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return queue.pop(0)

    return httpx.MockTransport(handler), asked


def csv(text: str) -> httpx.Response:
    return httpx.Response(200, text=text, headers={"content-type": "text/csv; charset=utf-8"})


class SheetFetchTests(TestCase):
    def test_a_sheet_link_becomes_its_csv_export_for_the_tab_in_the_link(self) -> None:
        self.assertEqual(sheets.export_url(LINK), EXPORT)
        self.assertEqual(
            sheets.export_url(f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit"),
            f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv",
        )

    def test_links_that_are_not_google_sheets_are_refused_without_a_request(self) -> None:
        transport, asked = serve()
        for url in (
            "http://169.254.169.254/latest/meta-data",
            f"http://docs.google.com/spreadsheets/d/{SHEET_ID}/edit",
            f"https://docs.google.com.evil.example/spreadsheets/d/{SHEET_ID}/edit",
            f"https://evil.example/?https://docs.google.com/spreadsheets/d/{SHEET_ID}",
            f"https://user@docs.google.com/spreadsheets/d/{SHEET_ID}/edit",
            "https://docs.google.com/document/d/1Ah_YUt78IKFoPsgCxawuRXAaBS8L5mbD2Lr6FkNux78",
        ):
            with self.assertRaises(sheets.SheetError, msg=url):
                sheets.fetch_csv(url, transport=transport)
        self.assertEqual(asked, [])

    def test_a_public_sheet_is_read_through_googles_redirect(self) -> None:
        transport, asked = serve(
            httpx.Response(
                307, headers={"location": "https://doc-0s-9k-sheets.googleusercontent.com/x"}
            ),
            csv("\ufeff,Day 1 - 8th Jan,,Field 1\n"),
        )
        self.assertEqual(sheets.fetch_csv(LINK, transport=transport), ",Day 1 - 8th Jan,,Field 1\n")
        self.assertEqual(asked[0], EXPORT)

    def test_a_redirect_off_google_is_refused(self) -> None:
        transport, asked = serve(
            httpx.Response(302, headers={"location": "http://169.254.169.254/latest"})
        )
        with self.assertRaises(sheets.SheetError):
            sheets.fetch_csv(LINK, transport=transport)
        self.assertEqual(len(asked), 1)

    def test_a_private_sheet_says_how_to_share_it(self) -> None:
        transport, _ = serve(
            httpx.Response(200, text="<html>Sign in</html>", headers={"content-type": "text/html"})
        )
        with self.assertRaises(sheets.SheetError) as raised:
            sheets.fetch_csv(LINK, transport=transport)
        self.assertIn("Anyone with the link", str(raised.exception))

    def test_a_huge_sheet_is_refused(self) -> None:
        transport, _ = serve(csv("a," * (sheets.MAX_BYTES // 2 + 10)))
        with self.assertRaises(sheets.SheetError):
            sheets.fetch_csv(LINK, transport=transport)

    def test_a_network_failure_is_a_sheet_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectTimeout("slow", request=request)

        with self.assertRaises(sheets.SheetError):
            sheets.fetch_csv(LINK, transport=httpx.MockTransport(handler))

    def test_common_link_forms_are_read_and_published_links_say_what_to_share(self) -> None:
        self.assertEqual(
            sheets.export_url(f"https://docs.google.com/spreadsheets/u/0/d/{SHEET_ID}/edit"),
            f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv",
        )
        with self.assertRaises(sheets.SheetError) as raised:
            sheets.export_url(
                "https://docs.google.com/spreadsheets/d/e/2PACX-1vQx7abcdefghijklmnopqrstuv/pub"
            )
        self.assertIn("address bar", str(raised.exception))
        self.assertIn("Anyone with the link", str(raised.exception))

    def test_a_gid_is_ascii_digits_only(self) -> None:
        link = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit#gid=\u0661\u0662"
        self.assertNotIn("gid", sheets.export_url(link))

    def test_redirects_httpx_reads_differently_or_to_odd_ports_are_refused(self) -> None:
        for location in (
            "https://evil.com\\.googleusercontent.com/",
            "https://evil.com%2f.googleusercontent.com/",
            "https://127.0.0.1\\.googleusercontent.com/",
            "https://doc-0s-9k-sheets.googleusercontent.com:22/x",
            "https://user@doc-0s-9k-sheets.googleusercontent.com/x",
        ):
            transport, asked = serve(
                httpx.Response(302, headers={"location": location}), csv("a,b\n")
            )
            with self.assertRaises(sheets.SheetError, msg=location):
                sheets.fetch_csv(LINK, transport=transport)
            self.assertEqual(len(asked), 1, location)

    def test_only_googles_sheet_export_hosts_are_followed(self) -> None:
        for location in (
            "https://34.120.1.2.bc.googleusercontent.com/x",  # any Google Cloud customer's VM
            "https://lh3.googleusercontent.com/x",
            "https://evil-sheets.googleusercontent.com/x",
            # Only fullmatch stops these: the pattern itself has no anchors.
            "https://docs.google.com.evil.com/x",
            "https://doc-08-4o-sheets.googleusercontent.com.evil.com/x",
        ):
            transport, asked = serve(
                httpx.Response(302, headers={"location": location}), csv("a,b\n")
            )
            with self.assertRaises(sheets.SheetError, msg=location):
                sheets.fetch_csv(LINK, transport=transport)
            self.assertEqual(len(asked), 1, location)
        self.assertIsNone(sheets.GOOGLE_HOST.fullmatch("docs.google.com\n"))

    def test_an_exit_in_the_fetch_thread_comes_back_as_itself(self) -> None:
        with (
            mock.patch.object(sheets, "_fetch", side_effect=SystemExit(3)),
            self.assertRaises(SystemExit),
        ):
            sheets.fetch_csv(LINK)

    def test_an_odd_redirect_is_a_sheet_error_not_a_crash(self) -> None:
        for location in ("https:evil.com/x", "https://\u24d4vil.googleusercontent.com/"):
            transport, _ = serve(
                httpx.Response(302, headers={b"location": location.encode()}), httpx.Response(404)
            )
            with self.assertRaises(sheets.SheetError, msg=location):
                sheets.fetch_csv(LINK, transport=transport)

    def test_the_time_limit_covers_every_hop_and_the_whole_download(self) -> None:
        clock = [0.0]
        asked: list[str] = []

        def slow_hops(request: httpx.Request) -> httpx.Response:
            asked.append(str(request.url))
            clock[0] += 4
            if len(asked) <= sheets.MAX_REDIRECTS:
                hop = "https://doc-0s-9k-sheets.googleusercontent.com/x"
                return httpx.Response(302, headers={"location": hop})
            return csv("a\n")

        with (
            mock.patch.object(sheets, "monotonic", lambda: clock[0]),
            self.assertRaises(sheets.SheetError),
        ):
            sheets.fetch_csv(LINK, transport=httpx.MockTransport(slow_hops))
        self.assertEqual(len(asked), 3)

        def trickle() -> Iterator[bytes]:
            for _ in range(5):
                clock[0] += 4
                yield b"a,b\n"

        clock[0] = 0.0
        transport, _ = serve(
            httpx.Response(200, content=trickle(), headers={"content-type": "text/csv"})
        )
        with (
            mock.patch.object(sheets, "monotonic", lambda: clock[0]),
            self.assertRaises(sheets.SheetError),
        ):
            sheets.fetch_csv(LINK, transport=transport)

    def test_a_server_that_never_finishes_is_cut_off_at_the_time_limit(self) -> None:
        def stalls(request: httpx.Request) -> httpx.Response:
            time.sleep(1)
            return csv("a\n")

        started = time.monotonic()
        with (
            mock.patch.object(sheets, "TIMEOUT_SECONDS", 0.2),
            self.assertRaises(sheets.SheetError),
        ):
            sheets.fetch_csv(LINK, transport=httpx.MockTransport(stalls))
        self.assertLess(time.monotonic() - started, 0.8)

    def test_a_stuck_fetch_does_not_hold_up_shutdown(self) -> None:
        release = threading.Event()

        def stalls(request: httpx.Request) -> httpx.Response:
            release.wait(5)
            return csv("a\n")

        try:
            with (
                mock.patch.object(sheets, "TIMEOUT_SECONDS", 0.1),
                self.assertRaises(sheets.SheetError),
            ):
                sheets.fetch_csv(LINK, transport=httpx.MockTransport(stalls))
            left = [t for t in threading.enumerate() if t.name.startswith("sheet-fetch")]
            self.assertTrue(left)
            self.assertTrue(all(t.daemon for t in left))
        finally:
            release.set()

    def test_the_sheet_is_asked_for_uncompressed(self) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return csv("a\n")

        sheets.fetch_csv(LINK, transport=httpx.MockTransport(handler))
        self.assertEqual(seen[0].headers["accept-encoding"], "identity")


class SheetToolTests(TestCase):
    def setUp(self) -> None:
        user = User.objects.create_user("staff@example.com", "staff@example.com", "pw")
        event = create_event("Nationals")
        event.start_date, event.end_date = datetime.date(2027, 1, 8), datetime.date(2027, 1, 10)
        event.save()
        self.tournament = Tournament.objects.create(event=event)
        teams = [Team.objects.create(name=f"Team {i}") for i in range(1, 5)]
        self.tournament.teams.set(teams)
        self.tournament.initial_seeding = {str(i + 1): t.id for i, t in enumerate(teams)}
        self.tournament.save()
        TournamentField.objects.create(name="Field 1", tournament=self.tournament)
        build_pool(self.tournament, name="A", sequence_number=1, seeding=[1, 2, 3, 4])
        session = TournamentAgentSession.objects.create(
            user=user, tournament=self.tournament, model_id=default_model_id()
        )
        self.ctx = ToolContext(session=session, tournament=self.tournament)

    def run_tool(self, name: str, args: dict[str, Any], body: str) -> Any:
        with mock.patch.object(sheets, "fetch_csv", return_value=body) as fetch:
            result = dispatch_tool(self.ctx, name, args)
        fetch.assert_called_once_with(args["url"])
        return result

    def test_trailing_blank_rows_near_the_size_cap_are_not_a_cut(self) -> None:
        with mock.patch.object(sheets, "MAX_CHARS", 30):
            result = self.run_tool("read_google_sheet", {"url": LINK}, "a" * 24 + "\n" + "\n" * 20)
        self.assertEqual((result["rows"], result["truncated"]), (1, False))

    def test_the_agent_reads_a_sheet_with_contact_details_masked(self) -> None:
        result = self.run_tool(
            "read_google_sheet",
            {"url": LINK},
            "Team,Captain,Phone\nStorm,riya@example.com,+91 98765 43210\n,,\n",
        )
        text = result["csv"]
        self.assertIn("Storm", text)
        self.assertNotIn("riya@example.com", text)
        self.assertNotIn("98765", text)
        self.assertEqual(result["rows"], 2)
        self.assertIn("read_google_sheet", BASE_READS)
        self.assertIn("read_google_sheet", {d["function"]["name"] for d in TOOL_DEFINITIONS})

    def test_a_long_sheet_is_cut_and_says_so(self) -> None:
        body = "".join(f"row {n},x\n" for n in range(sheets.MAX_ROWS + 50))
        result = self.run_tool("read_google_sheet", {"url": LINK}, body)
        self.assertEqual(result["rows"], sheets.MAX_ROWS)
        self.assertTrue(result["truncated"])

    def test_a_sheet_that_cannot_be_read_is_an_error_for_the_agent(self) -> None:
        with mock.patch.object(sheets, "fetch_csv", side_effect=sheets.SheetError("Share it")):
            result = dispatch_tool(self.ctx, "read_google_sheet", {"url": LINK})
        self.assertEqual(result["error"], "Share it")

    def test_a_schedule_sheet_link_becomes_one_schedule_card(self) -> None:
        result = self.run_tool(
            "propose_schedule_from_sheet",
            {"url": LINK},
            ",Day 1 - 8th Jan,,Field 1\n,7:00 am,7:45 am,A1 vs A2\n",
        )
        proposal = AgentProposal.objects.get(id=result["proposal_id"])
        game = Match.objects.get(pool__name="A", placeholder_seed_1=1, placeholder_seed_2=2)
        self.assertEqual(proposal.payload["assignments"][0]["match_id"], game.id)

    def test_a_schedule_needs_text_or_a_link(self) -> None:
        result = dispatch_tool(self.ctx, "propose_schedule_from_sheet", {})
        self.assertIn("error", result)

    def test_the_csv_is_capped_at_a_row_boundary(self) -> None:
        body = "".join(f"row {n},{'x' * 990}\n" for n in range(100))
        result = self.run_tool("read_google_sheet", {"url": LINK}, body)
        self.assertLessEqual(len(result["csv"]), sheets.MAX_CHARS)
        self.assertGreater(len(result["csv"]), sheets.MAX_CHARS - 1000)
        self.assertTrue(result["csv"].endswith("x\n"))
        self.assertEqual(result["rows"], result["csv"].count("\n"))
        self.assertTrue(result["truncated"])

    def test_blank_rows_keep_their_place_so_row_numbers_match_the_sheet(self) -> None:
        result = self.run_tool("read_google_sheet", {"url": LINK}, "Team\n,,\nStorm\n,,\n\n")
        self.assertEqual(result["csv"], "Team\n\nStorm\n")
        self.assertEqual(result["rows"], 3)

    def test_the_cap_counts_the_text_after_masking(self) -> None:
        body = "".join(",".join(["a@b.cc"] * 20) + "\n" for _ in range(sheets.MAX_ROWS))
        result = self.run_tool("read_google_sheet", {"url": LINK}, body)
        self.assertLessEqual(len(result["csv"]), sheets.MAX_CHARS)
        self.assertTrue(result["truncated"])

    def test_a_first_row_too_long_to_read_is_an_error_not_an_empty_sheet(self) -> None:
        body = "\n\n" + "x" * (sheets.MAX_CHARS + 10) + "\nStorm\n"
        result = self.run_tool("read_google_sheet", {"url": LINK}, body)
        self.assertIn("too long", result["error"])

    def test_blank_rows_do_not_count_against_the_row_cap(self) -> None:
        body = "".join(f"row {n}\n" if n % 3 == 0 else "\n" for n in range(900)) + "extra\n"
        result = self.run_tool("read_google_sheet", {"url": LINK}, body)
        self.assertEqual(result["csv"].count("row "), sheets.MAX_ROWS)
        self.assertTrue(result["csv"].startswith("row 0\n\n\nrow 3\n"))
        self.assertNotIn("extra", result["csv"])
        self.assertTrue(result["truncated"])

    def test_a_long_blank_run_is_a_cut_only_if_a_row_follows(self) -> None:
        # Blank rows are only counted (the body is capped at MAX_BYTES).
        body = "Team\n" + "\n" * (sheets.MAX_CHARS * 4)
        for tail, truncated in (("Storm\n", True), ("", False)):
            result = self.run_tool("read_google_sheet", {"url": LINK}, body + tail)
            self.assertEqual((result["csv"], result["truncated"]), ("Team\n", truncated))

    def test_empty_rows_before_the_first_row_get_their_own_message(self) -> None:
        with mock.patch.object(sheets, "MAX_CHARS", 30):
            result = self.run_tool("read_google_sheet", {"url": LINK}, "\n" * 40 + "Team\n")
        self.assertIn("empty rows", result["error"])

    def test_a_long_first_row_after_a_few_empty_rows_is_too_long(self) -> None:
        with mock.patch.object(sheets, "MAX_CHARS", 30):
            result = self.run_tool("read_google_sheet", {"url": LINK}, "\n\n" + "x" * 29 + "\n")
        self.assertIn("first row", result["error"])
        self.assertIn("too long", result["error"])

    def test_rows_are_read_only_as_far_as_the_caps(self) -> None:
        pulled = [0]
        reader = stdlib_csv.reader

        def counting(*args: Any, **kwargs: Any) -> Iterator[list[str]]:
            for row in reader(*args, **kwargs):
                pulled[0] += 1
                yield row

        with mock.patch("csv.reader", counting):
            result = self.run_tool(
                "read_google_sheet", {"url": LINK}, "a\n" * (sheets.MAX_ROWS * 10)
            )
            self.assertEqual(result["rows"], sheets.MAX_ROWS)
            self.assertTrue(result["truncated"])
            self.assertLessEqual(pulled[0], sheets.MAX_ROWS + 1)

    def test_a_problem_is_masked_before_it_is_cut(self) -> None:
        cut = sheets.MAX_CHARS // 50
        problem = "Row 1: " + "y" * (cut - 7 - 9) + "riya@example.com, +91 98765 43210"
        with mock.patch(
            "server.tournament.schedule_import.read_schedule", return_value=([], [problem])
        ):
            result = self.run_tool("propose_schedule_from_sheet", {"url": LINK}, "a\n")
        self.assertNotIn("riya@", json.dumps(result))

    def test_schedule_problems_are_masked_and_capped(self) -> None:
        problems = [f"Row {n}: riya@example.com {'y' * 5000}" for n in range(80)]
        with mock.patch(
            "server.tournament.schedule_import.read_schedule", return_value=([], problems)
        ):
            result = self.run_tool("propose_schedule_from_sheet", {"url": LINK}, "a\n")
        shown = result["problems"]
        self.assertEqual(len(shown), 51)
        self.assertIn("30 more", shown[-1])
        self.assertNotIn("riya@example.com", json.dumps(result))
        self.assertLessEqual(len("".join(shown)), sheets.MAX_CHARS + 100)


class SheetLinkWireTests(TestCase):
    """The model sees a link placeholder; the tool still gets the real link."""

    def setUp(self) -> None:
        forget_names()
        user = User.objects.create(username="director9", is_staff=True)
        tournament = Tournament.objects.create(
            event=create_event(title="Wire Open"), status=Tournament.Status.SCHEDULING
        )
        self.service = TournamentAgentService(
            user, client=OpenCodeGoClient(api_key="k", base_url="https://example.invalid/v1")
        )
        self.session = self.service.get_or_create_session(tournament.id)

    @staticmethod
    def _reply(blocks: list[dict[str, Any]]) -> mock.MagicMock:
        resp = mock.MagicMock(status_code=200)
        resp.json.return_value = {"content": blocks, "stop_reason": "end_turn"}
        return resp

    def test_the_model_passes_the_link_placeholder_and_the_tool_gets_the_real_link(self) -> None:
        http = mock.MagicMock()
        http.__enter__.return_value = http
        http.post.side_effect = [
            self._reply(
                [
                    {
                        "type": "tool_use",
                        "id": "tu1",
                        "name": "read_google_sheet",
                        "input": {"url": "⟦LINK_1⟧"},
                    }
                ]
            ),
            self._reply([{"type": "text", "text": "Read it."}]),
        ]
        with (
            mock.patch("httpx.Client", return_value=http),
            mock.patch.object(sheets, "fetch_csv", return_value="Team\nStorm\n") as fetch,
        ):
            self.service.process_message(self.session, f"Here are my drafts {LINK}")

        first, second = (c.kwargs["json"] for c in http.post.call_args_list)
        self.assertIn("⟦LINK_1⟧", first["messages"][0]["content"])
        self.assertNotIn(SHEET_ID, json.dumps(first["messages"]))
        fetch.assert_called_once_with(LINK)
        self.assertIn("Storm", json.dumps(second["messages"]))
        self.assertIn("⟦LINK_", BASE_PROMPT)
        for tool in ("read_google_sheet", "propose_schedule_from_sheet"):
            spec = next(d for d in TOOL_DEFINITIONS if d["function"]["name"] == tool)
            self.assertIn(
                "⟦LINK_", spec["function"]["parameters"]["properties"]["url"]["description"]
            )
