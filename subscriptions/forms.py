from django import forms
from django.utils import timezone

from core.forms import BootstrapFormMixin
from core.models import SiteSettings

from .models import Subscription

PRICE_ERRORS = {
    "required": "Enter the price.",
    "invalid": "Enter the price as a number, such as 11.99.",
}


class SubscriptionForm(BootstrapFormMixin, forms.ModelForm):
    """The shared parts. The view passes an instance that already has its user,
    kind and service, so a user cannot change those through the form."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        currencies = SiteSettings.load().currency_choices(also=self.instance.currency)
        self.fields["currency"].choices = currencies
        if self.initial["currency"] not in dict(currencies):
            # Quick add found a currency that staff turned off, so its price is of no use.
            self.initial["currency"] = self.instance.currency
            self.initial["price"] = None
        if self.instance.service_id:
            del self.fields["custom_name"]
            del self.fields["custom_category"]
        else:
            # The model's clean() reports a missing name, so the message appears once.
            self.fields["custom_name"].widget.attrs["required"] = True
            self.fields["custom_category"].required = True


class TrialForm(SubscriptionForm):
    class Meta:
        model = Subscription
        fields = [
            "custom_name",
            "custom_category",
            "trial_end_at",
            "price",
            "currency",
            "billing_cycle",
        ]
        labels = {
            "trial_end_at": "Trial end date and time",
            "price": "Price after trial",
            "billing_cycle": "How often you pay",
        }
        help_texts = {
            "trial_end_at": "Not sure of the time? Use the time you signed up.",
            "price": "What you pay if you do not cancel.",
        }
        error_messages = {"price": PRICE_ERRORS}
        widgets = {
            "trial_end_at": forms.DateTimeInput(
                attrs={"type": "datetime-local", "required": True}, format="%Y-%m-%dT%H:%M"
            ),
            "price": forms.NumberInput(attrs={"inputmode": "decimal"}),
        }

    def clean_trial_end_at(self):
        new_end = self.cleaned_data["trial_end_at"]
        old_end = self.instance.trial_end_at
        if new_end is None:
            return None  # the model's clean() reports this
        if old_end and new_end == old_end.replace(second=0, microsecond=0):
            # Not changed. The input has no seconds, so keep the exact stored time.
            # This also lets people edit the price of a trial that has ended.
            return old_end
        # Set it now, or the model's clean() would also say the date is missing.
        self.instance.trial_end_at = new_end
        self.instance.snoozed_until = None  # the snooze belonged to the old date
        if new_end <= timezone.now():
            raise forms.ValidationError("Pick an end date in the future.")
        return new_end


class RegularForm(SubscriptionForm):
    class Meta:
        model = Subscription
        fields = [
            "custom_name",
            "custom_category",
            "price",
            "currency",
            "billing_cycle",
            "next_charge_date",
        ]
        labels = {
            "billing_cycle": "How often you pay",
            "next_charge_date": "Next renewal date",
        }
        help_texts = {
            "price": "",
            "next_charge_date": "The next day you will be charged.",
        }
        error_messages = {"price": PRICE_ERRORS}
        widgets = {
            "price": forms.NumberInput(attrs={"inputmode": "decimal"}),
            "next_charge_date": forms.DateInput(
                attrs={"type": "date", "required": True}, format="%Y-%m-%d"
            ),
        }

    def clean_next_charge_date(self):
        new_date = self.cleaned_data["next_charge_date"]
        if new_date is None or new_date == self.instance.next_charge_date:
            return new_date
        # Set it now, or the model's clean() would also say the date is missing.
        self.instance.next_charge_date = new_date
        self.instance.renewal_day = new_date.day
        if new_date < timezone.localdate():
            raise forms.ValidationError("Pick a renewal date that is today or later.")
        return new_date


def form_class_for(kind):
    return TrialForm if kind == Subscription.Kind.TRIAL else RegularForm
