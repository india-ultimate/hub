"""A Razorpay account other than India Ultimate's, that a tournament's fees go to."""

import datetime
import secrets
from typing import TYPE_CHECKING

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q, QuerySet
from django.utils.text import slugify
from django.utils.timezone import now

from server.core.models import User

if TYPE_CHECKING:
    from cryptography.fernet import Fernet


CHECK_AMOUNT = 100  # paise: the ₹1 test payment
INVITE_DAYS = 7
RESERVED_SLUGS = {"setup"}  # route segments under /payments/


class SecretsUnavailable(Exception):  # noqa: N818
    """An account's secrets can't be read: the encryption key is missing or wrong."""


def _fernet() -> "Fernet":
    # Imported here, not at module scope: every worker loads models at startup.
    from cryptography.fernet import Fernet

    key = settings.PAYMENT_ACCOUNT_ENCRYPTION_KEY
    if not key:
        raise SecretsUnavailable("PAYMENT_ACCOUNT_ENCRYPTION_KEY is not set.")
    try:
        return Fernet(key)
    except ValueError as error:
        raise SecretsUnavailable("PAYMENT_ACCOUNT_ENCRYPTION_KEY is not a Fernet key.") from error


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode() if value else ""


def decrypt(token: str) -> str:
    if not token:
        return ""
    from cryptography.fernet import InvalidToken  # see _fernet()

    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as error:
        raise SecretsUnavailable("Encrypted with a different key.") from error


class PaymentAccount(models.Model):
    name = models.CharField(
        max_length=255, help_text="Shown to payers at checkout and to the account's viewers."
    )
    slug = models.SlugField(unique=True, help_text="Used in the webhook URL and the page URL.")
    key_id = models.CharField(
        max_length=64,
        validators=[
            RegexValidator(
                r"^rzp_(test|live)_\w+$", "A Razorpay key ID starts with rzp_test_ or rzp_live_."
            )
        ],
    )
    # Fernet tokens. Read and write them through key_secret and webhook_secret.
    key_secret_encrypted = models.TextField(editable=False)
    webhook_secret_encrypted = models.TextField(editable=False, blank=True)
    viewers = models.ManyToManyField(
        User,
        related_name="viewable_payment_accounts",
        blank=True,
        help_text="People from the association who may see its payments in the Hub.",
    )
    is_active = models.BooleanField(
        default=True,
        help_text="An inactive account takes no new orders but is still synced. "
        "Its viewers still see its payments.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    managers = models.ManyToManyField(
        User,
        related_name="managed_payment_accounts",
        blank=True,
        help_text="People who set up the account and may change its keys.",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    # Keys being checked: they replace the current ones only once a check passes.
    pending_key_id = models.CharField(max_length=64, blank=True)
    pending_key_secret_encrypted = models.TextField(editable=False, blank=True)
    pending_webhook_secret_encrypted = models.TextField(editable=False, blank=True)
    last_bad_signature_at = models.DateTimeField(null=True, blank=True)
    last_other_event_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return self.name

    @property
    def is_test_mode(self) -> bool:
        return self.key_id.startswith("rzp_test_")

    @property
    def keys_match_environment(self) -> bool:
        """Test keys on a test server, live keys on a live one.

        A test-card "payment" on a live Hub would roster a team with no money
        moved. A server with no Razorpay key counts as a test server, so tests
        run without one stay deterministic.
        """
        ours = settings.RAZORPAY_KEY_ID
        return self.is_test_mode == (not ours or ours.startswith("rzp_test_"))

    @property
    def key_secret(self) -> str:
        return decrypt(self.key_secret_encrypted)

    @key_secret.setter
    def key_secret(self, value: str) -> None:
        self.key_secret_encrypted = encrypt(value)

    @property
    def webhook_secret(self) -> str:
        return decrypt(self.webhook_secret_encrypted)

    @webhook_secret.setter
    def webhook_secret(self, value: str) -> None:
        self.webhook_secret_encrypted = encrypt(value)

    @property
    def pending_key_secret(self) -> str:
        return decrypt(self.pending_key_secret_encrypted)

    @pending_key_secret.setter
    def pending_key_secret(self, value: str) -> None:
        self.pending_key_secret_encrypted = encrypt(value)

    @property
    def pending_webhook_secret(self) -> str:
        return decrypt(self.pending_webhook_secret_encrypted)

    @pending_webhook_secret.setter
    def pending_webhook_secret(self, value: str) -> None:
        self.pending_webhook_secret_encrypted = encrypt(value)

    def check_key_id(self) -> str:
        return self.pending_key_id or self.key_id

    def check_key_secret(self) -> str:
        return self.pending_key_secret if self.pending_key_id else self.key_secret

    def webhook_secrets(self) -> list[str]:
        """Both are accepted while keys are being replaced: Razorpay signs with
        whichever secret it has saved."""
        return [s for s in (self.webhook_secret, self.pending_webhook_secret) if s]

    def promote(self) -> bool:
        """Make the pending keys current and switch the account on. True when
        this was its first verification."""
        first = self.verified_at is None
        if self.pending_key_id:
            self.key_id = self.pending_key_id
            self.key_secret_encrypted = self.pending_key_secret_encrypted
            self.pending_key_id = ""
            self.pending_key_secret_encrypted = ""
        if self.pending_webhook_secret_encrypted:
            self.webhook_secret_encrypted = self.pending_webhook_secret_encrypted
            self.pending_webhook_secret_encrypted = ""
        self.is_active = True
        self.verified_at = now()
        self.save()
        return first

    def is_ready(self) -> bool:
        """Whether orders can be taken: active, in this server's mode, with a
        secret this server can read."""
        if not self.is_active or not self.keys_match_environment:
            return False
        try:
            return bool(self.key_secret)
        except SecretsUnavailable:
            return False


def _invite_expiry() -> datetime.datetime:
    return now() + datetime.timedelta(days=INVITE_DAYS)


class PaymentAccountInvite(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending"
        USED = "used"
        CANCELLED = "cancelled"

    name = models.CharField(max_length=255)
    invitee = models.ForeignKey(User, on_delete=models.CASCADE, related_name="payment_invites")
    invited_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="sent_payment_invites"
    )
    token = models.CharField(max_length=64, unique=True, default=secrets.token_urlsafe)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(default=_invite_expiry)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    account = models.ForeignKey(
        PaymentAccount, on_delete=models.SET_NULL, null=True, blank=True, related_name="invites"
    )

    def __str__(self) -> str:
        return self.name

    @property
    def is_expired(self) -> bool:
        return self.expires_at <= now()

    def renew(self) -> None:
        self.token = secrets.token_urlsafe()
        self.expires_at = _invite_expiry()
        self.status = self.Status.PENDING
        self.save()


class PaymentAccountCheck(models.Model):
    """A ₹1 test order on an account. Never a RazorpayTransaction: no sync,
    receipt or registration ever sees it."""

    class Status(models.TextChoices):
        STARTED = "started"
        PAID = "paid"
        WEBHOOK = "webhook"
        REFUNDED = "refunded"
        FAILED = "failed"

    class Problem(models.TextChoices):
        NO_WEBHOOK = "no_webhook"
        BAD_SIGNATURE = "bad_signature"
        WRONG_EVENTS = "wrong_events"
        NOT_CAPTURED = "not_captured"
        REFUND_FAILED = "refund_failed"

    account = models.ForeignKey(PaymentAccount, on_delete=models.CASCADE, related_name="checks")
    order_id = models.CharField(max_length=64, unique=True)
    payment_id = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.STARTED)
    problem = models.CharField(max_length=16, choices=Problem.choices, blank=True)
    refund_id = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


def slug_for(name: str) -> str:
    base = slugify(name) or "account"
    slug, n = base, 1
    while slug in RESERVED_SLUGS or PaymentAccount.objects.filter(slug=slug).exists():
        n += 1
        slug = f"{base}-{n}"
    return slug


def viewable_by(user: User) -> QuerySet[PaymentAccount]:
    """Staff see every account; anyone else only those they view or manage."""
    accounts = PaymentAccount.objects.order_by("name")
    if user.is_staff:
        return accounts
    return accounts.filter(Q(viewers=user) | Q(managers=user)).distinct()
