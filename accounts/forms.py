from django import forms
from django.contrib.auth.forms import (
    AuthenticationForm,
    BaseUserCreationForm,
    PasswordChangeForm,
    SetPasswordForm,
)

from core.forms import StyledFormMixin

from . import limits
from .models import User


class LowercaseEmailMixin:
    """Lowercases the email before Django checks that it is unique."""

    def clean_email(self):
        return self.cleaned_data["email"].lower()


class DoNotTellMixin:
    """Skips Django's "already exists", which tells strangers who has an account.

    verify.py handles an address that is taken: its owner gets an email.
    """

    def validate_unique(self):
        pass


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


class AgreeForm(DoNotTellMixin, SignUpForm):
    """The public sign up page. Staff who add someone do not tick this for them."""

    agree = forms.BooleanField(
        label="I accept the terms of use and the privacy policy",
        widget=forms.CheckboxInput(attrs={"class": "lg-check"}),
        error_messages={"required": "Tick this box to create an account."},
    )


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
        "blocked": "Too many wrong passwords. Wait {wait}, or choose a new password.",
        "waiting": "Confirm your email first. Open the link in the email we sent you.",
    }
    is_waiting = False  # the page then shows a link to "Resend link"

    def get_invalid_login_error(self):
        email = self.cleaned_data["username"]
        if minutes := limits.login_wait(self.request, email):
            wait = "1 minute" if minutes == 1 else f"{minutes} minutes"
            text = self.error_messages["blocked"].format(wait=wait)
            return forms.ValidationError(text, code="blocked")
        # Only someone who knows the password hears that the account is waiting.
        user = User.objects.filter(email=limits.clean(email)).first()
        if user and user.is_waiting and user.check_password(self.cleaned_data["password"]):
            self.is_waiting = True
            return forms.ValidationError(self.error_messages["waiting"], code="waiting")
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


class NewPasswordTexts(StyledFormMixin):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].help_text = (
            "At least 8 characters, not only numbers, and not a common password."
        )
        self.fields["new_password2"].label = "New password again"
        self.fields["new_password2"].help_text = ""


class NewPasswordForm(NewPasswordTexts, SetPasswordForm):
    """Opened from the link in the password reset email, or by someone who only used Google."""


class ChangePasswordForm(NewPasswordTexts, PasswordChangeForm):
    error_messages = {
        **PasswordChangeForm.error_messages,
        "password_incorrect": "Your old password is wrong. Type it again.",
    }


class ProfileForm(DoNotTellMixin, LowercaseEmailMixin, StyledFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "email"]
        labels = {"first_name": "Name"}
        help_texts = {
            "first_name": "Optional.",
            "email": "You log in with this address and get reminders here. "
            "We send a link to a new address before it is used.",
        }
        widgets = {
            "first_name": forms.TextInput(attrs={"autocomplete": "given-name"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
        }
