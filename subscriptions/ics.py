from datetime import UTC, timedelta

from django.utils import timezone
from icalendar import Alarm, Calendar, Event

from core.templatetags.money import money


def build_ics(subscription):
    """A calendar file with the trial end and an alert one day before."""
    name = subscription.display_name
    price = f"{money(subscription.price, subscription.currency)}/{subscription.cycle_word}"

    event = Event()
    # The same id every time, so importing the file again updates the event.
    event.add("uid", f"trial-{subscription.pk}@leakguard")
    event.add("dtstamp", timezone.now().astimezone(UTC))
    event.add("dtstart", subscription.trial_end_at.astimezone(UTC))
    event.add("duration", timedelta(minutes=30))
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
