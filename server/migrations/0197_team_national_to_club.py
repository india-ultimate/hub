from typing import Any

from django.db import migrations, models


def national_to_club(apps: Any, schema_editor: Any) -> None:
    Team = apps.get_model("server", "Team")
    Team.objects.filter(category="National").update(category="Club")


class Migration(migrations.Migration):
    dependencies = [
        ("server", "0196_tournament_seeded"),
    ]

    operations = [
        migrations.RunPython(national_to_club, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="team",
            name="category",
            field=models.CharField(
                choices=[
                    ("Club", "Club"),
                    ("College", "College"),
                    ("School", "School"),
                    ("State", "State"),
                ],
                default="Club",
                max_length=25,
            ),
        ),
    ]
