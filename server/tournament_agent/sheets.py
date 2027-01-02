"""Read a Google Sheet staff share with the agent, as CSV.

Only a docs.google.com/spreadsheets link is accepted, and the request goes to
the export URL Hub builds from the sheet's id, never to the link itself. Google
answers with a redirect to its sheet export host; every hop is checked, so a
link cannot steer the server anywhere else.
"""

import re
from threading import Thread
from time import monotonic

import httpx

MAX_BYTES = 2_000_000
MAX_ROWS = 300
# What the model is given: tool results are re-sent every round of a turn
MAX_CHARS = 50_000
TIMEOUT_SECONDS = 10
MAX_REDIRECTS = 3
SHEET_LINK = re.compile(
    r"^https://docs\.google\.com/spreadsheets/(?:u/[0-9]+/)?d/([A-Za-z0-9_-]{20,})(?:[/?#]|$)"
)
PUBLISHED_LINK = re.compile(r"^https://docs\.google\.com/spreadsheets/(?:u/[0-9]+/)?d/e/")
GID = re.compile(r"[?#&]gid=([0-9]+)")
# Sheet exports redirect to doc-<id>-sheets.googleusercontent.com; the rest of that
# domain includes <ip>.bc.googleusercontent.com, any Google Cloud customer's VM
GOOGLE_HOST = re.compile(r"docs\.google\.com|doc-[a-z0-9-]+-sheets\.googleusercontent\.com")
SHARE_HELP = (
    "Hub can't open this sheet. In Google Sheets choose Share, set General access to "
    "'Anyone with the link' as Viewer, and send the link again."
)
PUBLISHED_HELP = (
    "Hub can't read a published (Publish to web) link. Send the sheet's normal link, the "
    "one in the address bar, shared as 'Anyone with the link' as Viewer."
)


class SheetError(Exception):
    """A message staff can act on."""


def export_url(link: str) -> str:
    link = link.strip()
    if PUBLISHED_LINK.match(link):
        raise SheetError(PUBLISHED_HELP)
    match = SHEET_LINK.match(link)
    if not match:
        raise SheetError(
            "That isn't a Google Sheets link (https://docs.google.com/spreadsheets/d/...)."
        )
    url = f"https://docs.google.com/spreadsheets/d/{match[1]}/export?format=csv"
    gid = GID.search(link)
    return f"{url}&gid={gid[1]}" if gid else url


def _google_url(url: httpx.URL) -> bool:
    """Judged on httpx's own reading of the URL, the one it will request."""
    return (
        url.scheme == "https"
        and not url.userinfo
        and url.port in (None, 443)
        and GOOGLE_HOST.fullmatch(url.host) is not None
    )


TOO_SLOW = "Google Sheets took too long to answer. Try again."


def fetch_csv(link: str, *, transport: httpx.BaseTransport | None = None) -> str:
    """The sheet tab's cells as CSV text, within TIMEOUT_SECONDS in all."""
    url = httpx.URL(export_url(link))
    # httpx times each read, not the whole request, so a server trickling bytes could
    # outlast it; the caller stops waiting here and the thread ends at its own deadline.
    # A daemon thread, so a stuck fetch never holds up a worker's shutdown
    outcome: list[str | BaseException] = []

    def run() -> None:
        try:
            outcome.append(_fetch(url, transport))
        except BaseException as error:  # raised in the caller below
            outcome.append(error)

    worker = Thread(target=run, name="sheet-fetch", daemon=True)
    worker.start()
    worker.join(TIMEOUT_SECONDS)
    if not outcome:
        raise SheetError(TOO_SLOW)
    if isinstance(outcome[0], BaseException):
        raise outcome[0]
    return outcome[0]


def _fetch(url: httpx.URL, transport: httpx.BaseTransport | None) -> str:
    deadline = monotonic() + TIMEOUT_SECONDS
    too_slow = SheetError(TOO_SLOW)
    try:
        # identity: gzip is inflated before the size check sees it. shortcut: a server that
        # ignores this can still send gzip; fine while only Google hosts are ever contacted
        with httpx.Client(
            follow_redirects=False,
            transport=transport,
            headers={"Accept-Encoding": "identity"},
        ) as client:
            for _ in range(MAX_REDIRECTS + 1):
                left = deadline - monotonic()
                if left <= 0:
                    raise too_slow
                with client.stream("GET", url, timeout=left) as response:
                    if response.is_redirect:
                        url = response.url.join(response.headers.get("location", ""))
                        if not _google_url(url):
                            raise SheetError(SHARE_HELP)
                        continue
                    if response.status_code != httpx.codes.OK:
                        raise SheetError(SHARE_HELP)
                    if "text/csv" not in response.headers.get("content-type", ""):
                        raise SheetError(SHARE_HELP)  # a sign-in page, not the sheet
                    body = bytearray()
                    for chunk in response.iter_bytes():
                        body += chunk
                        if len(body) > MAX_BYTES:
                            raise SheetError(
                                "That sheet is too big to read. Link the one tab you mean."
                            )
                        if monotonic() > deadline:
                            raise too_slow
                    return bytes(body).decode("utf-8-sig", errors="replace")
    except (httpx.InvalidURL, ValueError) as error:  # an odd redirect httpx can't parse
        raise SheetError(SHARE_HELP) from error
    except httpx.HTTPError as error:
        raise SheetError(
            f"Couldn't reach Google Sheets ({type(error).__name__}). Try again."
        ) from error
    raise SheetError(SHARE_HELP)
