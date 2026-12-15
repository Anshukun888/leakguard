from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from core.models import SiteSettings
from reminders.services import settings_for

from . import verify
from .models import User


def start_page(user):
    """Where someone goes after logging in. Staff manage the system, others track trials."""
    return "adminpanel:analytics" if user.is_staff else "core:home"


def delete_account(user_id):
    """Delete a user. Everything linked to them is deleted by the database cascade."""
    User.objects.filter(pk=user_id).delete()


def google_account(profile):
    """The account for this Google login, created if it is new.

    Returns None if the email already has an account that is not connected to
    this Google login. The person must enter its password once (connect_google).
    If nobody confirmed the email of that account, a stranger may have made it. Google
    says who owns the address, so that person gets it and the old password stops working.
    """
    user = User.objects.filter(google_id=profile["id"]).first()
    if user:
        return user
    user = User.objects.filter(email=profile["email"]).first()
    if user and user.is_waiting:
        user.set_unusable_password()
        user.google_id = profile["id"]
        user.save()
        verify.open_account(user)
        return user
    if user:
        return None
    # No password is given, so this account can only be opened through Google.
    user = User.objects.create_user(
        email=profile["email"], first_name=profile["name"][:150], google_id=profile["id"]
    )
    settings_for(user)  # creates the default reminder settings
    return user


def connect_google(user, google_id):
    user.google_id = google_id
    user.save(update_fields=["google_id"])


def send_forgotten_password(email):
    """The "Forgot password" page. Does nothing if nobody can log in with this email.

    An account that waits for its first link gets the email too: opening it proves the same.
    """
    user = User.objects.filter(email=email.lower(), is_suspended=False).first()
    if user and (user.is_active or user.is_waiting) and user.has_usable_password():
        send_password_reset(user, by_admin=False)


def send_password_reset(user, by_admin=True):
    """Email a link for choosing a new password. Staff can also send it from /manage/.

    The link has a signed code. It stops working after 3 days, after one use, and
    when the person logs in. Raises an error if the email cannot be sent.
    """
    code = {
        "uidb64": urlsafe_base64_encode(force_bytes(user.pk)),
        "token": default_token_generator.make_token(user),
    }
    link = settings.SITE_URL.rstrip("/") + reverse("accounts:reset_password", kwargs=code)
    context = {"link": link, "by_admin": by_admin}
    message = EmailMultiAlternatives(
        subject="Choose a new LeakGuard password",
        body=render_to_string("accounts/email/reset_password.txt", context),
        from_email=SiteSettings.load().sender,
        to=[user.email],
    )
    html = render_to_string("accounts/email/reset_password.html", context)
    message.attach_alternative(html, "text/html")
    message.send()
