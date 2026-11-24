from typing import Any

import requests

CONTRIBUTORS_URL = "https://api.github.com/repos/india-ultimate/hub/contributors?per_page=100"

AI_CONTRIBUTOR_LOGINS = frozenset(
    {
        "claude",
        "copilot",
        "copilot-swe-agent",
        "devin-ai-integration",
        "cursoragent",
        "codex",
        "openai-codex",
        "chatgpt-codex-connector",
        "google-labs-jules",
        "sweep-ai",
        "coderabbitai",
    }
)


def is_human(contributor: dict[str, Any]) -> bool:
    login = contributor["login"].lower()
    return (
        contributor["type"] == "User"
        and not login.endswith("[bot]")
        and login not in AI_CONTRIBUTOR_LOGINS
    )


def get_json(url: str) -> Any:
    response = requests.get(url, timeout=5)
    response.raise_for_status()
    return response.json()


def fetch_contributors() -> tuple[list[dict[str, Any]], bool]:
    """The people, and whether every profile name was fetched."""
    listing = get_json(CONTRIBUTORS_URL)
    if not isinstance(listing, list):
        raise ValueError(listing)
    people = []
    complete = True
    for listed in listing:
        if not is_human(listed):
            continue
        try:
            name = get_json(listed["url"]).get("name")
        except (requests.RequestException, ValueError, AttributeError):
            name = None
            complete = False
        people.append(
            {
                "login": listed["login"],
                "name": name,
                "avatar_url": listed["avatar_url"],
                "html_url": listed["html_url"],
            }
        )
    return people, complete
