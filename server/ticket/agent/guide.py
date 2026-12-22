"""The guide to how Hub works, which the ticket agent answers from and cites."""

import functools
import re
from dataclasses import dataclass
from pathlib import Path

GUIDE = Path(__file__).with_name("guide.md")
COMMENT = re.compile(r"[ \t]*<!--.*?-->", re.DOTALL)
HEADING = re.compile(r"^## (.+?) \{#([a-z-]+) (/\S*)\}$", re.MULTILINE)


@dataclass(frozen=True)
class GuideSection:
    id: str
    title: str
    url: str
    text: str


@functools.cache
def guide_sections() -> dict[str, GuideSection]:
    """The guide's sections by id, without its notes to editors."""
    parts = HEADING.split(COMMENT.sub("", GUIDE.read_text(encoding="utf-8")))
    return {
        key: GuideSection(key, title, url, text.strip())
        for title, key, url, text in zip(
            parts[1::4], parts[2::4], parts[3::4], parts[4::4], strict=True
        )
    }


def guide_prompt() -> str:
    """Every section under its id, for the system prompt."""
    return "\n\n".join(
        f"## {s.title} {{#{s.id} {s.url}}}\n{s.text}" for s in guide_sections().values()
    )
