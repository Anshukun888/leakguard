from zoneinfo import ZoneInfo

from django.utils import timezone

from .models import ReminderSettings


def user_time_zone(get_response):
    """Show and read every time in the time zone the user chose in Settings."""

    def middleware(request):
        if not request.user.is_authenticated:
            return get_response(request)
        try:
            zone = request.user.reminder_settings.timezone
        except ReminderSettings.DoesNotExist:
            return get_response(request)
        with timezone.override(ZoneInfo(zone)):
            return get_response(request)

    return middleware
