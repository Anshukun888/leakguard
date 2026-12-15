"""Phone and desktop alerts (Web Push). sending.py calls this in the same pass as the emails."""

import json
import logging
from datetime import timedelta
from time import monotonic
from typing import NamedTuple
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Q
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from pywebpush import WebPushException, webpush
from requests import Session
from requests.exceptions import ConnectionError, RequestException

from core.dates import days_until_words
from core.templatetags.money import money

from .devices import check_endpoint, remove_device
from .models import EmailLog, PushDelivery, PushSubscription, Reminder, WorkerHeartbeat
from .services import settings_for

log = logging.getLogger(__name__)
Status = PushDelivery.Status
Type = Reminder.Type

TIMEOUT = 10  # seconds for one alert
NOTICE_SECONDS = 5  # for all devices together, because the person waits for the page
RETRY_WAITS = [20, 60]  # the same rules as for the emails
MAX_ATTEMPTS = 3
STUCK_AFTER = timedelta(minutes=10)
FIREFOX_HOST = "push.services.mozilla.com"
FIREFOX_TRY_AGAIN_AFTER = timedelta(days=1)
FIREFOX_BLOCKED = "Firefox alerts blocked by host"


def is_set_up():
    return bool(settings.VAPID_PUBLIC_KEY and settings.VAPID_PRIVATE_KEY)


# --- What the alert says -----------------------------------------------------


def message_for(reminder):
    """What the service worker (templates/core/sw.js) gets."""
    is_notice = reminder.type in Reminder.NOTICES
    return notice_message(reminder) if is_notice else reminder_message(reminder)


def notice_message(reminder):
    """For what the person just did. No buttons: there is nothing to put off."""
    subscription = reminder.subscription
    name = " ".join(subscription.display_name.split())
    what = "trial" if subscription.is_trial else "subscription"
    url = reverse("subscriptions:detail", args=[subscription.pk])
    if reminder.type == Type.DELETED:
        title = f"{name} {what} deleted"
        body = f"This does not cancel it with {name}."
        url = reverse("core:dashboard")  # the item is gone
    elif reminder.type == Type.STOPPED:
        title = f"{name} marked as {subscription.get_state_display().lower()}"
        body = f"Also cancel it with {name}, or you may still be charged."
    else:
        is_change = reminder.type == Type.CHANGED
        title = f"{name} {what} {'changed' if is_change else 'added'}"
        if subscription.is_trial:
            zone = ZoneInfo(settings_for(reminder.user).timezone)
            end = timezone.localtime(subscription.trial_end_at, zone)
            verb, day = "ends", date_format(end, "l j F, g:i A")
        else:
            verb, day = "renews", date_format(subscription.next_charge_date, "l j F")
        body = f"It {'now ' if is_change else ''}{verb} {day}."
    return with_pictures(
        {
            "title": title,
            "body": body,
            "tag": f"reminder-{reminder.pk}",
            "data": {"url": url},
            "actions": [],
        }
    )


def reminder_message(reminder):
    """For the reminders before a trial ends or a subscription renews."""
    subscription = reminder.subscription
    name = " ".join(subscription.display_name.split())
    price = money(subscription.price, subscription.currency)
    with timezone.override(ZoneInfo(settings_for(reminder.user).timezone)):
        if subscription.is_trial:
            title = f"{name} trial ends {subscription.ends_words}"
        else:
            title = f"{name} renews {days_until_words(subscription.next_charge_date)}"
    unless = " unless you cancel" if subscription.is_trial else ""
    page = [subscription.pk]
    message = {
        "title": title,
        "body": f"You'll be charged {price}/{subscription.cycle_word}{unless}.",
        "tag": f"reminder-{reminder.pk}",
        "data": {
            "url": reverse("subscriptions:detail", args=page) + "#decide",
            "guide": reverse("subscriptions:cancel_guide", args=page),
        },
        "actions": [{"action": "guide", "title": "Open cancel guide"}],
    }
    if subscription.is_trial:
        message["data"]["snooze"] = reverse("subscriptions:snooze", args=page)
        message["actions"].append({"action": "snooze", "title": "Remind me later"})
    return with_pictures(message)


def test_message():
    return with_pictures(
        {
            "title": "Test alert from LeakGuard",
            "body": "Phone alerts work on this device.",
            "tag": "test",
            "data": {"url": reverse("reminders:settings") + "#phone-alerts"},
            "actions": [],
        }
    )


def with_pictures(message):
    return {
        **message,
        "icon": static("icons/app/icon-192.png"),
        "badge": static("icons/app/badge-96.png"),
    }


# --- One alert to one device -------------------------------------------------


class Outcome(NamedTuple):
    error: str = ""  # empty when it was sent
    is_gone: bool = False  # the browser removed the subscription
    is_refused: bool = False  # the push service said no. No internet is not the device's fault.
    is_blocked: bool = False  # our host does not let us reach Firefox's push service


def deliver(device, message, ttl, urgent=False, timeout=TIMEOUT):
    """Send one alert. Never raises, so one device cannot stop the others."""
    try:
        check_endpoint(device.endpoint)  # again, for addresses saved when the rule was weaker
    except ValidationError as error:
        return Outcome(error.message, is_gone=True)
    session = Session()
    session.max_redirects = 0  # the address was checked, the one it sends us to was not
    try:
        webpush(
            subscription_info={
                "endpoint": device.endpoint,
                "keys": {"p256dh": device.p256dh, "auth": device.auth},
            },
            data=json.dumps(message),
            vapid_private_key=settings.VAPID_PRIVATE_KEY,
            vapid_claims={"sub": settings.VAPID_SUBJECT},  # a new one each time: webpush changes it
            headers={"Urgency": "high" if urgent else "normal"},
            ttl=max(0, int(ttl)),
            timeout=timeout,
            requests_session=session,
        )
    except WebPushException as error:
        code = getattr(error.response, "status_code", None)
        text = f"The push service answered {code}." if code else f"WebPushException: {error}"
        return Outcome(text, is_gone=code in (404, 410), is_refused=True)
    except RequestException as error:
        if is_firefox(device) and was_turned_away(error):
            return Outcome(FIREFOX_BLOCKED, is_blocked=True)
        return Outcome(f"{type(error).__name__}: the push service could not be reached.")
    except Exception as error:
        return Outcome(f"{type(error).__name__}: {error}", is_refused=True)
    return Outcome()


def is_firefox(device):
    return f"{FIREFOX_HOST}/" in device.endpoint


def was_turned_away(error):
    """The host's proxy or firewall said no. Having no internet at all looks different."""
    text = str(error).lower()
    return isinstance(error, ConnectionError) and ("403 forbidden" in text or "refused" in text)


def firefox_is_blocked():
    """False again after a day, so we notice when the host starts to allow it."""
    since = WorkerHeartbeat.load().firefox_blocked_at
    return since is not None and timezone.now() - since < FIREFOX_TRY_AGAIN_AFTER


def note_result(device, outcome):
    """Delete a device that is gone, count refusals in a row, and remember a Firefox block."""
    rows = PushSubscription.objects.filter(pk=device.pk)
    if outcome.is_gone:
        if device := rows.first():
            remove_device(device)
    elif outcome.is_refused:
        rows.update(failure_count=F("failure_count") + 1)
    elif outcome.is_blocked:
        WorkerHeartbeat.objects.update_or_create(
            pk=1, defaults={"firefox_blocked_at": timezone.now()}
        )
    elif not outcome.error:
        rows.update(failure_count=0, last_success_at=timezone.now())
        if is_firefox(device):
            WorkerHeartbeat.objects.filter(pk=1).update(firefox_blocked_at=None)


# --- The queue ---------------------------------------------------------------


def queue_alerts(reminder_ids):
    """One row for each device of the person, for each of these reminders.

    This comes before the emails. A row is made once, so when an email has to be
    tried again, the alert does not come twice.
    """
    if not is_set_up():
        return
    reminders = (
        Reminder.objects.filter(pk__in=reminder_ids, user__reminder_settings__push_enabled=True)
        .exclude(type__in=Reminder.NOTICES)  # add_notice() in services.py made their rows
        .select_related("user")
        .prefetch_related("user__push_devices")
    )
    skip_firefox = firefox_is_blocked()
    PushDelivery.objects.bulk_create(
        [
            PushDelivery(reminder=reminder, device=device)
            for reminder in reminders
            for device in reminder.user.push_devices.all()
            if device.is_reachable and not (skip_firefox and is_firefox(device))
        ],
        ignore_conflicts=True,
    )


def devices_for(user):
    """The devices that can get an alert now."""
    if not is_set_up() or not settings_for(user).push_enabled:
        return []
    skip_firefox = firefox_is_blocked()
    return [
        device
        for device in user.push_devices.all()
        if device.is_reachable and not (skip_firefox and is_firefox(device))
    ]


def send_notice_alerts(reminder, why_not):
    """Send the alerts of one notice now. Returns how many went out, and never raises.

    What does not go out in time waits for the next cron pass.
    """
    sent = 0
    ends = monotonic() + NOTICE_SECONDS
    rows = PushDelivery.objects.filter(reminder=reminder, status=Status.PENDING)
    try:
        for pk in list(rows.order_by("pk").values_list("pk", flat=True)):
            left = ends - monotonic()
            if left < 1:
                break
            row = claim(pk)
            if row is None:
                continue
            # The limit counts once for connecting and once for the answer, so half for each.
            outcome = send_row(row, why_not, timeout=left / 2)
            sent += outcome is not None and not outcome.error
        rows.filter(attempts=0).update(next_attempt_at=None)  # cron need not wait for these
    except Exception:
        log.exception("The alerts of a notice failed")
    return sent


def waiting():
    return PushDelivery.objects.filter(status=Status.PENDING).filter(
        Q(next_attempt_at=None) | Q(next_attempt_at__lte=timezone.now())
    )


def send_waiting(why_not, has_time, write):
    """Send the alerts in the queue. Returns (sent, failed).

    `why_not` says why a reminder must not go out any more. `has_time` is False
    when the pass should stop.
    """
    if not is_set_up():
        return 0, 0
    # A pass that was closed in the middle of an alert leaves it as "sending".
    PushDelivery.objects.filter(
        status=Status.SENDING, next_attempt_at__lte=timezone.now()
    ).update(status=Status.PENDING, next_attempt_at=None)

    sent = failed = 0
    # Read once: the block that this pass finds is kept in the variable.
    firefox_is_off = firefox_is_blocked()
    for pk in list(waiting().order_by("reminder__deadline_at", "pk").values_list("pk", flat=True)):
        if not has_time():
            break
        row = claim(pk)
        if row is None:
            continue
        outcome = send_row(row, why_not, firefox_is_off)
        if outcome is None:
            continue
        firefox_is_off = firefox_is_off or outcome.is_blocked
        if outcome.error:
            failed += 1
        else:
            sent += 1
            write(f"Sent {row.reminder.type} alert to {row.device.name}")
    return sent, failed


def send_row(row, why_not, firefox_is_off=False, timeout=TIMEOUT):
    """Send one claimed alert and write down the result. None if it must not go out any more."""
    reason = why_not(row.reminder)
    if not row.device.is_reachable:
        reason = "The device is not reachable."
    elif firefox_is_off and is_firefox(row.device):
        reason = FIREFOX_BLOCKED
    if reason:
        close(row, Status.CANCELLED, reason, row.attempts)
        return None
    message = message_for(row.reminder)
    time_left = row.reminder.deadline_at - timezone.now()
    # Urgent: also when the phone sleeps.
    urgent = row.reminder.type in (Type.TRIAL_DAY_OF, *Reminder.NOTICES)
    outcome = deliver(row.device, message, time_left.total_seconds(), urgent, timeout)
    record(row, message, outcome)
    return outcome


def claim(pk):
    """Take one alert. None if another pass has it, or it was deleted a moment ago."""
    claimed = PushDelivery.objects.filter(pk=pk, status=Status.PENDING).update(
        status=Status.SENDING, next_attempt_at=timezone.now() + STUCK_AFTER
    )
    if not claimed:
        return None
    rows = PushDelivery.objects.select_related(
        "device", "reminder__user", "reminder__subscription__service"
    )
    return rows.filter(pk=pk).first()


def close(row, status, text="", attempts=0, next_attempt_at=None):
    PushDelivery.objects.filter(pk=row.pk).update(
        status=status, last_error=text, attempts=attempts, next_attempt_at=next_attempt_at
    )


@transaction.atomic
def record(row, message, outcome):
    attempts = row.attempts + 1
    add_log(row, message, outcome, attempts)
    if not outcome.error:
        close(row, Status.SENT, attempts=attempts)
        # With emails off, this alert was the reminder.
        Reminder.objects.filter(pk=row.reminder_id, status=Reminder.Status.SKIPPED).update(
            status=Reminder.Status.SENT, sent_at=timezone.now(), last_error=""
        )
    elif outcome.is_blocked or attempts >= MAX_ATTEMPTS:
        close(row, Status.FAILED, outcome.error, attempts)
    else:
        again_at = timezone.now() + timedelta(seconds=RETRY_WAITS[attempts - 1])
        close(row, Status.PENDING, outcome.error, attempts, again_at)
    note_result(row.device, outcome)  # last: it may delete the device, and this row with it


def add_log(row, message, outcome, attempts):
    reminder = Reminder.objects.filter(pk=row.reminder_id).first()
    if reminder is None:
        return  # deleted while the alert was going out
    EmailLog.objects.create(
        user_id=reminder.user_id,
        reminder=reminder,
        channel=EmailLog.Channel.PUSH,
        subject=message["title"][:200],
        to_address=row.device.name,
        status=EmailLog.Status.FAILED if outcome.error else EmailLog.Status.SENT,
        error=outcome.error,
        attempt_number=attempts,
    )


# --- The "Send a test alert" button ------------------------------------------


def send_test(user):
    """One alert to each device of this person. Returns (how many worked, names of the others)."""
    worked, problems = 0, []
    for device in list(user.push_devices.all()):
        outcome = deliver(device, test_message(), ttl=300, urgent=True)
        note_result(device, outcome)
        if outcome.error:
            problems.append(device.name)
        else:
            worked += 1
    return worked, problems
