"""Serve and store the public tournament pages."""

from collections.abc import Callable
from http import HTTPStatus
from typing import Any

from django.http import HttpRequest, HttpResponse
from django.urls import Resolver404, resolve

from server.cache import routes, store

# Per response, or set from this viewer's request: never stored or replayed.
_NOT_STORED = {"content-type", "date", "set-cookie"}


class PublicCacheMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        store.heal()
        found = self._scope(request)
        if found is None:
            return self.get_response(request)
        scope, path = found
        # Read once, before the view: a write during the view changes the stamp,
        # so what's stored under this one can never hide the newer data.
        stamp = store.stamp(scope)
        if stamp is None:  # The cache is down: one timeout per request, not three.
            return self.get_response(request)
        # A malformed entry (say, from another version of the code) is a miss.
        if hit := store.get_page(scope, stamp, path):
            body, content_type, deps, headers = hit
            # A profile also shows its tournaments, so it's only as fresh as they are.
            if not deps or store.versions(deps) == deps:
                response = HttpResponse(body, content_type=content_type)
                for name, value in headers.items():
                    response[name] = value
                return response
        response = self.get_response(request)
        if self._storable(response):
            fresh: dict[str, Any] | None = {}
            if scope.startswith("p"):
                # The view read these before building, so a write during the build
                # leaves them behind the live versions. None: it couldn't read them.
                fresh = getattr(request, "cache_deps", None)
            if fresh is not None:
                headers = {
                    k: v for k, v in response.headers.items() if k.lower() not in _NOT_STORED
                }
                store.set_page(
                    scope, stamp, path, response.content, response["Content-Type"], fresh, headers
                )
        return response

    @staticmethod
    def _storable(response: HttpResponse) -> bool:
        """A 200 that is the same for every viewer: it sets no cookie and doesn't vary on one."""
        return (
            response.status_code == HTTPStatus.OK
            and not response.streaming
            and not response.cookies
            and "cookie" not in response.get("Vary", "").lower()
        )

    def _scope(self, request: HttpRequest) -> tuple[str, str] | None:
        """The page's scope and key path, or None if it isn't cached."""
        if request.method != "GET" or not store.enabled():
            return None
        try:
            match = resolve(request.path_info)
        except Resolver404:
            return None
        try:
            path = routes.page_path(match, request)
            scope = path and routes.scope(match, request)
        except Exception:
            # Not a cache fault: the view answers this request its own way.
            return None
        return (scope, path) if scope and path else None
