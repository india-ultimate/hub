# Release two of #655: drop the columns 0224 took out of Django's state. The
# release that 0224 shipped in no longer reads them.
#
# RemoveField needs each field in the state it removes it from, so the fields
# come back into a throwaway state just for these database operations. The
# outer state never changes. The fields are as 0224 left them, database
# defaults included, so rolling back gives release one columns it can insert
# without.

from typing import Any

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

FIELDS: list[tuple[str, str, "models.Field[Any, Any]"]] = [
    ("player", "sponsored", models.BooleanField(default=False, db_default=False)),
    (
        "subscription",
        "subscription_number",
        models.CharField(blank=True, max_length=20, null=True, unique=True),
    ),
    ("subscription", "is_annual", models.BooleanField(blank=True, null=True)),
    (
        "ticket",
        "assigned_to",
        models.ForeignKey(
            blank=True,
            null=True,
            on_delete=django.db.models.deletion.SET_NULL,
            related_name="legacy_assigned_tickets",
            to=settings.AUTH_USER_MODEL,
        ),
    ),
    *(
        ("season", name, models.PositiveIntegerField(default=0, db_default=0))
        for name in (
            "annual_subscription_amount",
            "sponsored_annual_subscription_amount",
            "supporter_annual_subscription_amount",
        )
    ),
]


class Migration(migrations.Migration):

    dependencies = [
        ("server", "0228_pool_lots"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.SeparateDatabaseAndState(
                    state_operations=[
                        migrations.AddField(model_name=model, name=name, field=field)
                        for model, name, field in FIELDS
                    ],
                ),
                *(migrations.RemoveField(model_name=model, name=name) for model, name, _ in FIELDS),
            ],
        ),
    ]
