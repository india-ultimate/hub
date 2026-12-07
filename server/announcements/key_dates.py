import re
from datetime import date
from typing import Any
from urllib.parse import urlsplit

from django.conf import settings

from server.announcements.models import Announcement
from server.forms.models import Form
from server.utils import KOLKATA

MAX_ROWS = 20
MAX_LABEL = 80
FORMS_PREFIX = "/forms/"
ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def _real_day(day: str) -> bool:
    try:
        date.fromisoformat(day)
    except ValueError:
        return False
    return True


def clean_key_dates(raw: list[dict[str, Any]]) -> tuple[list[dict[str, str]], str]:
    """The rows trimmed and sorted by date, or no rows and what's wrong."""
    if len(raw) > MAX_ROWS:
        return [], f"Add at most {MAX_ROWS} key dates."
    rows = []
    for row in raw:
        day = str(row.get("date", "")).strip()
        if not ISO_DAY.fullmatch(day) or not _real_day(day):
            return [], "Key dates need a real date, like 2026-12-31."
        label = str(row.get("label", "")).strip()
        if not label:
            return [], "Say what happens on this date."
        if len(label) > MAX_LABEL:
            return [], f"Keep what happens to {MAX_LABEL} characters or fewer."
        rows.append({"date": day, "label": label})
    return sorted(rows, key=lambda row: row["date"]), ""


def linked_form_slug(url: str | None) -> str | None:
    """The slug of the Hub form this link opens, or None."""
    if not url:
        return None
    try:
        parts = urlsplit(url.strip())
        host = parts.hostname
    except ValueError:
        return None
    if host and host.lower() not in settings.ALLOWED_HOSTS:
        return None
    path = parts.path.removesuffix("/")
    slug = path.removeprefix(FORMS_PREFIX)
    if not path.startswith(FORMS_PREFIX) or not slug or "/" in slug:
        return None
    return slug


def attach_linked_forms(announcements: list[Announcement]) -> None:
    """Set each one's `linked_form`, from one query."""
    slugs = {a.pk: linked_form_slug(a.action_url) for a in announcements}
    found = Form.objects.filter(slug__in={s for s in slugs.values() if s})
    forms = {f.slug: f for f in found.only("id", "slug", "title", "closes_at", "is_active")}
    for announcement in announcements:
        slug = slugs[announcement.pk]
        announcement.linked_form = forms.get(slug) if slug else None  # type: ignore[attr-defined]


def stored_rows(announcement: Announcement) -> list[dict[str, str]]:
    """The saved rows that have a real date and a label."""
    if not isinstance(announcement.key_dates, list):
        return []
    rows = []
    for row in announcement.key_dates:
        day = str(row.get("date", "")) if isinstance(row, dict) else ""
        label = str(row.get("label", "")).strip() if isinstance(row, dict) else ""
        if label and ISO_DAY.fullmatch(day) and _real_day(day):
            rows.append({"date": day, "label": label})
    return rows


def key_dates_for(announcement: Announcement) -> list[dict[str, Any]]:
    """The stored dates, plus the day the linked form closes."""
    rows = [{**row, "from_form": False} for row in stored_rows(announcement)]
    form: Form | None = getattr(announcement, "linked_form", None)
    if form and form.is_active and form.closes_at:
        day = form.closes_at.astimezone(KOLKATA).date().isoformat()
        rows.append({"date": day, "label": f"{form.title} closes", "from_form": True})
    return sorted(rows, key=lambda row: row["date"])


def next_date(rows: list[dict[str, Any]], today: date) -> dict[str, Any] | None:
    return next((row for row in rows if row["date"] >= today.isoformat()), None)
