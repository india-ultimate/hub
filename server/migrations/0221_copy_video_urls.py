from typing import Any

from django.db import migrations

# India Ultimate's channel: its streams and uploads are listed as match videos.
INDIA_ULTIMATE = {"channel_id": "UCuzS5hNH7SOHI_a91DqNYFQ", "name": "India Ultimate"}


def copy_video_urls(apps: Any, schema_editor: Any) -> None:
    from server.videos.models import youtube_id_from_url

    Match = apps.get_model("server", "Match")
    Video = apps.get_model("server", "Video")
    VideoLink = apps.get_model("server", "VideoLink")
    YouTubeChannel = apps.get_model("server", "YouTubeChannel")
    YouTubeChannel.objects.get_or_create(
        channel_id=INDIA_ULTIMATE["channel_id"], defaults={"name": INDIA_ULTIMATE["name"]}
    )
    for match in Match.objects.exclude(video_url__isnull=True).exclude(video_url="").iterator():
        url = match.video_url.strip()
        if not url:
            continue
        youtube_id = youtube_id_from_url(url)
        key = {"youtube_id": youtube_id} if youtube_id else {"url": url}
        video, _ = Video.objects.get_or_create(
            **key, defaults={"tournament_id": match.tournament_id}
        )
        VideoLink.objects.get_or_create(video=video, match=match, defaults={"source": "director"})


class Migration(migrations.Migration):
    dependencies = [("server", "0220_videos")]
    operations = [migrations.RunPython(copy_video_urls, migrations.RunPython.noop)]
