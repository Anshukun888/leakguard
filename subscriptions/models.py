from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from core.choices import BillingCycle, Category, Currency
from guides.models import Service
from guides.templatetags.service_logos import INK


class Subscription(models.Model):
    """A free trial or a regular subscription that one user is tracking."""

    class Kind(models.TextChoices):
        TRIAL = "trial", "Free trial"
        REGULAR = "regular", "Regular subscription"

    class State(models.TextChoices):
        ACTIVE = "active", "Active"
        CANCELLED = "cancelled", "Cancelled"
        KEPT = "kept", "Kept"
        ENDED = "ended", "Not using"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="subscriptions"
    )
    kind = models.CharField(max_length=10, choices=Kind.choices)

    # Either a service from the picker, or a name the user typed. Never both.
    # PROTECT: an admin hides a service that is in use instead of deleting it.
    service = models.ForeignKey(Service, on_delete=models.PROTECT, null=True, blank=True)
    custom_name = models.CharField("name", max_length=80, blank=True)
    custom_category = models.CharField(
        "category", max_length=20, choices=Category.choices, blank=True
    )

    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"), "Enter a price above 0.")],
        help_text="For a trial, the price after it ends.",
    )
    currency = models.CharField(max_length=3, choices=Currency.choices, default=Currency.USD)
    billing_cycle = models.CharField(
        max_length=10, choices=BillingCycle.choices, default=BillingCycle.MONTHLY
    )
    trial_end_at = models.DateTimeField(null=True, blank=True)  # trials only
    next_charge_date = models.DateField(null=True, blank=True)  # regular only

    state = models.CharField(max_length=10, choices=State.choices, default=State.ACTIVE)
    decision_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    snoozed_until = models.DateTimeField(null=True, blank=True)
    mute_reminders = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "state", "trial_end_at"])]

    def __str__(self):
        # No service name here: Django's admin prints this text when staff delete
        # a user or a service, and staff must not see what people subscribe to.
        return f"{self.get_kind_display()} {self.pk}"

    def clean(self):
        errors = {}
        has_name = bool(self.custom_name.strip())
        if self.service_id and has_name:
            errors["custom_name"] = "Pick a service or type a name, not both."
        if not self.service_id and not has_name:
            errors["custom_name"] = "Enter a name."
        if self.is_trial and self.trial_end_at is None:
            errors["trial_end_at"] = "Pick the date and time the trial ends."
        if self.kind == self.Kind.REGULAR and self.next_charge_date is None:
            errors["next_charge_date"] = "Pick the next renewal date."
        if errors:
            raise ValidationError(errors)

    @property
    def is_trial(self):
        return self.kind == self.Kind.TRIAL

    @property
    def display_name(self):
        return self.service.name if self.service else self.custom_name

    @property
    def logo_source(self):
        """What {% service_logo %} draws. A typed name gets an ink circle with its letter."""
        return self.service or Service(name=self.custom_name, brand_color=INK)

    @property
    def cycle_word(self):
        return "year" if self.billing_cycle == BillingCycle.YEARLY else "month"

    @property
    def end_has_passed(self):
        return self.is_trial and self.trial_end_at <= timezone.now()

    @property
    def possible_decisions(self):
        """The states a user can choose. "Kept" only makes sense for a trial."""
        if self.is_trial:
            return [self.State.CANCELLED, self.State.KEPT, self.State.ENDED]
        return [self.State.CANCELLED, self.State.ENDED]
