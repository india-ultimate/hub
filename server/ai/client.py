import json
import time
from http import HTTPStatus
from typing import Any

from django.conf import settings

from server.ai.limits import over_global_limit
from server.ai.models import AISuggestion
from server.core.models import User
from server.ticket.models import Ticket

URL = "https://openrouter.ai/api/v1/chat/completions"


class AIUnavailable(Exception):  # noqa: N818
    pass


def enabled() -> bool:
    return bool(settings.AI_ENABLED and settings.OPENROUTER_API_KEY)


def complete(
    *,
    kind: str,
    user: User | None,
    ticket: Ticket | None,
    system: str,
    prompt: str,
    schema_name: str,
    schema: dict[str, Any],
    timeout: float,
    max_tokens: int = 800,
) -> tuple[dict[str, Any], AISuggestion]:
    if not enabled() or over_global_limit():
        raise AIUnavailable("AI is off or over its daily limit")
    body = {
        "model": settings.AI_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "max_tokens": max_tokens,
        "provider": {"zdr": True, "data_collection": "deny", "require_parameters": True},
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": schema_name, "strict": True, "schema": schema},
        },
    }
    headers = {
        "Authorization": f"Bearer {settings.OPENROUTER_API_KEY}",
        "HTTP-Referer": settings.PUBLIC_URL,
        "X-OpenRouter-Title": "India Ultimate Hub",
    }
    import httpx

    row = AISuggestion(user=user, kind=kind, ticket=ticket, model=settings.AI_MODEL)
    start = time.monotonic()
    try:
        response = httpx.post(URL, json=body, headers=headers, timeout=timeout)
        row.latency_ms = int((time.monotonic() - start) * 1000)
        if response.status_code != HTTPStatus.OK:
            raise AIUnavailable(f"model returned {response.status_code}")
        data = response.json()
        usage = data.get("usage") or {}
        row.prompt_tokens = usage.get("prompt_tokens") or 0
        row.completion_tokens = usage.get("completion_tokens") or 0
        result = json.loads(data["choices"][0]["message"]["content"])
        if not isinstance(result, dict) or not set(schema.get("required", [])) <= result.keys():
            raise AIUnavailable("reply does not match the schema")
    except (
        httpx.HTTPError,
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
