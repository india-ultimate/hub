import fcntl
import os
import struct
from pathlib import Path
from typing import Any

from prometheus_client import multiprocess
from prometheus_client.mmap_dict import MmapedDict


def child_exit(server: Any, worker: Any) -> None:
    # Workers are recycled (max-requests): a gone one's live gauges would
    # otherwise be reported forever.
    try:
        multiprocess.mark_process_dead(worker.pid)
        fold_into_archive(worker.pid)
    except Exception:
        # Raising here would stop the master and every worker with it.
        server.log.exception("Could not tidy worker %s's metrics files", worker.pid)


def fold_into_archive(pid: int) -> None:
    """Add a gone worker's counters and histograms to one file per type, then drop its files.

    Otherwise every scrape reads one more set of files per recycle, all day.
    """
    folder = Path(os.environ["PROMETHEUS_MULTIPROC_DIR"])
    # deploy/metrics.py scrapes under the same lock, so it never sees a worker
    # counted twice or not at all: either would read as a counter reset.
    with (folder / "archive.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for kind in ("counter", "histogram", "summary"):
            gone = folder / f"{kind}_{pid}.db"
            if not gone.exists():
                continue
            try:
                values = list(MmapedDict.read_all_values_from_file(str(gone)))
            except (struct.error, RuntimeError):  # unreadable, e.g. killed while writing
                values = []
            archive = MmapedDict(str(folder / f"{kind}_archive.db"))
            try:
                for key, value, timestamp, _ in values:
                    total, _ = archive.read_value(key)
                    archive.write_value(key, total + value, timestamp)
            finally:
                archive.close()
            gone.unlink()
