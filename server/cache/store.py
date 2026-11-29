"""Redis access for the page cache, and for libraries that keep notes in the cache.

Knows nothing about URLs, views or models. Every call fails open.
"""

import logging
import os
import time
from collections.abc import Callable, Iterable
from typing import Any, TypeVar, cast

from django.core.cache import cache, caches
from django.core.cache.backends.dummy import DummyCache
from django.db import transaction
from prometheus_client import Counter

from server.utils import today

log = logging.getLogger("server.cache")
T = TypeVar("T")

TTL = 60 * 60
# A slug can come back under another row, so its lookup is dropped when the slug goes.
LOOKUP_TTL = 60 * 60
# A match never changes tournament, so its lookup can last.
MATCH_LOOKUP_TTL = 24 * 60 * 60
EPOCH = "tepoch"
EPOCH_BUMPS = Counter(
    "hub_cache_epoch_bumps_total", "Cached pages made stale by an unhooked write", ["table"]
)
PAUSE = 5
# The scope of the tournament lists, versioned like a tournament.
ALL = "all"

# A page stored by an older build is a miss for this one.
BUILD = os.environ.get("FLY_IMAGE_REF", "")

_state = {"down_until": 0.0, "missed": False}
# Lookup keys whose delete never reached Redis.
_lost: set[str] = set()


def reset() -> None:
    _state["down_until"] = 0.0
    _state["missed"] = False
    _lost.clear()


def configured() -> bool:
    # `cache` is a proxy that isinstance() can't see through.
    return not isinstance(caches["default"], DummyCache)


def paused() -> bool:
    return configured() and time.monotonic() < _state["down_until"]


def enabled() -> bool:
    return configured() and not paused()


def miss(key: str | None = None) -> None:
    """Note a write that never reached Redis, for `heal`."""
    _state["missed"] = True
    if key:
        _lost.add(key)


def missed() -> bool:
    return bool(_state["missed"])


def idle() -> bool:
    """True when a write needs no refresh: no cache, or a paused one, which `heal` makes up for."""
    if paused():
        miss()
    return not enabled()


def heal() -> None:
    """After a missed write, make every cached page stale again and drop the lost lookups.

    The flag is cleared before the set and restored if it fails, so a miss is never lost.
    """
    if not _state["missed"] or paused():
        return
    keys = list(_lost)
    _state["missed"] = False
    _lost.clear()

    def go() -> bool:
        cache.set(EPOCH, time.time_ns(), None)
        if keys:
            cache.delete_many(keys)
        return True

    if not safe(go, False):
        _state["missed"] = True
        _lost.update(keys)


def _write(call: Callable[[], object], key: str | None = None) -> bool:
    """Run a write to Redis; one that doesn't land is remembered."""

    def go() -> bool:
        call()
        return True

    if safe(go, False):
        return True
    miss(key)
    return False


def safe(call: Callable[[], T], default: T) -> T:
    if time.monotonic() < _state["down_until"]:
        return default
    try:
        return call()
    except Exception:
        # One slow or dead cache costs one timeout per process per PAUSE, not one per call.
        _state["down_until"] = time.monotonic() + PAUSE
        log.warning("Cache unavailable", exc_info=True)
        return default


def get_or_set(key: str, build: Callable[[], T], ttl: int) -> T:
    """The cached value, or else `build()`, stored for `ttl`. Only `build` can raise."""
    found = safe(lambda: cache.get(key), None)
    if found is None:
        found = build()
        safe(lambda: cache.set(key, found, ttl), None)
    return cast("T", found)


class FailOpenCache:
    """The cache for a library that calls it directly, failing open like the rest of Hub."""

    def get(self, key: str, default: Any = None) -> Any:
        return safe(lambda: cache.get(key, default), default)

    def set(self, key: str, value: Any, timeout: int | None = None) -> None:
        safe(lambda: cache.set(key, value, timeout), None)


def _version_key(scope: str) -> str:
    return f"tver:{scope}"


def stamp(scope: str) -> str | None:
    """What a page's key is built from, or None if the cache is down.

    A new build, scope version, epoch or IST day each make every older page a miss.
    """
    version_key = _version_key(scope)

    def read() -> str:
        found = cache.get_many([version_key, EPOCH])
        return f"{found.get(version_key, 0)}:{found.get(EPOCH, 0)}:{today().isoformat()}:{BUILD}"

    return safe(read, None)


def versions(scopes: Iterable[str]) -> dict[str, Any] | None:
    """Each scope's version, 0 if never bumped, or None if the cache is down."""
    keys = {s: _version_key(s) for s in scopes}

    def read() -> dict[str, Any]:
        found = cache.get_many(list(keys.values()))
        return {s: found.get(k, 0) for s, k in keys.items()}

    return safe(read, None)


def bump(scope: str) -> None:
    """Make every cached page of the scope stale, once committed."""
    if not configured():
        return

    def go() -> None:
        # A version only has to change, so one set does it.
        _write(lambda: cache.set(_version_key(scope), time.time_ns(), None))

    transaction.on_commit(go)


def bump_epoch(table: str) -> None:
    """Make every cached page stale, once committed, for a write no hook covers."""
    if not configured():
        return

    def go() -> None:
        if _write(lambda: cache.set(EPOCH, time.time_ns(), None)):
            EPOCH_BUMPS.labels(table=table).inc()
            log.info("Cached pages made stale by a write to %s", table)

    transaction.on_commit(go)


def _page_key(scope: str, stamp: str, path: str) -> str:
    return f"page:{scope}:{stamp}:{path}"


def get_page(scope: str, stamp: str, path: str) -> tuple[bytes, str, dict[str, Any]] | None:
    """The stored body, content type and deps, or None."""
    key = _page_key(scope, stamp, path)
    match safe(lambda: cache.get(key), None):
        case (bytes() as body, str() as content_type, dict() as deps):
            return body, content_type, deps
    return None


def set_page(
    scope: str,
    stamp: str,
    path: str,
    body: bytes,
    content_type: str,
    deps: dict[str, Any],
) -> None:
    key = _page_key(scope, stamp, path)
    entry = (body, content_type, deps)
    safe(lambda: cache.set(key, entry, TTL), None)


def _looked_up(key: str, ttl: int, find: Callable[[], int | None]) -> str | None:
    found = safe(lambda: cache.get(key), None)
    if found is None:
        tid = find()  # The database's errors are the view's to report, not a cache outage.
        if tid is None:
            return None
        found = str(tid)
        safe(lambda: cache.set(key, found, ttl), None)
    return str(found)


def match_tournament(match_id: str, find: Callable[[], int | None]) -> str | None:
    """The match's tournament id, from the cache or else `find`. Only `find` can raise."""
    return _looked_up(f"tmatch:{match_id}", MATCH_LOOKUP_TTL, find)


def tournament_slug_key(slug: str) -> str:
    return f"tslug:{slug}"


def player_slug_key(slug: str) -> str:
    return f"pslug:{slug}"


def slug_tournament(slug: str, find: Callable[[], int | None]) -> str | None:
    """The slug's tournament id, from the cache or else `find`. Only `find` can raise."""
    return _looked_up(tournament_slug_key(slug), LOOKUP_TTL, find)


def player_by_slug(slug: str, find: Callable[[], int | None]) -> str | None:
    """The slug's player id, from the cache or else `find`. Only `find` can raise."""
    return _looked_up(player_slug_key(slug), LOOKUP_TTL, find)


def forget_lookup(key: str) -> None:
    """Drop a lookup once committed, so a slug that goes can't point at its old row."""
    if not configured():
        return
    transaction.on_commit(lambda: _write(lambda: cache.delete(key), key))
