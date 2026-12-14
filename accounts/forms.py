from django import forms
from django.contrib.auth.forms import (
    AuthenticationForm,
    BaseUserCreationForm,
    SetPasswordForm,
)

from core.forms import StyledFormMixin

from . import limits
from .models import User


class LowercaseEmailMixin:
    """Lowercases the email before Django checks that it is unique."""

    def clean_email(self):
        return self.cleaned_data["email"].lower()


class SignUpForm(LowercaseEmailMixin, StyledFormMixin, BaseUserCreationForm):
    class Meta:
        model = User
        fields = ["email"]
        widgets = {"email": forms.EmailInput(attrs={"autocomplete": "email"})}
        help_texts = {"email": "We send your reminders to this address."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Shorter than Django's four rules. The same rules are still checked.
        self.fields["password1"].help_text = (
            "At least 8 characters, not only numbers, and not a common password."
        )
        self.fields["password2"].label = "Password again"
        self.fields["password2"].help_text = ""


class LoginForm(StyledFormMixin, AuthenticationForm):
    # Django names this field "username" whatever the user model uses.
    username = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True}),
    )
    error_messages = {
        "invalid_login": "The email or password is wrong. Check both and try again.",
        "inactive": "This account is turned off. Contact the LeakGuard admin.",
        "suspended": "This account is suspended. Contact the LeakGuard admin.",
        "blocked": "Too many wrong passwords. Wait 15 minutes, or choose a new password.",
    }

    def get_invalid_login_error(self):
        if limits.login_blocked(self.request, self.cleaned_data["username"]):
            return forms.ValidationError(self.error_messages["blocked"], code="blocked")
        return super().get_invalid_login_error()

    def confirm_login_allowed(self, user):
        """Django calls this after the password was correct."""
        super().confirm_login_allowed(user)
        if user.is_suspended:
            raise forms.ValidationError(self.error_messages["suspended"], code="suspended")


class ForgotPasswordForm(StyledFormMixin, forms.Form):
    email = forms.EmailField(
        max_length=254,
        widget=forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True}),
    )


class NewPasswordForm(StyledFormMixin, SetPasswordForm):
    """Opened from the link in the password reset email."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].help_text = (
            "At least 8 characters, not only numbers, and not a common password."
        )
        self.fields["new_password2"].label = "New password again"
        self.fields["new_password2"].help_text = ""


class ProfileForm(LowercaseEmailMixin, StyledFormMixin, forms.ModelForm):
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
