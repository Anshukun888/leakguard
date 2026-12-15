"""Signing up, and checking that an email address really belongs to the person.

The links have a signed code with the user's number and address, so nothing is stored.
"""

from smtplib import SMTPException

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.hashers import make_password
from django.core import signing
from django.db import transaction
from django.urls import reverse

from core.services import make_email
from reminders.services import settings_for

from . import limits
from .models import User

SALT = "leakguard.verify"
ADDRESS_SALT = "leakguard.address"
VALID_FOR = 3 * 24 * 60 * 60  # seconds


def sign_up(form):
    """A new account, or an email to the owner if the address already has one.

    The page says the same in both cases, so nobody can find out who uses LeakGuard.
    """
    user = User.objects.filter(email=form.cleaned_data["email"]).first()
    if user is None:
        send_link(create_waiting(form))
        return
    make_password(form.cleaned_data["password1"])  # takes the same time as a new account
    if user.is_waiting and not user.is_suspended:
        send_link(user)
    elif user.is_active and not user.is_suspended:
        send_account_exists(user)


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
    subject = "Confirm your email for LeakGuard"
    make_email(subject, "accounts/email/welcome", {"link": link}, user.email).send()


def send_account_exists(user):
    """Someone typed this address to sign up or as a new address, but it has an account."""
    if prints_links():
        print(f"\nNo Gmail login in .env. {user.email} already has an account.\n")
        return
    link = settings.SITE_URL.rstrip("/") + reverse("accounts:login")
    subject = "You already have a LeakGuard account"
    make_email(subject, "accounts/email/account_exists", {"link": link}, user.email).send()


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


# --- A new address for an account that is already open ------------------------
# Without this, anyone could let LeakGuard send emails to a stranger.


def ask_for_address(request, kind, address):
    """Email a link to the new address, and say so. `kind` is "login" or "reminders"."""
    if not limits.allow_verify(request, address):
        messages.error(request, "Too many requests for a new address. Try again in an hour.")
        return
    try:
        send_address_link(request.user, kind, address)
    except (SMTPException, OSError):
        messages.error(request, f"We could not send a link to {address}. Try again in a few minutes.")
        return
    messages.success(request, f"We sent a link to {address}. Open it to start using that address.")


def send_address_link(user, kind, address):
    owner = User.objects.filter(email=address).first() if kind == "login" else None
    if owner:
        send_account_exists(owner)
        return
    code = signing.dumps([user.pk, kind, old_address(user, kind), address], salt=ADDRESS_SALT)
    link = settings.SITE_URL.rstrip("/") + reverse("accounts:confirm_address", args=[code])
    if prints_links():
        print(f"\nNo Gmail login in .env. Confirm {address} with this link:\n{link}\n")
        return
    context = {"link": link, "kind": kind}
    subject = "Confirm your email for LeakGuard"
    make_email(subject, "accounts/email/new_address", context, address).send()


def old_address(user, kind):
    return user.email if kind == "login" else settings_for(user).reminder_email


def read_address_code(code):
    """(user, kind, new address), or None if the link is wrong, too old or already used."""
    try:
        pk, kind, old, new = signing.loads(code, salt=ADDRESS_SALT, max_age=VALID_FOR)
    except signing.BadSignature:
        return None
    user = User.objects.filter(pk=pk).first()
    if user is None or old_address(user, kind) != old:
        return None
    if kind == "login" and User.objects.filter(email=new).exists():
        return None
    return user, kind, new


@transaction.atomic
def use_address(code):
    """Start to use the new address. False if the link no longer works."""
    found = read_address_code(code)
    if found is None:
        return False
    user, kind, address = found
    if kind == "login":
        user.email = address
        user.save(update_fields=["email"])
    else:
        row = settings_for(user)
        row.reminder_email = address
        row.save(update_fields=["reminder_email"])
    return True
