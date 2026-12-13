from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from django.utils import timezone

from .analytics import ZONE
from .models import LoginDay


@receiver(user_logged_in)
def remember_login_day(sender, user, **kwargs):
    """Django calls this after every login, with a password or with Google."""
    LoginDay.objects.get_or_create(user=user, day=timezone.localdate(timezone=ZONE))
