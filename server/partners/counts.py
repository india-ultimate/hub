import datetime
import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import F, Model
from django.http import HttpRequest
from django.utils.timezone import now

from server.core.otp import client_ip
from server.receipts.money import india_date

_BOTS = re.compile(
    r"bot|crawl|spider|slurp|preview|facebookexternalhit|whatsapp|headless|curl|wget|python-requests",
    re.IGNORECASE,
)


# ponytail: a fixed cap per address, since carrier NAT puts many phones behind one
# address; per-device signals would let the cap go lower.
PER_ADDRESS = 300


def allowed(request: HttpRequest, *key: object) -> bool:
    """Whether this address may add another count to the day's total for `key`."""
    name = ":".join(["partners", client_ip(request), *map(str, key), str(today())])
    try:
        cache.add(name, 0, 60 * 60 * 24)
        return cache.incr(name) <= PER_ADDRESS
    except Exception:  # No cache (or a dummy one): count, as before.
        return True


def today() -> datetime.date:
    return india_date(now())


def bump(model: type[Model], **key: Any) -> None:
    """Add one to the day's row, creating it on the first count."""
    rows = model._default_manager.filter(**key)
    if rows.update(count=F("count") + 1):
        return
    try:
        with transaction.atomic():
            model._default_manager.create(**key, count=1)
    except IntegrityError:
        rows.update(count=F("count") + 1)


def is_bot(request: HttpRequest) -> bool:
    if request.method == "HEAD":
        return True
    purpose = f"{request.headers.get('Sec-Purpose', '')} {request.headers.get('Purpose', '')}"
    if "prefetch" in purpose.lower():
        return True
    agent = request.headers.get("User-Agent", "")
    return not agent or bool(_BOTS.search(agent))


def with_utm(url: str, campaign: str) -> str:
    parts = urlsplit(url)
    query = parse_qsl(parts.query, keep_blank_values=True)
    have = {key for key, _ in query}
    utm = {"utm_source": "indiaultimate_hub", "utm_medium": "partner", "utm_campaign": campaign}
    query += [(key, value) for key, value in utm.items() if key not in have]
    return urlunsplit(parts._replace(query=urlencode(query)))
