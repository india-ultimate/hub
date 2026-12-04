"""Custom middleware for the hub."""

import json
import logging
from collections.abc import Callable
from contextvars import ContextVar
from http import HTTPStatus
from typing import Any

import sentry_sdk
from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.utils.functional import SimpleLazyObject, empty

AUTH_HINT_COOKIE = "hub_auth"


class AuthHintCookieMiddleware:
    """Mirror authentication state into a cookie the frontend can read.

    The session cookie is HttpOnly, so the SPA could not tell it was signed out
    without asking and taking a 401 -- 5,919 of them in the 24h to 2026-08-28. This
    lets it skip the call. A hint only: endpoints still authenticate from the
    session, and forging it earns nothing but a 401.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)

        # Reading request.user forces a session read, so only look when a session
        # cookie is in play -- anonymous requests then cost no extra query. A
        # sign in has no inbound cookie yet, and SessionMiddleware adds the
        # outbound one after this runs, but login() leaves the session modified.
        session = getattr(request, "session", None)
        touches_session = settings.SESSION_COOKIE_NAME in request.COOKIES or bool(
            session is not None and session.modified
        )
        if touches_session:
            user = getattr(request, "user", None)
            is_authenticated = bool(user is not None and user.is_authenticated)
        else:
            is_authenticated = False

        if is_authenticated:
            # Reset on every response so it cannot expire under a live session.
            response.set_cookie(
                AUTH_HINT_COOKIE,
                "1",
                max_age=settings.SESSION_COOKIE_AGE,
                secure=settings.SESSION_COOKIE_SECURE,
                httponly=False,  # the point: the frontend has to read it
                samesite="Lax",
            )
        elif AUTH_HINT_COOKIE in request.COOKIES:
            response.delete_cookie(AUTH_HINT_COOKIE, samesite="Lax")

        return response


request_log = logging.getLogger("server.requests")


def request_message(response: HttpResponse) -> str | None:
    """The reason the server gave, escaped onto one line."""
    if response.streaming or not response.get("Content-Type", "").startswith("application/json"):
        return None
    try:
        body = json.loads(response.content)
    except ValueError:
        return None
    if not isinstance(body, dict):
        return None
    message, detail = body.get("message"), body.get("detail")
    if isinstance(message, str):
        text = message
    elif isinstance(detail, list):
        text = "; ".join(_problem(item) for item in detail)
    elif isinstance(detail, str):
        text = detail
    else:
        return None
    return json.dumps(text[:300], ensure_ascii=False)[1:-1]


def _problem(item: Any) -> str:
    if not isinstance(item, dict):
        return str(item)
    loc = item.get("loc") or []
    return f"{loc[-1]}: {item.get('msg')}" if loc else str(item.get("msg"))


def _loggable_path(request: HttpRequest) -> str:
    """The path, with a share or invite link's token masked: it opens the link."""
    match = getattr(request, "resolver_match", None)
    token = match.kwargs.get("token") if match else None
    return request.path.replace(str(token), "<token>") if token else request.path


_unlogged: ContextVar[set[str] | None] = ContextVar("unlogged", default=None)


def unlogged(name: str) -> str:
    """A person's name for a message: shown to them, but `<name>` in the request log."""
    names = _unlogged.get()
    if names is not None and name:
        names.add(name)
    return name


def _signed_in_id(request: HttpRequest) -> int | None:
    user = getattr(request, "user", None)
    if user is None:
        return None
    # An anonymous request with no session cookie costs no query.
    unread = isinstance(user, SimpleLazyObject) and getattr(user, "_wrapped", None) is empty
    if unread and settings.SESSION_COOKIE_NAME not in request.COOKIES:
        return None
    return user.pk if user.is_authenticated else None


class RequestLogMiddleware:
    """One line per refused or failed request: whose, which, and why.

    Signed-out 4xx is skipped: visitors without a session cause thousands of
    expected 401s a day. Only the user id is logged, never the query string.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        user_id = _signed_in_id(request)
        if user_id is not None:
            sentry_sdk.set_user({"id": user_id})
        names: set[str] = set()
        token = _unlogged.set(names)
        try:
            response = self.get_response(request)
        finally:
            _unlogged.reset(token)
        status = response.status_code
        if status < HTTPStatus.BAD_REQUEST:
            return response
        user_id = _signed_in_id(request)
        failed = status >= HTTPStatus.INTERNAL_SERVER_ERROR
        if user_id is None and not failed:
            return response
        line = (
            f"{'failed' if failed else 'refused'} status={status} "
            f"user={user_id if user_id is not None else '-'} "
            f"method={request.method} path={json.dumps(_loggable_path(request), ensure_ascii=False)[1:-1]}"
        )
        message = request_message(response)
        if message:
            for name in sorted(names, key=len, reverse=True):
                message = message.replace(json.dumps(name, ensure_ascii=False)[1:-1], "<name>")
            line += f' message="{message}"'
        request_log.warning(line)
        return response
