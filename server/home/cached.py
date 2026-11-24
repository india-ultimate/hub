from collections.abc import Callable
from typing import TypeVar, cast

from django.core.cache import cache

from server.cache.store import safe

T = TypeVar("T")
LOCK_SECONDS = 60


def cached(key: str, build: Callable[[], T], ttl: int) -> T:
    """The fresh value, or the one request that wins the lock rebuilds while the rest serve the last."""
    found = safe(lambda: cache.get(key), None)
    if found is not None:
        return cast("T", found)
    if not safe(lambda: cache.add(f"{key}:lock", 1, LOCK_SECONDS), True):
        last = safe(lambda: cache.get(f"{key}:last"), None)
        if last is not None:
            return cast("T", last)
    value = build()
    safe(lambda: cache.set(key, value, ttl), None)
    safe(lambda: cache.set(f"{key}:last", value, None), None)
    return value
