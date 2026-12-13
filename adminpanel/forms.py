from django import forms

from core.forms import BootstrapFormMixin
from reminders.models import EmailLog


class EmailLogFilterForm(BootstrapFormMixin, forms.Form):
    """Every field is optional. apply() uses the ones that are filled in correctly."""

    status = forms.ChoiceField(
        required=False, choices=[("", "Any status"), *EmailLog.Status.choices]
    )
    start = forms.DateField(
        label="From", required=False, widget=forms.DateInput(attrs={"type": "date"})
    )
    end = forms.DateField(
        label="To", required=False, widget=forms.DateInput(attrs={"type": "date"})
    )

    def clean(self):
        answers = super().clean()
        start, end = answers.get("start"), answers.get("end")
        if start and end and end < start:
            self.add_error("end", "Pick an end date on or after the start date.")
        return answers

    def apply(self, logs):
        self.is_valid()
        answers = self.cleaned_data
        if answers.get("status"):
            logs = logs.filter(status=answers["status"])
        if answers.get("start"):
            logs = logs.filter(created_at__date__gte=answers["start"])
        if answers.get("end"):
            logs = logs.filter(created_at__date__lte=answers["end"])
        return logs
