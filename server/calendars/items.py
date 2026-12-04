import datetime
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Item:
    uid: str
    kind: str
    title: str
    start: datetime.date | datetime.datetime
    end: datetime.date | datetime.datetime | None
    wall_clock: bool
    link: str
    mine: bool = False
    location: str = ""
    description: str = ""
    extra: dict[str, Any] = field(default_factory=dict)
