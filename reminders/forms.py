from zoneinfo import available_timezones

from django import forms

from core.forms import StyledFormMixin

from .models import ReminderSettings


def time_zone_choices():
    """Real places such as Asia/Kathmandu, plus UTC. Leaves out technical names."""
    places = [name for name in available_timezones() if "/" in name and "Etc/" not in name]
    return [(name, name.replace("_", " ")) for name in sorted(places) + ["UTC"]]


class ReminderSettingsForm(StyledFormMixin, forms.ModelForm):
    timezone = forms.ChoiceField(label="Time zone", choices=time_zone_choices)

    class Meta:
        model = ReminderSettings
        fields = [
            "email_enabled",
            "push_enabled",
            "trial_3d",
            "trial_1d",
            "trial_day_of",
            "renewal_days",
            "send_time",
            "timezone",
            "reminder_email",
        ]
        labels = {
            "email_enabled": "Send me reminder emails",
            "push_enabled": "Send me phone alerts",
            "trial_3d": "Remind me 3 days before a trial ends",
            "trial_1d": "Remind me 1 day before a trial ends",
            "trial_day_of": "Remind me on the final day of a trial",
            "renewal_days": "Remind me about regular renewals",
            "send_time": "Send reminders at",
            "reminder_email": "Send reminders to",
        }
        help_texts = {
            "push_enabled": "They go to all devices in the list above.",
            "send_time": "If a trial ends early in the day, the last reminder comes "
            "2 hours before the end instead.",
            "reminder_email": "Leave blank to use the email you log in with.",
        }
        error_messages = {"send_time": {"required": "Pick a time."}}
        widgets = {
            "send_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "reminder_email": forms.EmailInput(attrs={"autocomplete": "email"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.user.push_devices.exists():
            # Nothing to switch yet. "Turn on phone alerts" adds the first device.
            del self.fields["push_enabled"]
