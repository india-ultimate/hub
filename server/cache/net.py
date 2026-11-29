"""A write to a watched table that no hook covered makes every cached page stale.

Hooks bump precisely; this sees every statement on the connection, so a
`QuerySet.update`, a `bulk_create`, raw SQL or code not written yet can't leave
a cached page stale.
"""

import logging
import re
import threading
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from typing import Any

from django.core.signals import request_finished, request_started
from django.db import connections, transaction
from django.db.backends.signals import connection_created
from django.db.models import Model

from server.cache import store

log = logging.getLogger("server.cache")

_NAME = r"""[`"\[]?\w+[`"\]]?"""
_TABLE = rf"(?:{_NAME}\s*\.\s*)?({_NAME})"
_VERB = r"(?:INSERT\s+(?:OR\s+\w+\s+)?INTO|UPDATE(?:\s+OR\s+\w+)?|DELETE\s+FROM|REPLACE\s+INTO)"
_WRITE = re.compile(rf"\s*{_VERB}\s+{_TABLE}", re.I)
# Inside a WITH the write follows its CTEs; `FOR [NO KEY] UPDATE` is a lock, not a write.
_CTE_WRITE = re.compile(rf"(?<!\bFOR )(?<!\bKEY )\b{_VERB}\s+{_TABLE}", re.I)

_watched: set[str] = set()
_local = threading.local()


def written_table(sql: str) -> str | None:
    """The table an INSERT, UPDATE, DELETE or REPLACE writes, lowercased, else None."""
    found = (_CTE_WRITE.search if sql.lstrip()[:5].upper() == "WITH " else _WRITE.match)(sql)
    return found.group(1).strip('`"[]').lower() if found else None


def watch(models: Iterable[type[Model]], unread: Iterable[type[Model]] = ()) -> None:
    """Watch the models' tables and their m2m tables, except `unread` ones no cached page reads."""
    for model in models:
        _watched.add(model._meta.db_table)
        for field in model._meta.many_to_many:
            _watched.add(field.remote_field.through._meta.db_table)  # type: ignore[union-attr]
    _watched.difference_update(m._meta.db_table for m in unread)


def watched_tables() -> frozenset[str]:
    return frozenset(_watched)


def _state() -> threading.local:
    if not hasattr(_local, "covers"):
        _local.covers = Counter()
        _local.pending = {}
    return _local


def _enter(table: str) -> None:
    _state().covers[table] += 1


def _exit(table: str) -> None:
    covers = _state().covers
    if covers[table] > 1:
        covers[table] -= 1
    else:
        covers.pop(table, None)


@contextmanager
def covered(*models: type[Model]) -> Iterator[None]:
    """For a bypass write that bumps precisely itself."""
    tables = [m._meta.db_table for m in models]
    for table in tables:
        _enter(table)
    try:
        yield
    finally:
        for table in tables:
            _exit(table)


def on_pre(sender: type[Model], **kwargs: Any) -> None:
    if store.paused():
        store.miss()  # The hooks' bumps are about to go nowhere.
    if not kwargs.get("raw"):  # No hook runs for a raw save, so the net must see it.
        _enter(sender._meta.db_table)


def on_post(sender: type[Model], **kwargs: Any) -> None:
    if not kwargs.get("raw"):
        _exit(sender._meta.db_table)


def on_m2m(sender: type[Model], action: str, **kwargs: Any) -> None:
    (on_pre if action.startswith("pre_") else on_post)(sender)


def _bump(connection: Any, table: str) -> None:
    """Once per table per transaction.

    The marker is a second on-commit callback: it is gone from the connection
    when the transaction (or the savepoint holding it) rolls back, and it
    clears itself when it runs, so no state outlives its transaction.
    """
    pending: dict[tuple[str, str], Callable[[], None]] = _state().pending
    key = (connection.alias, table)
    marker = pending.get(key)
    if marker and any(callback is marker for _, callback, _ in connection.run_on_commit):
        return
    store.bump_epoch(table)

    def done() -> None:
        pending.pop(key, None)

    pending[key] = done
    transaction.on_commit(done, using=connection.alias)


def _wrapper(
    execute: Callable[..., Any], sql: str, params: Any, many: bool, context: dict[str, Any]
) -> Any:
    table = None
    uncovered = False
    try:
        table = written_table(sql)
        uncovered = table in _watched and not _state().covers.get(table)
    except Exception:  # A write must never fail for the cache.
        log.warning("The cache net couldn't inspect a statement", exc_info=True)
    try:
        result = execute(sql, params, many, context)
    except BaseException:
        # The write failed, so its post hook will never run to exit the cover.
        if table:
            _state().covers.pop(table, None)
        raise
    # After the write: in autocommit the bump runs at once, and must follow the row change.
    if uncovered and table:
        try:
            _bump(context["connection"], table)
        except Exception:
            log.warning("The cache net couldn't bump the epoch", exc_info=True)
    return result


def _wrap(connection: Any) -> None:
    if _wrapper not in connection.execute_wrappers:
        connection.execute_wrappers.append(_wrapper)


def _on_connection_created(connection: Any, **kwargs: Any) -> None:
    _wrap(connection)


def forget_covers(**kwargs: Any) -> None:
    """For a loop with no requests: a save that raised between its hooks never exits its cover."""
    _state().covers.clear()


def install() -> None:
    connection_created.connect(_on_connection_created, dispatch_uid="cache_net")
    request_started.connect(forget_covers, dispatch_uid="cache_net")
    request_finished.connect(forget_covers, dispatch_uid="cache_net")
    for connection in connections.all(initialized_only=True):
        _wrap(connection)
