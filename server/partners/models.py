from typing import Any

from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.template.defaultfilters import slugify
from django_prometheus.models import ExportModelOperationsMixin

from server.core.models import User
from server.tournament.models import Tournament

ROLE_MAX = 40
NOTE_MAX = 80


class Link(models.TextChoices):
    WEBSITE = "website", "Website"
    SHOP = "shop", "Shop"
    INSTAGRAM = "instagram", "Instagram"


class Partner(ExportModelOperationsMixin("partner"), models.Model):  # type: ignore[misc]
    """A sponsor, kept once and placed on any number of tournaments."""

    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    logo = models.FileField(upload_to="partner_logos/", max_length=256)
    website_url = models.URLField(blank=True, max_length=500)
    shop_url = models.URLField(blank=True, max_length=500)
    instagram_url = models.URLField(blank=True, max_length=500)
    main_link = models.CharField(max_length=16, choices=Link.choices)
    share_token = models.CharField(max_length=64, unique=True, null=True, blank=True)
    created_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="created_partners"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name", "id")

    def __str__(self) -> str:
        return self.name

    def save(self, *args: Any, **kwargs: Any) -> None:
        if self.slug:
            super().save(*args, **kwargs)
            return
        for attempt in range(3):
            base = slugify(self.name)[:100] or "partner"
            slug, n = base, 1
            while Partner.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                n += 1
                slug = f"{base}-{n}"
            self.slug = slug
            try:
                with transaction.atomic():
                    super().save(*args, **kwargs)
                return
            except IntegrityError:  # A twin save took the slug first.
                self.slug = ""
                if attempt == 2:  # noqa: PLR2004
                    raise

    def url(self, link: str) -> str:
        return str(getattr(self, f"{link}_url", "") or "") if link in Link.values else ""

    def links(self) -> list[str]:
        filled = [link for link in Link.values if self.url(link)]
        return sorted(filled, key=lambda link: link != self.main_link)

    def clean(self) -> None:
        errors: dict[str, str] = {}
        for link in Link.values:
            url = self.url(link)
            if url and not url.lower().startswith(("http://", "https://")):
                errors[f"{link}_url"] = "Use a link starting with http:// or https://."
        if not any(self.url(link) for link in Link.values):
            errors["website_url"] = "Add at least one link."
        elif not self.url(self.main_link):
            errors["main_link"] = "The main link must be one of the links filled in."
        if errors:
            raise ValidationError(errors)


class TournamentPartnerQuerySet(models.QuerySet["TournamentPartner"]):
    def live(self) -> "TournamentPartnerQuerySet":
        return self.filter(removed_at__isnull=True)


class TournamentPartner(ExportModelOperationsMixin("tournament_partner"), models.Model):  # type: ignore[misc]
    """One partner on one tournament, in the role the organisers gave it."""

    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE, related_name="partners")
    partner = models.ForeignKey(Partner, on_delete=models.PROTECT, related_name="placements")
    role = models.CharField(max_length=ROLE_MAX)
    note = models.CharField(max_length=NOTE_MAX, blank=True)
    order = models.PositiveIntegerField(default=0)
    added_by_iu = models.BooleanField(default=False)
    # Removed placements stay, so their past numbers still add up.
    removed_at = models.DateTimeField(null=True, blank=True)

    objects = TournamentPartnerQuerySet.as_manager()

    class Meta:
        ordering = ("order", "id")
        constraints = [
            models.UniqueConstraint(
                fields=["tournament", "partner"], name="one_placement_per_partner"
            )
        ]

    def __str__(self) -> str:
        return f"{self.partner} ({self.role})"

    @property
    def short_role(self) -> str:
        role = self.role.strip()
        if role.lower().endswith(" partner"):
            return role[: -len(" partner")].strip()
        return role


class TournamentVisitDay(models.Model):
    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE, related_name="+")
    date = models.DateField()
    count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["tournament", "date"], name="one_visit_row_per_day")
        ]


class PartnerClickDay(models.Model):
    placement = models.ForeignKey(TournamentPartner, on_delete=models.CASCADE, related_name="+")
    link = models.CharField(max_length=16, choices=Link.choices)
    date = models.DateField()
    count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["placement", "link", "date"], name="one_click_row_per_link_per_day"
            )
        ]
