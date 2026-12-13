from django.utils import timezone


def days_until(day):
    """Calendar days from today, in the current time zone. 0 is today."""
    return (day - timezone.localdate()).days


def days_until_words(day):
    days = days_until(day)
    if days <= 0:
        return "today"
    return "tomorrow" if days == 1 else f"in {days} days"
