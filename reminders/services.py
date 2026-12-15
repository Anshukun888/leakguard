"""Decides which reminders exist and when. sending.py sends them."""

from datetime import UTC, datetime, time, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone

from core.models import SiteSettings
from subscriptions.models import TRACKED, Subscription

from .models import PushDelivery, Reminder, ReminderSettings

Type = Reminder.Type
Status = Reminder.Status


class Planned(NamedTuple):
    """A reminder that should exist, before it is compared with the database."""

    type: str
    remind_at: datetime
    deadline_at: datetime
    key: str


def settings_for(user):
    """The user's settings. Accounts made by createsuperuser get theirs here."""
    try:
        return user.reminder_settings
    except ReminderSettings.DoesNotExist:
        defaults = {"send_time": SiteSettings.load().default_send_time}
        return ReminderSettings.objects.get_or_create(user=user, defaults=defaults)[0]


def make_key(subscription, reminder_type, deadline_at):
    # Always UTC, so the same moment never gives two different keys.
    return f"{subscription.id}:{reminder_type}:{deadline_at.astimezone(UTC).isoformat()}"


def planned_reminders(subscription, settings):
    """Every reminder the settings ask for, including any whose time has passed."""
    zone = ZoneInfo(settings.timezone)

    def at_send_time(day):
        return datetime.combine(day, settings.send_time, tzinfo=zone)

    times = []  # (type, remind_at)
    if subscription.is_trial:
        deadline = subscription.trial_end_at
        last_day = deadline.astimezone(zone).date()
        if settings.trial_3d:
            times.append((Type.TRIAL_3D, at_send_time(last_day - timedelta(days=3))))
        if settings.trial_1d:
            times.append((Type.TRIAL_1D, at_send_time(last_day - timedelta(days=1))))
        if settings.trial_day_of:
            two_hours_before = deadline.astimezone(UTC) - timedelta(hours=2)
            times.append((Type.TRIAL_DAY_OF, min(at_send_time(last_day), two_hours_before)))
    else:
        # The charge can happen at any time that day, so count from its first minute.
        charge_day = subscription.next_charge_date
        deadline = datetime.combine(charge_day, time(0), tzinfo=zone)
        if settings.renewal_days:
            remind_day = charge_day - timedelta(days=settings.renewal_days)
            times.append((Type.RENEWAL, at_send_time(remind_day)))

    return [
        Planned(kind, remind_at, deadline, make_key(subscription, kind, deadline))
        for kind, remind_at in times
    ]


def is_too_short(item, now):
    """A trial that ends within a day gets only the final reminder."""
    return item.type == Type.TRIAL_1D and item.deadline_at - now < timedelta(hours=24)


def preview_reminders(subscription):
    """What schedule_reminders() would plan for an item that is not saved yet."""
    now = timezone.now()
    planned = planned_reminders(subscription, settings_for(subscription.user))
    wanted = [item for item in planned if item.remind_at > now and not is_too_short(item, now)]
    return [{"at": item.remind_at, "label": Type(item.type).label} for item in wanted]


@transaction.atomic
def schedule_reminders(subscription):
    """Make the pending reminders match the subscription. Safe to call again.

    Call this after every change to a subscription or to the reminder settings.
    Only pending and cancelled rows change. Sent reminders are never touched.
    """
    if not subscription.is_tracked or subscription.mute_reminders:
        cancel_pending(subscription)
        return

    now = timezone.now()
    planned = planned_reminders(subscription, settings_for(subscription.user))

    # 1. Stop what is no longer wanted. A snooze stays unless the trial end moved.
    unwanted = subscription.reminders.filter(status=Status.PENDING).exclude(
        dedupe_key__in=[item.key for item in planned]
    )
    unwanted = unwanted.exclude(type__in=Reminder.NOTICES)
    if subscription.is_trial:
        unwanted = unwanted.exclude(
            type=Type.SNOOZE, deadline_at=subscription.trial_end_at
        )
    unwanted.update(status=Status.CANCELLED)

    # 2. Create what is missing, and move what has a new time.
    for item in planned:
        if item.remind_at <= now:
            continue  # never in the past; a row that is already due stays as it is
        existing = subscription.reminders.filter(dedupe_key=item.key)
        if is_too_short(item, now) and not existing.exists():
            continue
        _, created = Reminder.objects.get_or_create(
            dedupe_key=item.key,
            defaults={
                "subscription": subscription,
                "user": subscription.user,
                "type": item.type,
                "remind_at": item.remind_at,
                "deadline_at": item.deadline_at,
            },
        )
        if not created:
            # Cancelled rows come back here, for example after unmuting.
            existing.filter(status__in=[Status.PENDING, Status.CANCELLED]).update(
                status=Status.PENDING,
                remind_at=item.remind_at,
                attempts=0,
                next_attempt_at=None,
                last_error="",
            )


# So long, only the request that made a notice sends it. A cron pass at the same moment leaves
# it alone, and takes over later if the request did not get that far.
RESERVED_FOR = timedelta(minutes=1)


@transaction.atomic
def add_notice(subscription, notice, devices=(), no_email=""):
    """A notice that goes out now, because the user added, changed, stopped or deleted something.

    It makes one alert for each of the `devices`. `no_email` says why no email goes with it.
    """
    now = timezone.now()
    useless_after = now + timedelta(days=1)
    if subscription.is_trial and notice not in (Type.DELETED, Type.STOPPED):
        useless_after = min(useless_after, subscription.trial_end_at)
    # An older notice that is still waiting would now say the wrong thing.
    subscription.reminders.filter(status=Status.PENDING, type__in=Reminder.NOTICES).update(
        status=Status.CANCELLED
    )
    PushDelivery.objects.filter(
        reminder__subscription=subscription,
        reminder__type__in=Reminder.NOTICES,
        status=PushDelivery.Status.PENDING,
    ).update(status=PushDelivery.Status.CANCELLED)
    reminder = Reminder.objects.create(
        dedupe_key=f"{subscription.id}:{notice}:{now.timestamp()}",
        subscription=subscription,
        user=subscription.user,
        type=notice,
        remind_at=now,
        deadline_at=useless_after,
        status=Status.SKIPPED if no_email else Status.PENDING,
        last_error=no_email,
        next_attempt_at=None if no_email else now + RESERVED_FOR,
    )
    PushDelivery.objects.bulk_create(
        PushDelivery(reminder=reminder, device=device, next_attempt_at=now + RESERVED_FOR)
        for device in devices
    )
    return reminder


def cancel_pending(subscription):
    """Stop every reminder that has not been sent yet."""
    subscription.reminders.filter(status=Status.PENDING).update(status=Status.CANCELLED)


def retry_failed(reminder_id):
    """Put a failed reminder back in the queue. False if it is not failed or it is too late."""
    changed = Reminder.objects.filter(
        pk=reminder_id, status=Status.FAILED, deadline_at__gt=timezone.now()
    ).update(status=Status.PENDING, attempts=0, next_attempt_at=None, last_error="")
    return changed == 1


def reschedule_all(user):
    """Apply changed settings to everything the user is tracking."""
    items = Subscription.objects.filter(TRACKED, user=user)
    for subscription in items.select_related("user__reminder_settings"):
        schedule_reminders(subscription)


def upcoming_reminders(subscription):
    return subscription.reminders.filter(
        status=Status.PENDING, remind_at__gt=timezone.now()
    )


def turn_off_all(user):
    settings = settings_for(user)
    settings.email_enabled = False
    settings.push_enabled = False
    settings.save()
