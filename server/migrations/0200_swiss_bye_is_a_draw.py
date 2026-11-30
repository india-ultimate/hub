import logging
from typing import Any

from django.db import migrations

logger = logging.getLogger(__name__)

OLD_BYE_GOALS = 15


def convert_byes(apps: Any, to_draw: bool) -> None:
    SwissRound = apps.get_model("server", "SwissRound")
    for swiss_round in SwissRound.objects.exclude(tournament__status="COM"):
        results = swiss_round.results
        changed = False
        for round_number, team_id in swiss_round.byes.items():
            stats = results.get(str(team_id))
            if to_draw:
                fits = stats and stats["wins"] >= 1 and stats["GF"] >= OLD_BYE_GOALS
            else:
                fits = stats and stats["draws"] >= 1
            if not fits:
                logger.warning(
                    "Swiss round %s: bye %s for team %s does not fit, left alone",
                    swiss_round.pk,
                    round_number,
                    team_id,
                )
                continue
            sign = 1 if to_draw else -1
            stats["wins"] -= sign
            stats["GF"] -= sign * OLD_BYE_GOALS
            stats["draws"] += sign
            changed = True
        if changed:
            swiss_round.results = results
            swiss_round.save(update_fields=["results"])


def byes_to_draws(apps: Any, schema_editor: Any) -> None:
    convert_byes(apps, True)


def draws_to_byes(apps: Any, schema_editor: Any) -> None:
    convert_byes(apps, False)


class Migration(migrations.Migration):
    dependencies = [
        ("server", "0199_squad_removed_wfdf_ids"),
    ]

    operations = [
        migrations.RunPython(byes_to_draws, draws_to_byes),
    ]
