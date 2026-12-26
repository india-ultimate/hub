"""What a refund changes besides the money, in words staff read before it goes.

The admin refund pages and the ticket refund cards both show these.
"""

from server.subscription.models import Subscription
from server.transaction.models import RazorpayTransaction, RazorpayTransactionPlayer

# What a refund does to the subscription it paid for. Shown before staff commit.
SUBSCRIPTION_CHANGES = [
    "It stays on record, marked refunded, so the history is intact.",
    "They keep their IU ID. Numbers are never reused.",
    "They can buy that season again afterwards.",
]


def _untouched_subscription_warning(transaction: RazorpayTransaction, player_ids: list[int]) -> str:
    """What to say when the money goes back but the subscription it bought stays."""
    held = Subscription.objects.filter(
        player__in=player_ids, season=transaction.season_id
    ).select_related("player__user", "season")
    names = ", ".join(
        f"{subscription.player.user.get_full_name()}'s {subscription.season.name} subscription"
        f" (#{subscription.pk})"
        for subscription in held
    )
    return (
        "This payment was made before the Hub recorded a tier per person, so the refund "
        "does not touch any subscription. The money goes back, but "
        f"{names or 'the subscription it paid for'} stays exactly as it is. Deactivate it by "
        "hand if that is what you intend."
    )


def describe_line_refund(line: RazorpayTransactionPlayer) -> tuple[list[str], list[str]]:
    """(What else changes, what to warn about) when one person's line is refunded."""
    if line.subscription is not None:
        changes = [
            (
                f"Their {line.subscription.season.name} subscription stops counting: not for "
                "rostering, not in member counts, not in voter lists."
            ),
            *SUBSCRIPTION_CHANGES,
        ]
        return changes, []
    if line.plan_id is not None:
        return ["This payment was never applied to a subscription, so nothing else changes."], []
    transaction = line.transaction
    if transaction.type == RazorpayTransaction.TransactionTypeChoices.ANNUAL_SUBSCRIPTION:
        return [], [_untouched_subscription_warning(transaction, [line.player_id])]
    return [], [
        (
            f"This is a {transaction.get_type_display()}, not a subscription. The money "
            "goes back, but the registration stays exactly as it is. Remove it by hand if "
            "that is what you intend."
        )
    ]


def describe_order_refund(transaction: RazorpayTransaction) -> tuple[list[str], list[str]]:
    """(What else changes, what to warn about) when what's left of an order is refunded."""
    if transaction.type != RazorpayTransaction.TransactionTypeChoices.ANNUAL_SUBSCRIPTION:
        return [], [
            (
                f"This is a {transaction.get_type_display()}, not a subscription. The money "
                "goes back, but what it paid for stays exactly as it is. Undo that by hand if "
                "that is what you intend."
            )
        ]
    lines = list(RazorpayTransactionPlayer.objects.filter(transaction=transaction))
    if all(line.plan_id is None for line in lines):
        # Paid before orders named a tier per person: refund_order sends the
        # money back whole and touches no subscription.
        return [], [
            _untouched_subscription_warning(transaction, [line.player_id for line in lines])
        ]
    changes = [
        (
            "Everyone on this order who has not been refunded already is refunded, and "
            "their subscription for that season stops counting."
        ),
        *SUBSCRIPTION_CHANGES,
    ]
    return changes, []
