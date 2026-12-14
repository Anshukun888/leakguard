"""Limits how often someone can try a password or ask for a reset email.

Tries are counted per email and per connection (IP address). A login block is for one
email from one connection, so a stranger cannot lock the owner out from somewhere else.
"""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import Attempt

LOGIN_WINDOW = timedelta(minutes=15)
LOGINS_PER_EMAIL = 5  # from one connection
LOGINS_PER_IP = 30

FORGOT_WINDOW = timedelta(hours=1)
FORGOT_PER_EMAIL = 3  # from anywhere, so nobody can fill someone's inbox
FORGOT_PER_IP = 10


def clean(email):
    return email.strip().lower()[:254]


def address_of(request):
    # X-Forwarded-For is not read: without a proxy in front, a visitor can write anything in it.
    return request.META.get("REMOTE_ADDR", "")


def recent(kind, window):
    return Attempt.objects.filter(kind=kind, created_at__gt=timezone.now() - window)


def login_blocked(request, email):
    tries = recent(Attempt.Kind.LOGIN, LOGIN_WINDOW).filter(ip=address_of(request))
    return (
        tries.filter(email=clean(email)).count() >= LOGINS_PER_EMAIL
        or tries.count() >= LOGINS_PER_IP
    )


def forgot_blocked(request, email):
    asked = recent(Attempt.Kind.FORGOT, FORGOT_WINDOW)
    return (
        asked.filter(email=clean(email)).count() >= FORGOT_PER_EMAIL
        or asked.filter(ip=address_of(request)).count() >= FORGOT_PER_IP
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


def forget_logins(email, **where):
    """After the right password or a new one, earlier mistakes no longer count."""
    Attempt.objects.filter(kind=Attempt.Kind.LOGIN, email=clean(email), **where).delete()
