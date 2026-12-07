import datetime

from django.conf import settings

from server.calendars.items import Item

TIMEZONE = (
    "BEGIN:VTIMEZONE",
    "TZID:Asia/Kolkata",
    "BEGIN:STANDARD",
    "DTSTART:19700101T000000",
    "TZOFFSETFROM:+0530",
    "TZOFFSETTO:+0530",
    "TZNAME:IST",
    "END:STANDARD",
    "END:VTIMEZONE",
)


def escape(text: str) -> str:
    text = text.replace("\\", "\\\\").replace(";", r"\;").replace(",", "\\,")
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\n")


def fold(line: str) -> str:
    parts: list[str] = []
    current = ""
    for char in line:
        limit = 75 if not parts else 74
        if len((current + char).encode()) > limit:
            parts.append(current)
            current = ""
        current += char
    parts.append(current)
    return "\r\n ".join(parts)


def moment(name: str, value: datetime.date | datetime.datetime, wall_clock: bool) -> str:
    if not isinstance(value, datetime.datetime):
        return f"{name};VALUE=DATE:{value:%Y%m%d}"
    if wall_clock:
        return f"{name};TZID=Asia/Kolkata:{value:%Y%m%dT%H%M%S}"
    return f"{name}:{value.astimezone(datetime.UTC):%Y%m%dT%H%M%SZ}"


def event(item: Item, stamp: str, base_url: str) -> list[str]:
    end = item.end or item.start
    if not isinstance(end, datetime.datetime):
        end += datetime.timedelta(days=1)
    start = item.start
    title = item.title
    if item.kind == "form_closes":
        title = f"{title} closes"
        if isinstance(start, datetime.datetime) and item.end == start:
            start -= datetime.timedelta(minutes=30)
    lines = [
        "BEGIN:VEVENT",
        f"UID:{item.uid}@indiaultimate.org",
        f"DTSTAMP:{stamp}",
        moment("DTSTART", start, item.wall_clock),
        moment("DTEND", end, item.wall_clock),
        f"SUMMARY:{escape(title)}",
    ]
    if item.location:
        lines.append(f"LOCATION:{escape(item.location)}")
    if item.description:
        lines.append(f"DESCRIPTION:{escape(item.description)}")
    return [*lines, f"URL:{base_url}{item.link}", "END:VEVENT"]


def render(items: list[Item], name: str) -> str:
    stamp = f"{datetime.datetime.now(datetime.UTC):%Y%m%dT%H%M%SZ}"
    base_url = settings.PUBLIC_URL.rstrip("/")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//India Ultimate//Hub//EN",
        "CALSCALE:GREGORIAN",
        f"X-WR-CALNAME:{escape(name)}",
        "X-WR-TIMEZONE:Asia/Kolkata",
        *TIMEZONE,
    ]
    for item in items:
        lines += event(item, stamp, base_url)
    lines.append("END:VCALENDAR")
    return "".join(fold(line) + "\r\n" for line in lines)
