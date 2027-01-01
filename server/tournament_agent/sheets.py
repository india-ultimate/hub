"""Read a Google Sheet staff share with the agent, as CSV.

Only a docs.google.com/spreadsheets link is accepted, and the request goes to
the export URL Hub builds from the sheet's id, never to the link itself. Google
answers with a redirect to googleusercontent.com; every hop is checked, so a
link cannot steer the server anywhere else.
"""

import re
from urllib.parse import urlsplit

import httpx

MAX_BYTES = 2_000_000
MAX_ROWS = 300
TIMEOUT_SECONDS = 10
MAX_REDIRECTS = 3
SHEET_LINK = re.compile(
    r"^https://docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]{20,})(?:[/?#]|$)"
)
GID = re.compile(r"[?#&]gid=(\d+)")
SHARE_HELP = (
    "Hub can't open this sheet. In Google Sheets choose Share, set General access to "
    "'Anyone with the link' as Viewer, and send the link again."
)


class SheetError(Exception):
    """A message staff can act on."""


def export_url(link: str) -> str:
    match = SHEET_LINK.match(link.strip())
    if not match:
        raise SheetError(
            "That isn't a Google Sheets link (https://docs.google.com/spreadsheets/d/...)."
        )
    url = f"https://docs.google.com/spreadsheets/d/{match[1]}/export?format=csv"
    gid = GID.search(link)
    return f"{url}&gid={gid[1]}" if gid else url


def _google_host(url: str) -> bool:
    parts = urlsplit(url)
    host = parts.hostname or ""
    return (
        parts.scheme == "https"
        and not parts.username
        and (host == "docs.google.com" or host.endswith(".googleusercontent.com"))
    )


def fetch_csv(link: str, *, transport: httpx.BaseTransport | None = None) -> str:
    """The sheet tab's cells as CSV text."""
    url = export_url(link)
    try:
        with httpx.Client(
            timeout=TIMEOUT_SECONDS, follow_redirects=False, transport=transport
        ) as client:
            for _ in range(MAX_REDIRECTS + 1):
                with client.stream("GET", url) as response:
                    if response.is_redirect:
                        url = str(response.url.join(response.headers.get("location", "")))
                        if not _google_host(url):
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
                    return bytes(body).decode("utf-8-sig", errors="replace")
    except httpx.HTTPError as error:
        raise SheetError(
            f"Couldn't reach Google Sheets ({type(error).__name__}). Try again."
        ) from error
    raise SheetError(SHARE_HELP)
