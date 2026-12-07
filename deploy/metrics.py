"""Serves an app machine's Prometheus metrics to Fly's scraper (fly.toml [metrics]).

Each gunicorn worker counts on its own, so prometheus_client's multiprocess
mode has every worker write to PROMETHEUS_MULTIPROC_DIR, and this adds them
up. Kept apart from Django, a scrape needs no Host header or HTTPS and takes
no gunicorn thread.
"""

import fcntl
import os
from collections.abc import Iterator
from pathlib import Path

from prometheus_client import CollectorRegistry, start_http_server
from prometheus_client.metrics_core import Metric
from prometheus_client.multiprocess import MultiProcessCollector

FOLDER = Path(os.environ["PROMETHEUS_MULTIPROC_DIR"])


class Collector:
    """Reads the workers' files while gunicorn.conf.py isn't folding a gone one in."""

    def __init__(self) -> None:
        self.files = MultiProcessCollector(None, str(FOLDER))

    def collect(self) -> Iterator[Metric]:
        with (FOLDER / "archive.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            return iter(list(self.files.collect()))


registry = CollectorRegistry()
registry.register(Collector())
# "::" for Fly's private network, which is IPv6.
_, thread = start_http_server(int(os.environ.get("METRICS_PORT", "9091")), "::", registry)
thread.join()
