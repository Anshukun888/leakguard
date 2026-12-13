"""What happens to a subscription as time passes, and after "Keep it" or "Remind me later"."""

from calendar import monthrange
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone

from core.choices import BillingCycle
from reminders.models import Reminder
from reminders.services import cancel_pending, schedule_reminders, settings_for

from .models import TRACKED, Subscription

SNOOZE_FOR = timedelta(hours=12)


def zone_of(user):
    return ZoneInfo(settings_for(user).timezone)


# --- Renewal dates -----------------------------------------------------------


def next_renewal(start, cycle, day, today):
    """The first renewal on or after today, counting from start.

    `day` is the day of the month the user pays on. It is kept apart from the
    date because 31 January renews on 28 February and then on 31 March again.
    """
    step = 12 if cycle == BillingCycle.YEARLY else 1
    renewal = start
    while renewal < today:
        months = renewal.year * 12 + (renewal.month - 1) + step
        year, month = divmod(months, 12)
        month += 1
        renewal = date(year, month, min(day, monthrange(year, month)[1]))
    return renewal


def move_renewal_on(subscription, today):
    subscription.next_charge_date = next_renewal(
        subscription.next_charge_date,
        subscription.billing_cycle,
        subscription.renewal_day or subscription.next_charge_date.day,
        today,
    )


# --- Time passing ------------------------------------------------------------


def catch_up(subscription):
    """Bring one item up to date if its date has passed. Usually there is nothing to do.

    A trial becomes "ended" with no decision, so the dashboard asks about it.
    A regular subscription moves on to its next renewal and gets a new reminder.
    """
    if not subscription.is_tracked:
        return
    if subscription.is_trial:
        if subscription.end_has_passed:
            with transaction.atomic():
                subscription.state = Subscription.State.ENDED
                subscription.save(update_fields=["state", "updated_at"])
                cancel_pending(subscription)
        return
    today = timezone.localdate(timezone=zone_of(subscription.user))
    if subscription.next_charge_date < today:
        with transaction.atomic():
            move_renewal_on(subscription, today)
            subscription.save(update_fields=["next_charge_date", "updated_at"])
            schedule_reminders(subscription)


def catch_up_renewals():
    """The worker calls this, so reminders continue even if a user never logs in."""
    tomorrow = timezone.localdate() + timedelta(days=1)  # some time zones are a day ahead
    passed = Subscription.objects.filter(
        TRACKED, kind=Subscription.Kind.REGULAR, next_charge_date__lt=tomorrow
    )
    for subscription in passed.select_related("user__reminder_settings"):
        catch_up(subscription)


# --- Decisions ---------------------------------------------------------------


def turn_into_regular(subscription):
    """For "Keep it": the trial end becomes the first renewal date. The caller saves."""
    zone = zone_of(subscription.user)
    first_charge = timezone.localtime(subscription.trial_end_at, zone).date()
    subscription.kind = Subscription.Kind.REGULAR
    subscription.next_charge_date = first_charge
    subscription.renewal_day = first_charge.day
    move_renewal_on(subscription, timezone.localdate(timezone=zone))


@transaction.atomic
def snooze(subscription):
    """For "Remind me later": one extra email. Returns its time, or None if it is too late."""
    now = timezone.now()
    remind_at = min(now + SNOOZE_FOR, subscription.latest_snooze)
    if remind_at <= now:
        return None
    waiting = subscription.reminders.filter(
        type=Reminder.Type.SNOOZE, status=Reminder.Status.PENDING
    )
    waiting.update(status=Reminder.Status.CANCELLED)
    # The time is part of the key, so people can snooze again after the first one was sent.
    Reminder.objects.update_or_create(
        dedupe_key=f"{subscription.id}:snooze:{remind_at.timestamp()}",
        defaults={
            "subscription": subscription,
            "user": subscription.user,
            "type": Reminder.Type.SNOOZE,
            "remind_at": remind_at,
            "deadline_at": subscription.trial_end_at,
            "status": Reminder.Status.PENDING,
        },
    )
    subscription.snoozed_until = remind_at
    subscription.save(update_fields=["snoozed_until", "updated_at"])
    return remind_at
