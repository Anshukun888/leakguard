from django import forms
from django.contrib.auth.forms import AuthenticationForm, BaseUserCreationForm

from core.forms import BootstrapFormMixin

from .models import User


class LowercaseEmailMixin:
    """Lowercases the email before Django checks that it is unique."""

    def clean_email(self):
        return self.cleaned_data["email"].lower()


class SignUpForm(LowercaseEmailMixin, BootstrapFormMixin, BaseUserCreationForm):
    class Meta:
        model = User
        fields = ["email"]
        widgets = {"email": forms.EmailInput(attrs={"autocomplete": "email"})}
        help_texts = {"email": "We send your reminders to this address."}


class LoginForm(BootstrapFormMixin, AuthenticationForm):
    # Django names this field "username" whatever the user model uses.
    username = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True}),
    )
    error_messages = {
        "invalid_login": "The email or password is wrong. Check both and try again.",
        "inactive": "This account is turned off. Contact the LeakGuard admin.",
        "suspended": "This account is suspended. Contact the LeakGuard admin.",
    }

    def confirm_login_allowed(self, user):
        """Django calls this after the password was correct."""
        super().confirm_login_allowed(user)
        if user.is_suspended:
            raise forms.ValidationError(self.error_messages["suspended"], code="suspended")


class ProfileForm(LowercaseEmailMixin, BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "email"]
        labels = {"first_name": "Name"}
        help_texts = {
            "first_name": "Optional.",
            "email": "You log in with this address and get reminders here.",
        }
        widgets = {
            "first_name": forms.TextInput(attrs={"autocomplete": "given-name"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
        }
