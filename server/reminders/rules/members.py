"""Before a membership or an accreditation runs out."""

import datetime

from django.conf import settings

from server.accreditation.models import Accreditation
from server.reminders.kinds import Kind, register
from server.reminders.run import Item, current_step, recipients_for
from server.season.models import Season
from server.subscription.models import Subscription

WINDOW = datetime.timedelta(days=7)


def _midnight(day: datetime.date, days: int = 0) -> datetime.datetime:
    return datetime.datetime.combine(day + datetime.timedelta(days=days), datetime.time.min)


def membership_ending(at: datetime.datetime) -> list[Item]:
    today = at.date()
    current = Season.containing(today)
    items = []
    for season in Season.objects.filter(
        end_date__gte=today - datetime.timedelta(days=14),
        end_date__lte=today + datetime.timedelta(days=14),
    ):
        steps = [
            ("before", _midnight(season.end_date, -14)),
            ("after", _midnight(season.end_date, 7)),
        ]
        step = current_step(steps, _midnight(season.end_date, 14), at)
        if step is None:
            continue
        if step == "before":
            later = Season.objects.filter(start_date__gt=season.start_date).order_by("start_date")
            renewal = later.first()
            if renewal is None:
                continue
        elif current is None:
            continue
        else:
            renewal = current
        held = Subscription.objects.for_season(season)
        if step == "before":
            held = held.filter(is_active=True)
        renewed = Subscription.objects.for_season(renewal).values("player_id")
        for subscription in held.exclude(player_id__in=renewed).select_related("player__user"):
            player = subscription.player
            context = {
                "name": player.user.get_full_name(),
                "season": season.name,
                "end_date": season.end_date,
                "ended": step == "after",
                "url": f"{settings.PUBLIC_URL}/subscription/{player.pk}",
            }
            items += [
                Item(user, "membership_ending", f"s{season.pk}:p{player.pk}", step, context)
                for user in recipients_for(player)
            ]
    return items


def accreditation_expiring(at: datetime.datetime) -> list[Item]:
    today = at.date()
    items = []
    for accreditation in Accreditation.objects.filter(
        expiry_date__gte=today - datetime.timedelta(days=7),
        expiry_date__lte=today + datetime.timedelta(days=30),
    ).select_related("player__user"):
        expiry = accreditation.expiry_date
        if expiry is None:
            continue
        step = None
        for name, days in (("30", -30), ("0", 0)):
            due = _midnight(expiry, days)
            step = current_step([(name, due)], due + WINDOW, at) or step
        if step is None:
            continue
        player = accreditation.player
        context = {
            "name": player.user.get_full_name(),
            "expiry_date": expiry,
            "expired": step == "0",
            "url": f"{settings.PUBLIC_URL}/accreditation/{player.pk}",
        }
        items += [
            Item(user, "accreditation_expiring", f"a{accreditation.pk}:{expiry}", step, context)
            for user in recipients_for(player)
        ]
    return items


def _membership_subject(items: list[Item]) -> str:
    return "Your membership is ending" if len(items) == 1 else "Memberships are ending"


def _accreditation_subject(items: list[Item]) -> str:
    return "Your accreditation is expiring" if len(items) == 1 else "Accreditations are expiring"


register(
    Kind(
        "membership_ending",
        "playing",
        False,
        True,
        _membership_subject,
        "emails/reminders/membership_ending.html",
        per_tournament=False,
    ),
    membership_ending,
)
register(
    Kind(
        "accreditation_expiring",
        "playing",
        False,
        True,
        _accreditation_subject,
        "emails/reminders/accreditation_expiring.html",
        per_tournament=False,
    ),
    accreditation_expiring,
)
