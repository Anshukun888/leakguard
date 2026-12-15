"""The end of a trial for a calendar: a link for Google Calendar, a file for the others."""

from datetime import UTC, timedelta
from urllib.parse import urlencode

from django.utils import timezone
from django.utils.formats import date_format
from django.utils.text import slugify
from icalendar import Alarm, Calendar, Event

from core.templatetags.money import money

LENGTH = timedelta(minutes=30)


def google_calendar_url(subscription):
    """Opens Google Calendar with the event filled in.

    Google sees this address, so it has only the name and the end: no price, email or number.
    """
    name = " ".join(subscription.display_name.split())
    end = subscription.trial_end_at.astimezone(UTC)
    when = date_format(timezone.localtime(end), "l j F Y, g:i A")
    values = {
        "action": "TEMPLATE",
        "text": f"{name} trial ends",
        "dates": f"{end:%Y%m%dT%H%M%SZ}/{end + LENGTH:%Y%m%dT%H%M%SZ}",
        "details": f"Your {name} trial ends {when}.",
    }
    return "https://calendar.google.com/calendar/render?" + urlencode(values)


def calendar_file_name(subscription):
    """Only a to z, numbers and dashes, whatever the person typed as the name."""
    return f"{slugify(subscription.display_name) or 'leakguard'}-trial.ics"


def build_ics(subscription):
    """A calendar file with the trial end and an alert one day before."""
    name = subscription.display_name
    price = f"{money(subscription.price, subscription.currency)}/{subscription.cycle_word}"

    event = Event()
    # The same id every time, so importing the file again updates the event.
    event.add("uid", f"trial-{subscription.pk}@leakguard")
    event.add("dtstamp", timezone.now().astimezone(UTC))
    event.add("dtstart", subscription.trial_end_at.astimezone(UTC))
    event.add("duration", LENGTH)
    event.add("summary", f"{name} trial ends")
    event.add("description", f"You will be charged {price} unless you cancel.")

    alarm = Alarm()
    alarm.add("action", "DISPLAY")
    alarm.add("description", f"Your {name} trial ends tomorrow")
    alarm.add("trigger", timedelta(days=-1))
    event.add_component(alarm)

    calendar = Calendar()
    calendar.add("prodid", "-//LeakGuard//EN")
    calendar.add("version", "2.0")
    calendar.add_component(event)
    return calendar.to_ical()
