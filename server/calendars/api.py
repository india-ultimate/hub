"""The calendar as JSON for the page, and as .ics feeds people subscribe to."""

import datetime
from dataclasses import replace
from typing import Any

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from ninja import Query, Router, Schema
from pydantic import Field

from server.announcements.access import can_read_members_only
from server.calendars.ics import render
from server.calendars.items import (
    Item,
    followed_matches,
    members_items,
    merge,
    personal_items,
    public_items,
    tournament_dates,
    tournament_items,
)
from server.calendars.models import CalendarFeed
from server.core.models import User
from server.forms.models import FormResponse
from server.types import message_response
from server.utils import today

router = Router()

MAX_DAYS = 100
MAX_TEAMS = 12
BACK = datetime.timedelta(days=60)
AHEAD = datetime.timedelta(days=365)


class AuthenticatedHttpRequest(HttpRequest):
    user: User


class ItemSchema(Schema):
    uid: str
    kind: str
    title: str
    start: str
    end: str | None
    all_day: bool
    link: str
    mine: bool
    location: str
    description: str | None
    extra: dict[str, Any]


class CalendarSchema(Schema):
    items: list[ItemSchema]
    signed_in: bool
    has_mine: bool


class FeedSchema(Schema):
    url: str


class CalendarQuery(Schema):
    start: str = Field("", alias="from")
    end: str = Field("", alias="to")
    teams: str = ""


def _serialize(item: Item) -> dict[str, Any]:
    def when(value: datetime.date | datetime.datetime) -> str:
        if not isinstance(value, datetime.datetime):
            return value.isoformat()
        if not item.wall_clock:
            value = value.astimezone(datetime.UTC)
        return value.strftime("%Y-%m-%dT%H:%M:%SZ")

    return {
        "uid": item.uid,
        "kind": item.kind,
        "title": item.title,
        "start": when(item.start),
        "end": when(item.end) if item.end is not None else None,
        "all_day": not isinstance(item.start, datetime.datetime),
        "link": item.link,
        "mine": item.mine,
        "location": item.location,
        "description": item.description or None,
        "extra": item.extra,
    }


def _parse_teams(raw: str) -> list[int] | None:
    parts = raw.split(",") if raw else []
    if len(parts) > MAX_TEAMS or not all(p.isascii() and p.isdigit() and int(p) > 0 for p in parts):
        return None
    return [int(p) for p in parts]


@router.get("", auth=None, response={200: CalendarSchema, 400: message_response})
def calendar(request: HttpRequest, response: HttpResponse, query: Query[CalendarQuery]) -> Any:
    response["Cache-Control"] = "private, no-store"
    try:
        start = datetime.date.fromisoformat(query.start)
        end = datetime.date.fromisoformat(query.end)
    except ValueError:
        return 400, {"message": "Dates must look like 2026-12-31."}
    if start > end:
        return 400, {"message": "The start date is after the end date."}
    if (end - start).days >= MAX_DAYS:
        return 400, {"message": f"Ask for at most {MAX_DAYS} days at a time."}
    teams = _parse_teams(query.teams)
    if teams is None:
        return 400, {
            "message": f"teams must be up to {MAX_TEAMS} numeric ids, separated by commas."
        }
    lists = [public_items(start, end)]
    signed_in = request.user.is_authenticated
    if signed_in:
        lists.append(personal_items(request.user, start, end))  # type: ignore[arg-type]
        if can_read_members_only(request.user):  # type: ignore[arg-type]
            lists.append(members_items(start, end))
    if teams:
        lists.append(followed_matches(teams, start, end))
    items = merge(*lists)
    if signed_in:
        items = _mark_filled(request.user, items)  # type: ignore[arg-type]
    return 200, {
        "items": [_serialize(i) for i in items],
        "signed_in": signed_in,
        "has_mine": any(i.mine for i in items),
    }


def _mark_filled(user: User, items: list[Item]) -> list[Item]:
    ids = {i.extra["form"]["id"] for i in items if i.kind == "form_closes"}
    if not ids:
        return items
    filled = set(
        FormResponse.objects.filter(user=user, is_paid=True, form_id__in=ids).values_list(
            "form_id", flat=True
        )
    )
    return [
        (
            replace(i, extra={**i.extra, "filled": True})
            if i.kind == "form_closes" and i.extra["form"]["id"] in filled
            else i
        )
        for i in items
    ]


def _feed_url(feed: CalendarFeed) -> dict[str, str]:
    return {"url": f"{settings.PUBLIC_URL}/api/calendar/feeds/me/{feed.token}.ics"}


@router.get("/feed", response=FeedSchema)
def feed_url(request: AuthenticatedHttpRequest) -> Any:
    return _feed_url(CalendarFeed.for_user(request.user))


@router.post("/feed/reset", response=FeedSchema)
def feed_reset(request: AuthenticatedHttpRequest) -> Any:
    return _feed_url(CalendarFeed.reset(request.user))


def _ics(items: list[Item], name: str, *, private: bool = False) -> HttpResponse:
    response = HttpResponse(render(items, name), content_type="text/calendar; charset=utf-8")
    response["Cache-Control"] = f"{'private' if private else 'public'}, max-age=900"
    return response


def _window() -> tuple[datetime.date, datetime.date]:
    return today() - BACK, today() + AHEAD


@router.get("/feeds/me/{token}.ics", auth=None)
def my_feed(request: HttpRequest, token: str) -> HttpResponse:
    feed = CalendarFeed.objects.select_related("user").filter(token=token).first()
    if feed is None or not feed.user.is_active:
        raise Http404
    user = feed.user
    start, end = _window()
    mine = personal_items(user, start, end)
    slugs = {i.extra["tournament"]["slug"] for i in mine if "tournament" in i.extra}
    deadlines = [
        i
        for i in tournament_dates(start, end)
        if i.extra.get("tournament", {}).get("slug") in slugs
    ]
    name = f"Hub — {user.first_name}" if user.first_name else "Hub"
    response = _ics(merge(mine, deadlines), name, private=True)
    response["Referrer-Policy"] = "no-referrer"
    return response


@router.get("/feeds/tournament/{slug}.ics", auth=None)
def tournament_feed(request: HttpRequest, slug: str) -> HttpResponse:
    items = tournament_items(slug)
    if items is None:
        raise Http404
    return _ics(items, items[0].extra["tournament"]["title"])


@router.get("/feeds/all.ics", auth=None)
def all_feed(request: HttpRequest) -> HttpResponse:
    return _ics(public_items(*_window()), "India Ultimate Hub")
