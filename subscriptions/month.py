"""The calendar page: one month with trial ends, renewals and reminders."""

from calendar import SUNDAY, Calendar
from datetime import date

from django.utils import timezone

from reminders.models import Reminder

from .dashboard import active_trials, load_items, regular_items, sums_by_currency
from .lifecycle import next_renewal


def read_month(text):
    """"2026-03" gives 1 March 2026. Anything else gives the current month."""
    try:
        year, month = text.split("-")
        day = date(int(year), int(month), 1)
    except ValueError:
        day = None
    if day is None or not 2000 <= day.year <= 2100:
        day = timezone.localdate().replace(day=1)
    return day


def move(first, months):
    year, month = divmod(first.year * 12 + first.month - 1 + months, 12)
    return date(year, month + 1, 1)


def charges(items, first):
    """(day, item) for every charge in the month. Renewals are worked out ahead of time."""
    after = move(first, 1)
    for trial in active_trials(items):
        day = timezone.localtime(trial.trial_end_at).date()
        if first <= day < after:
            yield day, trial
    for item in regular_items(items):
        start = item.next_charge_date
        day = next_renewal(start, item.billing_cycle, item.renewal_day or start.day, first)
        if day < after:
            yield day, item


def reminders_in(user, first):
    waiting = Reminder.objects.filter(user=user, status=Reminder.Status.PENDING)
    for reminder in waiting.select_related("subscription__service"):
        day = timezone.localtime(reminder.remind_at).date()
        if first <= day < move(first, 1):
            yield day, reminder


def month_context(user, first):
    found = list(charges(load_items(user), first))
    events = {}
    for day, item in found:
        events.setdefault(day, {"charges": [], "reminders": []})["charges"].append(item)
    for day, reminder in reminders_in(user, first):
        events.setdefault(day, {"charges": [], "reminders": []})["reminders"].append(reminder)
    weeks = [
        [
            {"date": day, "in_month": day.month == first.month, **events.get(day, {})}
            for day in week
        ]
        for week in Calendar(SUNDAY).monthdatescalendar(first.year, first.month)
    ]
    return {
        "month": first,
        "previous": move(first, -1),
        "next": move(first, 1),
        "today": timezone.localdate(),
        "weeks": weeks,
        "agenda": [{"date": day, **events[day]} for day in sorted(events)],
        "count": len(found),
        "sums": sums_by_currency([item for _, item in found]),
    }
