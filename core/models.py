from datetime import time
from email.utils import formataddr, parseaddr

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models

from .choices import Currency


def all_currencies():
    return list(Currency.values)


class SiteSettings(models.Model):
    """One row with the choices staff can change in /manage/settings/."""

    default_send_time = models.TimeField(
        "default reminder time",
        default=time(8, 0),
        help_text="For new accounts. People can change their own time in Settings.",
    )
    sender_name = models.CharField(
        max_length=60,
        default="LeakGuard",
        # These characters would break the "From" line of an email.
        validators=[RegexValidator(r'^[^<>"@,;:\\\r\n]+$', "Use letters, numbers and spaces only.")],
        help_text="The name people see in their inbox.",
    )
    allowed_currencies = models.JSONField(
        default=all_currencies,
        help_text="People can pick these when they add a trial. Items already saved keep theirs.",
    )
    default_currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.USD
    )

    class Meta:
        verbose_name = verbose_name_plural = "site settings"

    def __str__(self):
        return "Site settings"

    @classmethod
    def load(cls):
        return cls.objects.get_or_create(pk=1)[0]

    @property
    def sender(self):
        """The "From" line of every email: the chosen name and the Gmail address in .env."""
        address = parseaddr(settings.DEFAULT_FROM_EMAIL)[1]
        return formataddr((self.sender_name, address))

    def currency_choices(self, also=""):
        """For a dropdown. `also` keeps the currency an item already has."""
        return [
            (value, label)
            for value, label in Currency.choices
            if value in self.allowed_currencies or value == also
        ]
