"""The link in every reminder email that turns reminders off without a login.

Its code is signed with its own salt, so it can do nothing else and nobody can make one for
another person. It has no end date: an old email must also work.
"""

from django.conf import settings
from django.core import signing
from django.urls import reverse

from accounts.models import User

from .services import turn_off_all

SALT = "leakguard.unsubscribe"


def make_link(user):
    code = signing.dumps(user.pk, salt=SALT)
    return settings.SITE_URL.rstrip("/") + reverse("reminders:unsubscribe", args=[code])


def use_code(code):
    """Does nothing if the code is wrong or the account is gone. The page never says so."""
    try:
        pk = signing.loads(code, salt=SALT)
    except signing.BadSignature:
        return
    user = User.objects.filter(pk=pk).first()
    if user:
        turn_off_all(user)
