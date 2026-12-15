"""Limits how often someone can try a password, sign up, or ask for an email.

Tries are counted per email and per connection (IP address). A login block is for one
email from one connection, so a stranger cannot lock the owner out from somewhere else.
"""

import math
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Attempt

LOGIN_WINDOW = timedelta(minutes=15)
LOGINS_PER_EMAIL = 5  # from one connection
LOGINS_PER_IP = 30

FORGOT_WINDOW = timedelta(hours=1)
FORGOT_PER_EMAIL = 3  # from anywhere, so nobody can fill someone's inbox
FORGOT_PER_IP = 10

# Signing up and "Resend link". A class can share one connection, so more are allowed.
VERIFY_PER_EMAIL = 3
VERIFY_PER_IP = 20


def clean(email):
    return email.strip().lower()[:254]


def address_of(request):
    # X-Forwarded-For is not read: a visitor can write anything in it. See the note in settings.py.
    real = request.headers.get(settings.CLIENT_IP_HEADER, "") if settings.CLIENT_IP_HEADER else ""
    return (real or request.META.get("REMOTE_ADDR", ""))[:45]


def recent(kind, window):
    return Attempt.objects.filter(kind=kind, created_at__gt=timezone.now() - window)


def login_wait(request, email):
    """Minutes until this person may try again, or 0."""
    tries = recent(Attempt.Kind.LOGIN, LOGIN_WINDOW).filter(ip=address_of(request))
    ends = [
        times[-most] + LOGIN_WINDOW  # when this one is too old, there are fewer than `most`
        for rows, most in [
            (tries.filter(email=clean(email)), LOGINS_PER_EMAIL),
            (tries, LOGINS_PER_IP),
        ]
        if len(times := list(rows.order_by("created_at").values_list("created_at", flat=True)))
        >= most
    ]
    if not ends:
        return 0
    return max(1, math.ceil((max(ends) - timezone.now()).total_seconds() / 60))


def login_blocked(request, email):
    return login_wait(request, email) > 0


def forgot_blocked(request, email):
    asked = recent(Attempt.Kind.FORGOT, FORGOT_WINDOW)
    return (
        asked.filter(email=clean(email)).count() >= FORGOT_PER_EMAIL
        or asked.filter(ip=address_of(request)).count() >= FORGOT_PER_IP
    )


def verify_blocked(request, email):
    asked = recent(Attempt.Kind.VERIFY, FORGOT_WINDOW)
    return (
        asked.filter(email=clean(email)).count() >= VERIFY_PER_EMAIL
        or asked.filter(ip=address_of(request)).count() >= VERIFY_PER_IP
    )


def allow(kind, blocked, request, email):
    """Count this try, or return False if there were too many.

    It is counted before the password is checked. So many tries at the same moment
    cannot all get through.
    """
    with transaction.atomic():
        Attempt.objects.filter(created_at__lt=timezone.now() - FORGOT_WINDOW).delete()
        if blocked(request, email):
            return False
        Attempt.objects.create(kind=kind, email=clean(email), ip=address_of(request))
    return True


def allow_login(request, email):
    return allow(Attempt.Kind.LOGIN, login_blocked, request, email)


def allow_forgot(request, email):
    return allow(Attempt.Kind.FORGOT, forgot_blocked, request, email)


def allow_verify(request, email):
    return allow(Attempt.Kind.VERIFY, verify_blocked, request, email)


def forget_logins(email, **where):
    """After the right password or a new one, earlier mistakes no longer count."""
    Attempt.objects.filter(kind=Attempt.Kind.LOGIN, email=clean(email), **where).delete()
