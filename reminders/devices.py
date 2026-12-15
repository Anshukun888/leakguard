"""The phones and computers that get a person's alerts."""

import base64
import binascii
import re

from django.core.exceptions import ValidationError
from django.db import transaction

from .models import PushSubscription
from .services import settings_for

MAX_DEVICES = 10

# The push services of the browsers. Our server sends a request to the address a
# browser gives us, so any other address is refused.
PUSH_HOSTS = (
    "fcm.googleapis.com",  # Chrome, Edge on Android, Samsung Internet, Opera, Brave
    "push.services.mozilla.com",  # Firefox
    "push.apple.com",  # Safari
    "notify.windows.com",  # Edge on Windows
)

# The first match wins: most browsers also say "Chrome" and "Safari".
BROWSERS = [
    ("SamsungBrowser/", "Samsung Internet"),
    ("OPR/", "Opera"),
    ("Edg", "Edge"),
    ("Firefox/", "Firefox"),
    ("Chrome/", "Chrome"),
    ("Safari/", "Safari"),
]
PLATFORMS = [
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("Android", "Android"),
    ("Windows", "Windows"),
    ("Macintosh", "Mac"),
    ("CrOS", "ChromeOS"),
    ("Linux", "Linux"),
]


def describe(user_agent, hint=""):
    """("Chrome", "Android"). Only a name for the list, nothing depends on it.

    `hint` comes from push.js, for what the text does not say: "brave", or
    "touch" for an iPad, which calls itself a Mac.
    """

    def first(names, default):
        return next((name for mark, name in names if mark in user_agent), default)

    browser = "Brave" if hint == "brave" else first(BROWSERS, "Browser")
    platform = first(PLATFORMS, "unknown device")
    if platform == "Mac" and hint == "touch":
        platform = "iPad"
    return browser, platform


# No port, no user name, no backslash and no space. Libraries read those in different ways,
# so one could see a push service where another one connects to somebody else.
PUSH_ADDRESS = re.compile(r"https://([a-z0-9.-]+)/[!-\[\]-~]*")


def check_endpoint(endpoint):
    found = PUSH_ADDRESS.fullmatch(endpoint)
    host = found[1] if found else ""
    is_known = any(host == name or host.endswith(f".{name}") for name in PUSH_HOSTS)
    if not is_known or len(endpoint) > 1000:
        raise ValidationError("This is not a push address.")


def check_key(text, size):
    try:
        data = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (binascii.Error, ValueError):
        data = b""
    if len(data) != size:
        raise ValidationError("The browser sent a key that does not work.")


@transaction.atomic
def add_device(user, endpoint, p256dh, auth, user_agent="", hint=""):
    """Save this browser and turn phone alerts on. Raises ValidationError if it is not real."""
    check_endpoint(endpoint)
    check_key(p256dh, 65)
    check_key(auth, 16)
    browser, platform = describe(user_agent, hint)
    # One browser has one address. If two people share it, the last one gets the alerts.
    old_owner = PushSubscription.objects.filter(endpoint=endpoint).exclude(user=user).first()
    if old_owner:
        remove_device(old_owner)
    device, _ = PushSubscription.objects.update_or_create(
        endpoint=endpoint,
        defaults={
            "user": user,
            "p256dh": p256dh,
            "auth": auth,
            "browser": browser,
            "platform": platform,
            "failure_count": 0,
        },
    )
    newest = user.push_devices.order_by("-pk").values_list("pk", flat=True)[:MAX_DEVICES]
    user.push_devices.exclude(pk__in=[*newest, device.pk]).delete()
    set_push(user, True)
    return device


@transaction.atomic
def remove_device(device):
    user = device.user
    device.delete()
    if not user.push_devices.exists():
        set_push(user, False)


def set_push(user, on):
    settings = settings_for(user)
    settings.push_enabled = on
    settings.save(update_fields=["push_enabled"])
