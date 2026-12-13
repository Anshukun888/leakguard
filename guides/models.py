from datetime import timedelta

from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

from core.choices import BillingCycle, Category, Currency

REVIEW_AFTER_DAYS = 90


class Service(models.Model):
    """A known service, such as Spotify, that people can pick when adding a trial."""

    class Region(models.TextChoices):
        GLOBAL = "global", "Global"
        LOCAL = "local", "Local"

    name = models.CharField(max_length=80)
    slug = models.SlugField(unique=True)
    category = models.CharField(max_length=20, choices=Category.choices)
    region = models.CharField(max_length=10, choices=Region.choices, default=Region.GLOBAL)
    logo_file = models.CharField(
        max_length=100,
        blank=True,
        help_text="File name in static/logos, for example spotify.svg. Blank shows a letter.",
    )
    brand_color = models.CharField(
        max_length=7,
        validators=[RegexValidator(r"^#[0-9A-Fa-f]{6}$", "Use a hex colour such as #1ED760.")],
    )
    aliases = models.CharField(
        max_length=200, blank=True, help_text="Other names people type, separated by commas."
    )
    default_cycle = models.CharField(
        max_length=10, choices=BillingCycle.choices, default=BillingCycle.MONTHLY
    )
    website = models.URLField(blank=True)
    typical_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, choices=Currency.choices, null=True, blank=True)
    sort_order = models.PositiveIntegerField(default=1000)
    is_active = models.BooleanField(
        "shown", default=True, help_text="Untick to hide the service from the picker."
    )

    class Meta:
        ordering = ["sort_order", "name"]

    def __str__(self):
        return self.name

    @property
    def search_terms(self):
        """The name followed by every alias."""
        aliases = [alias.strip() for alias in self.aliases.split(",")]
        return [self.name] + [alias for alias in aliases if alias]


class CancelGuide(models.Model):
    """Step-by-step instructions for cancelling one service."""

    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="cancel_guides")
    steps = models.TextField(help_text="One step per line.")
    official_url = models.URLField("official link")
    last_verified = models.DateField(
        null=True, blank=True, help_text="Leave blank until someone has checked the steps."
    )

    class Meta:
        ordering = ["service__sort_order", "service__name"]

    def __str__(self):
        return f"How to cancel {self.service}"

    @property
    def step_list(self):
        return [line.strip() for line in self.steps.splitlines() if line.strip()]

    @property
    def needs_review(self):
        if self.last_verified is None:
            return True
        return timezone.localdate() - self.last_verified > timedelta(days=REVIEW_AFTER_DAYS)
