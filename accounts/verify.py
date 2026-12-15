"""Signing up, and checking that the email address really belongs to the person.

The link has a signed code with the user's number and address, so nothing is stored.
"""

from django.conf import settings
from django.core import signing
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse

from core.models import SiteSettings
from reminders.services import settings_for

from .models import User

SALT = "leakguard.verify"
VALID_FOR = 3 * 24 * 60 * 60  # seconds


@transaction.atomic
def create_waiting(form):
    """Make the account from a valid sign up form. It opens with the link."""
    user = form.save(commit=False)
    user.is_active = user.email_verified = False
    user.save()
    settings_for(user)  # creates the default reminder settings
    return user


def make_link(user):
    code = signing.dumps([user.pk, user.email], salt=SALT)
    return settings.SITE_URL.rstrip("/") + reverse("accounts:verify", args=[code])


def prints_links():
    """On a laptop without a Gmail login, the link comes in the terminal instead."""
    uses_smtp = settings.EMAIL_BACKEND == "django.core.mail.backends.smtp.EmailBackend"
    return settings.DEBUG and uses_smtp and not settings.EMAIL_HOST_USER


def send_link(user):
    """Raises SMTPException or OSError if the email cannot be sent."""
    link = make_link(user)
    if prints_links():
        print(f"\nNo Gmail login in .env. Confirm {user.email} with this link:\n{link}\n")
        return
    context = {"link": link}
    message = EmailMultiAlternatives(
        subject="Welcome to LeakGuard, confirm your email",
        body=render_to_string("accounts/email/welcome.txt", context),
        from_email=SiteSettings.load().sender,
        to=[user.email],
    )
    html = render_to_string("accounts/email/welcome.html", context)
    message.attach_alternative(html, "text/html")
    message.send()


def resend_link(email):
    """Does nothing if this address has no account that is waiting."""
    user = User.objects.filter(email=email.strip().lower(), is_suspended=False).first()
    if user and user.is_waiting:
        send_link(user)


def confirm(code):
    """Open the account. False if the link is wrong or too old."""
    try:
        pk, email = signing.loads(code, salt=SALT, max_age=VALID_FOR)
    except signing.BadSignature:
        return False
    user = User.objects.filter(pk=pk, email=email).first()
    if user is None:
        return False
    open_account(user)
    return True


def open_account(user):
    """Only for an account that was waiting, so one that an admin turned off stays off."""
    if user.is_waiting:
        user.is_active = user.email_verified = True
        user.save(update_fields=["is_active", "email_verified"])
