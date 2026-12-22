import time
import uuid
from collections.abc import Iterable
from http import HTTPStatus
from typing import Any, Literal, TypeVar

from django.conf import settings
from pydantic import BaseModel, ValidationError

from server.ai.limits import over_global_limit
from server.ai.models import AISuggestion
from server.ai.sanitize import Sanitizer
from server.core.models import User
from server.ticket.models import Ticket

USER_AGENT = "india-ultimate-hub/1.0"
USAGE_SECONDS = 60
MODELS_SECONDS = 24 * 60 * 60
LOOKUP_TIMEOUT = 3
FAILURE_SECONDS = 60
STOP_AT = {"helper": 60, "agent": 90}

T = TypeVar("T", bound=BaseModel)
_cache: dict[str, tuple[float, Any]] = {}


class AIUnavailable(Exception):  # noqa: N818
    pass


def forget_cached() -> None:
    _cache.clear()


def enabled() -> bool:
    return bool(settings.AI_ENABLED and settings.OPENCODE_GO_API_KEY)


def headers(session_id: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {settings.OPENCODE_GO_API_KEY}",
        "User-Agent": USER_AGENT,
        "x-opencode-session": session_id,
    }


def _fetch(path: str, key: str, ttl: float) -> Any:
    """JSON at `path`, cached for `ttl` seconds. A failed read is remembered for a minute and a stale copy outlives it."""
    cached = _cache.get(key)
    if cached and time.monotonic() - cached[0] < ttl:
        return cached[1]
    import httpx

    try:
        response = httpx.get(
            f"{settings.OPENCODE_GO_BASE_URL}{path}",
            headers=headers(f"hub-{uuid.uuid4()}"),
            timeout=LOOKUP_TIMEOUT,
        )
        if response.status_code != HTTPStatus.OK:
            raise ValueError(response.status_code)
        data = response.json()
    except (httpx.HTTPError, ValueError):
        data = cached[1] if cached else None
        _cache[key] = (time.monotonic() - ttl + FAILURE_SECONDS, data)
        return data
    _cache[key] = (time.monotonic(), data)
    return data


def budget_allows(priority: Literal["helper", "agent"]) -> bool:
    try:
        meters = _fetch("/usage", "usage", USAGE_SECONDS)["usage"].values()
    except (KeyError, TypeError, AttributeError):
        return True
    for meter in meters:
        try:
            if (
                meter.get("status") == "rate-limited"
                or float(meter["percent"]) >= STOP_AT[priority]
            ):
                return False
        except (KeyError, TypeError, AttributeError, ValueError):
            continue
    return True


def model_trains(model: str, unknown: bool = True) -> bool:
    """Whether the model trains on our data; `unknown` is the answer when the list says nothing."""
    try:
        listed = {item["id"]: item for item in _fetch("/models", "models", MODELS_SECONDS)["data"]}
        training = (listed[model].get("go") or {}).get("training")
        return unknown if training is None else bool(training)
    except (KeyError, TypeError, AttributeError):
        return unknown


def complete_json(
    *,
    kind: str,
    user: User | None,
    ticket: Ticket | None,
    system: str,
    prompt: str,
    output: type[T],
    timeout: float,
    max_tokens: int = 800,
    people: Iterable[User] = (),
    priority: Literal["helper", "agent"] = "helper",
    markup: bool = False,
) -> tuple[T, AISuggestion]:
    if not enabled():
        raise AIUnavailable("off")
    if over_global_limit() or not budget_allows(priority):
        raise AIUnavailable("busy")
    if model_trains(settings.AI_MODEL):
        raise AIUnavailable("off")
    row = AISuggestion(user=user, kind=kind, ticket=ticket, model=settings.AI_MODEL)
    sanitizer = Sanitizer([user, ticket.created_by if ticket else None, *people])
    system, prompt = sanitizer.protect(system), sanitizer.protect(prompt, markup=markup)
    if sanitizer.leaks(system) or sanitizer.leaks(prompt, markup=markup):
        row.status = AISuggestion.Status.BLOCKED
        row.save()
        raise AIUnavailable("blocked_pii")
    body = {
        "model": settings.AI_MODEL,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": kind, "strict": True, "schema": output.model_json_schema()},
        },
    }
    import httpx

    start = time.monotonic()
    try:
        response = httpx.post(
            f"{settings.OPENCODE_GO_BASE_URL}/chat/completions",
            json=body,
            headers=headers(f"hub-{uuid.uuid4()}"),
            timeout=timeout,
        )
        row.latency_ms = int((time.monotonic() - start) * 1000)
        if response.status_code != HTTPStatus.OK:
            raise AIUnavailable(f"model returned {response.status_code}")
        data = response.json()
        usage = data.get("usage") or {}
        row.prompt_tokens = usage.get("prompt_tokens") or 0
        row.completion_tokens = usage.get("completion_tokens") or 0
        row.allowance = float((usage.get("opencode") or {}).get("allowance") or 0)
        parsed = output.model_validate_json(data["choices"][0]["message"]["content"])
        result = output.model_validate(sanitizer.restore_data(parsed.model_dump()))
    except (
        httpx.HTTPError,
        ValidationError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
    ) as error:
        row.status = AISuggestion.Status.FAILED
        row.save()
        raise AIUnavailable(str(error)) from error
    except AIUnavailable:
        row.status = AISuggestion.Status.FAILED
        row.save()
        raise
    row.status = AISuggestion.Status.OK
    row.save()
    return result, row
