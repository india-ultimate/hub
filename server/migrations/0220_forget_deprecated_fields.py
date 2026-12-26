# Release one of #655. These fields leave Django's state, but their columns
# stay until release two, because the release still running during a deploy
# reads them. Django sends nothing for a column it doesn't know, so first make
# every insert that leaves them out valid in the database itself.

from django.db import migrations, models

# Nothing reads or writes assigned_to now (see Ticket.assignees, copied in
# 0174). Django won't null the column when a user is deleted once the field
# is gone, and the database's own foreign key would then refuse the delete.
FORGET_ASSIGNED_TO = (
    "UPDATE server_ticket SET assigned_to_id = NULL WHERE assigned_to_id IS NOT NULL"
)

GONE = [
    ("player", "sponsored"),
    ("subscription", "subscription_number"),
    ("subscription", "is_annual"),
    ("ticket", "assigned_to"),
    ("season", "annual_subscription_amount"),
    ("season", "sponsored_annual_subscription_amount"),
    ("season", "supporter_annual_subscription_amount"),
]


class Migration(migrations.Migration):

    dependencies = [
        ("server", "0219_drop_triage_translation"),
    ]

    operations = [
        # NOT NULL with only a Python default: give the column a database one.
        migrations.AlterField(
            model_name="player",
            name="sponsored",
            field=models.BooleanField(default=False, db_default=False),
        ),
        *(
            migrations.AlterField(
                model_name="season",
                name=name,
                field=models.PositiveIntegerField(default=0, db_default=0),
            )
            for name in (
                "annual_subscription_amount",
                "sponsored_annual_subscription_amount",
                "supporter_annual_subscription_amount",
            )
        ),
        # subscription_number and is_annual are already nullable, and NULLs
        # never collide on subscription_number's unique index.
        migrations.RunSQL(FORGET_ASSIGNED_TO, migrations.RunSQL.noop),
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.RemoveField(model_name=model, name=name) for model, name in GONE
            ],
            database_operations=[],
        ),
    ]
