import re
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any

import httpx
from django.conf import settings

from server.videos.models import Video

BASE_URL = "https://www.googleapis.com/youtube/v3/"
TIMEOUT = 10
BATCH = 50
DURATION = re.compile(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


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
    public: bool


def _get(client: httpx.Client, path: str, **params: str | int) -> dict[str, Any]:
    # Errors carry the status and YouTube's message, never the URL (it holds the key).
    try:
        response = client.get(
            BASE_URL + path,
            params={**params, "key": settings.YOUTUBE_API_KEY},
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
            message = (data.get("error") or {}).get("message", "")
        raise YouTubeError(f"YouTube returned {response.status_code}: {message}")
    return data


def upload_ids(
    channel_id: str, pages: int | None = 1, client: httpx.Client | None = None
) -> list[str]:
    client = client or httpx.Client()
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
        ids += [i["contentDetails"]["videoId"] for i in data.get("items", [])]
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
    if not match or not any(match.groups()):
        return None
    h, m, s = (int(g or 0) for g in match.groups())
    return h * 3600 + m * 60 + s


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
        public=item.get("status", {}).get("privacyStatus") == "public",
    )


def videos(ids: list[str], client: httpx.Client | None = None) -> list[YouTubeVideo]:
    client = client or httpx.Client()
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
