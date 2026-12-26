import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any

import httpx
from django.conf import settings

from server.videos.models import Video

BASE_URL = "https://www.googleapis.com/youtube/v3/"
TIMEOUT = 10
UNEXPECTED = "unexpected response from YouTube"
BATCH = 50
DURATION = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")


class YouTubeError(Exception):
    pass


@dataclass(frozen=True)
class YouTubeVideo:
    youtube_id: str
    title: str
    channel_id: str
    status: str
    scheduled_start: datetime | None
    actual_start: datetime | None
    actual_end: datetime | None
    published_at: datetime | None
    duration_s: int | None
    private: bool  # unlisted is fine: a director may paste one


def _get(client: httpx.Client, path: str, **params: str | int) -> dict[str, Any]:
    # The key goes in a header, not the URL, so request logs and breadcrumbs never hold it.
    try:
        response = client.get(
            BASE_URL + path,
            params=params,
            headers={"X-Goog-Api-Key": settings.YOUTUBE_API_KEY},
            timeout=TIMEOUT,
        )
    except httpx.HTTPError as e:
        raise YouTubeError(f"YouTube request failed: {type(e).__name__}") from None
    try:
        data = response.json()
    except ValueError:
        data = None
    if response.status_code != HTTPStatus.OK or not isinstance(data, dict):
        message = ""
        if isinstance(data, dict):
            error = data.get("error")
            message = error.get("message", "") if isinstance(error, dict) else ""
        raise YouTubeError(f"YouTube returned {response.status_code}: {message}")
    return data


@contextmanager
def _session(client: httpx.Client | None) -> Iterator[httpx.Client]:
    if client:
        yield client
    else:
        with httpx.Client() as own:
            yield own


def upload_ids(
    channel_id: str, pages: int | None = 1, client: httpx.Client | None = None
) -> list[str]:
    with _session(client) as c:
        try:
            return _upload_ids(c, channel_id, pages)
        except (KeyError, TypeError, ValueError, AttributeError):
            raise YouTubeError(UNEXPECTED) from None


def _upload_ids(client: httpx.Client, channel_id: str, pages: int | None) -> list[str]:
    playlist = "UU" + channel_id.removeprefix("UC")
    ids: list[str] = []
    token = None
    fetched = 0
    while pages is None or fetched < pages:
        params: dict[str, str | int] = {
            "part": "contentDetails",
            "playlistId": playlist,
            "maxResults": BATCH,
        }
        if token:
            params["pageToken"] = token
        data = _get(client, "playlistItems", **params)
        for item in data.get("items", []):
            video_id = item.get("contentDetails", {}).get("videoId")
            if video_id:
                ids.append(video_id)
        fetched += 1
        token = data.get("nextPageToken")
        if not token:
            break
    return ids


def _time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def _duration(value: str | None) -> int | None:
    match = DURATION.match(value or "")
    if not match:
        return None
    d, h, m, s = (int(g or 0) for g in match.groups())
    return (d * 86400 + h * 3600 + m * 60 + s) or None


def _video(item: dict[str, Any]) -> YouTubeVideo:
    snippet = item.get("snippet", {})
    live = item.get("liveStreamingDetails", {})
    broadcast = snippet.get("liveBroadcastContent")
    if broadcast == "upcoming":
        status = Video.Status.UPCOMING
    elif broadcast == "live":
        status = Video.Status.LIVE
    elif live.get("actualEndTime"):
        status = Video.Status.COMPLETED
    else:
        status = Video.Status.VIDEO
    return YouTubeVideo(
        youtube_id=item["id"],
        title=snippet.get("title", ""),
        channel_id=snippet.get("channelId", ""),
        status=status.value,
        scheduled_start=_time(live.get("scheduledStartTime")),
        actual_start=_time(live.get("actualStartTime")),
        actual_end=_time(live.get("actualEndTime")),
        published_at=_time(snippet.get("publishedAt")),
        duration_s=_duration(item.get("contentDetails", {}).get("duration")),
        private=item.get("status", {}).get("privacyStatus", "private") == "private",
    )


def videos(ids: list[str], client: httpx.Client | None = None) -> list[YouTubeVideo]:
    with _session(client) as c:
        try:
            return _videos(c, ids)
        except (KeyError, TypeError, ValueError, AttributeError):
            raise YouTubeError(UNEXPECTED) from None


def _videos(client: httpx.Client, ids: list[str]) -> list[YouTubeVideo]:
    found: list[YouTubeVideo] = []
    for i in range(0, len(ids), BATCH):
        data = _get(
            client,
            "videos",
            part="snippet,contentDetails,liveStreamingDetails,status",
            id=",".join(ids[i : i + BATCH]),
        )
        found += [_video(item) for item in data.get("items", [])]
    return found
