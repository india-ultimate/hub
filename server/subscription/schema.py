"""The subscription shapes the API returns."""

from ninja import ModelSchema, Schema

from server.subscription.models import LEGACY_SCOPES, Subscription


class SubscriptionPlanSchema(Schema):
    id: int
    slug: str
    name: str
    description: str
    features: list[str]
    amount: int
    requires_grant: bool
    # A grant-only tier the player holds a grant for: the page shows it in
    # place of Regular, and hides grant-only tiers otherwise.
    granted: bool = False
    available_to_player: bool
    upgrade_from: str | None = None
    upgrade_amount: int | None = None


class OfferSchema(Schema):
    slug: str
    # "new", or "upgrade" when amount is the difference from the held tier.
    kind: str
    amount: int


class PlayerQuoteSchema(Schema):
    player_id: int
    held: str | None
    offers: list[OfferSchema]


class SubscriptionSchema(ModelSchema):
    waiver_signed_by: str | None = None
    coc_agreed_by: str | None = None
    # Which waiver text they signed: a guardian signs the minor's.
    waiver_signed_as_minor: bool | None = None
    tier: str | None = None
    tier_name: str | None = None
    scopes: list[str]
    season_name: str

    @staticmethod
    def resolve_tier_name(subscription: Subscription) -> str | None:
        """The tier as people read it; `tier` is the slug code compares."""
        return subscription.plan.type.name if subscription.plan is not None else None

    @staticmethod
    def resolve_season_name(subscription: Subscription) -> str:
        """The season spelled out, so a history list reads without a lookup."""
        return subscription.season.name

    @staticmethod
    def resolve_waiver_signed_by(subscription: Subscription) -> str | None:
        user = subscription.waiver_signed_by
        return user.get_full_name() if user is not None else None

    @staticmethod
    def resolve_waiver_signed_as_minor(subscription: Subscription) -> bool | None:
        """None when no signer is recorded (an offline waiver, a deleted guardian)."""
        signer_id = subscription.waiver_signed_by_id
        return None if signer_id is None else signer_id != subscription.player.user_id

    @staticmethod
    def resolve_coc_agreed_by(subscription: Subscription) -> str | None:
        user = subscription.coc_agreed_by
        return user.get_full_name() if user is not None else None

    @staticmethod
    def resolve_tier(subscription: Subscription) -> str | None:
        return subscription.tier

    @staticmethod
    def resolve_scopes(subscription: Subscription) -> list[str]:
        """What this subscription lets its holder do.

        No plan means the row predates the catalog, when every subscription was
        a full one. `.all()` uses the scopes a list endpoint prefetched.
        """
        if subscription.plan is None:
            return sorted(LEGACY_SCOPES)
        return sorted(s.scope for s in subscription.plan.type.scopes.all())

    class Meta:
        model = Subscription
        # subscription_number and is_annual are retained on the model only
        # for the deploy window (a still-running previous release reads
        # the columns); they are not part of this API. Exclude rather than
        # enumerate, so fields later tasks add (plan, amount_paid,
        # refunded_at, ...) keep appearing here automatically.
        exclude = ["subscription_number", "is_annual"]
