from django.contrib import admin

from server.videos.models import Video, YouTubeChannel


@admin.register(YouTubeChannel)
class YouTubeChannelAdmin(admin.ModelAdmin[YouTubeChannel]):
    list_display = ["name", "channel_id", "active"]
    search_fields = ["name", "channel_id"]


@admin.register(Video)
class VideoAdmin(admin.ModelAdmin[Video]):
    list_display = ["title", "kind", "status", "tournament", "event", "squad", "hidden"]
    list_filter = ["kind", "team_india", "status", "hidden"]
    search_fields = ["title", "youtube_id", "event_name", "opponent"]
    raw_id_fields = ["tournament", "event", "teams", "squad"]
