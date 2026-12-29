from typing import Any

from django.db import migrations, models
from django.db.models import Q


def flag_national_team_videos(apps: Any, schema_editor: Any) -> None:
    """A video with a squad or an opponent is a Team India game."""
    Video = apps.get_model("server", "Video")
    Video.objects.filter(Q(squad__isnull=False) | ~Q(opponent="")).update(team_india=True)


class Migration(migrations.Migration):

    dependencies = [
        ("server", "0230_video_tags"),
    ]

    operations = [
        migrations.AddField(
            model_name="video",
            name="team_india",
            field=models.BooleanField(
                default=False,
                help_text="A Team India game, feature or talk. Always on with a squad or an opponent.",
            ),
        ),
        migrations.RunPython(flag_national_team_videos, migrations.RunPython.noop),
    ]
