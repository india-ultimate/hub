"""Serve and store the public tournament pages."""

from collections.abc import Callable
from http import HTTPStatus

from django.http import HttpRequest, HttpResponse
from django.urls import Resolver404, resolve

from server.cache import routes, store


class PublicCacheMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        scope = self._scope(request)
        if scope is None:
            return self.get_response(request)
        # Read once, before the view: a write during the view changes the stamp,
        # so what's stored under this one can never hide the newer data.
        stamp = store.stamp(scope)
        if stamp is None:  # The cache is down: one timeout per request, not three.
            return self.get_response(request)
        path = request.get_full_path()
        # A malformed entry (say, from another version of the code) is a miss.
        if hit := store.get_page(scope, stamp, path):
            body, content_type, _ = hit
            return HttpResponse(body, content_type=content_type)
        response = self.get_response(request)
        if response.status_code == HTTPStatus.OK and not response.streaming:
            store.set_page(scope, stamp, path, response.content, response["Content-Type"], {})
        return response

    def _scope(self, request: HttpRequest) -> str | None:
        if request.method != "GET" or not store.enabled():
            return None
        try:
            match = resolve(request.path_info)
        except Resolver404:
            return None
        try:
            return routes.scope(match, request)
        except Exception:
            # Not a cache fault: the view answers this request its own way.
            return None
