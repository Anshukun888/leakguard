"""Sends the reminders that are due, as email and as phone alert.

The send_reminders command calls this every 30 seconds. On the live site, cron.py does.
"""

import time
from datetime import timedelta
from smtplib import SMTPAuthenticationError
from time import monotonic
from typing import NamedTuple
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from core.dates import days_until_words
from core.services import make_email
from core.templatetags.money import money
from subscriptions.ics import build_ics, calendar_file_name
from subscriptions.lifecycle import catch_up_renewals

from . import push
from .models import EmailLog, Reminder, WorkerHeartbeat
from .services import settings_for, upcoming_reminders
from .unsubscribe import make_link

Status = Reminder.Status

RETRY_WAITS = [20, 60]  # seconds to wait after the 1st and 2nd failure
MAX_ATTEMPTS = 3
STUCK_AFTER = timedelta(minutes=10)
SECONDS_BETWEEN_EMAILS = 1

LOGIN_REJECTED = (
    "Gmail rejected the login. Check EMAIL_HOST_USER and EMAIL_HOST_PASSWORD in .env, "
    "then restart LeakGuard."
)
LOGIN_MISSING = (
    "Set EMAIL_HOST_USER and EMAIL_HOST_PASSWORD in .env, then restart LeakGuard."
)


# --- One pass over the due reminders -----------------------------------------


class PassResult(NamedTuple):
    sent: int
    failed: int
    push_sent: int
    push_failed: int
    login_problem: bool


def send_due_reminders(write, is_worker=True, only=None):
    """Send everything that is due and return how many emails were sent.

    The admin button passes is_worker=False, so pressing it does not make a stopped
    worker look alive. `only` is the id of one reminder, to send just that one.
    """
    return run_pass(write, source="worker" if is_worker else "", only=only).sent


def run_pass(write, source="", only=None, limit=None, seconds=None):
    """One pass: first the emails, then the phone alerts. Neither can stop the other.

    `write` prints one line. It is called once per sent email or alert, and once for a
    new problem with the Gmail login. `source` is who runs the pass: "worker" for
    send_reminders, "cron" for the address in cron.py, "" for a button. A cron pass also
    has a `limit` of reminders and stops after some `seconds`; the next one goes on.
    """
    started = monotonic()

    def has_time():
        return seconds is None or monotonic() - started < seconds

    if source:
        save_heartbeat(last_check_at=timezone.now(), last_sent_count=0, last_source=source)
    release_stuck()
    due = due_reminder_ids() if only is None else [only]
    if only is None:
        push.queue_alerts(due)

    sent = failed = tried = 0
    login_problem = False
    for pk in due[:limit]:
        if not has_time():
            break
        if login_is_missing():
            report_login_problem(LOGIN_MISSING, write)
            login_problem = True
            break
        if not claim(pk):
            continue
        reminder = load(pk)
        if reminder is None or close_without_email(reminder):
            continue

        if tried:
            time.sleep(SECONDS_BETWEEN_EMAILS)
        tried += 1
        address = settings_for(reminder.user).address
        subject = ""
        try:
            message = build_email(reminder, address)
            subject = message.subject
            message.send()
        except SMTPAuthenticationError:
            # Not this reminder's fault, so it does not use up an attempt.
            Reminder.objects.filter(pk=pk).update(status=Status.PENDING, next_attempt_at=None)
            if report_login_problem(LOGIN_REJECTED, write):
                add_log(reminder, subject, address, error=LOGIN_REJECTED)
            login_problem = True
            break
        except Exception as error:  # one bad email must not stop the others
            record_failure(reminder, subject, address, error)
            failed += 1
        else:
            record_success(reminder, subject, address)
            sent += 1
            save_heartbeat(last_error="")
            if source:
                save_heartbeat(last_check_at=timezone.now(), last_sent_count=sent)
            write(f"Sent {reminder.type} reminder to {address}")

    push_sent = push_failed = 0
    if only is None:
        push_sent, push_failed = push.send_waiting(why_no_alert, has_time, write)
    catch_up_renewals()  # last, so reminders for the old date were handled first
    if source and not login_problem:
        forget_old_problem()
    return PassResult(sent, failed, push_sent, push_failed, login_problem)


def forget_old_problem():
    """This pass worked. Only a sent email proves that Gmail accepts the login again."""
    WorkerHeartbeat.objects.exclude(last_error=LOGIN_REJECTED).update(last_error="")


def remaining():
    """How many reminders that are due still wait for their email or for an alert."""
    waiting = Q(status=Status.PENDING, remind_at__lte=timezone.now())
    alerts = Q(alerts__status__in=["pending", "sending"])
    return Reminder.objects.filter(waiting | alerts).distinct().count()


def save_heartbeat(**values):
    WorkerHeartbeat.objects.update_or_create(pk=1, defaults=values)


def release_stuck():
    """A worker that was closed in the middle of an email leaves it as "sending"."""
    Reminder.objects.filter(status=Status.SENDING, next_attempt_at__lte=timezone.now()).update(
        status=Status.PENDING, next_attempt_at=None
    )


def due_reminder_ids():
    now = timezone.now()
    due = Reminder.objects.filter(status=Status.PENDING, remind_at__lte=now).filter(
        Q(next_attempt_at=None) | Q(next_attempt_at__lte=now)
    )
    return list(due.order_by("remind_at").values_list("pk", flat=True))


def claim(pk):
    """Take one reminder. If two workers try, the database lets only one succeed."""
    claimed = Reminder.objects.filter(pk=pk, status=Status.PENDING).update(
        status=Status.SENDING, next_attempt_at=timezone.now() + STUCK_AFTER
    )
    return claimed == 1


def load(pk):
    return (
        Reminder.objects.select_related("subscription__service", "user").filter(pk=pk).first()
    )


# --- Reminders that must not be sent -----------------------------------------


def close_without_email(reminder):
    """Mark the reminder missed or skipped if it must not go out."""
    if reminder.deadline_at <= timezone.now():
        status, reason = Status.MISSED, "The deadline passed before this could be sent."
    elif reason := skip_reason(reminder):
        status = Status.SKIPPED
    else:
        return False
    Reminder.objects.filter(pk=reminder.pk).update(
        status=status, last_error=reason, next_attempt_at=None
    )
    return True


def skip_reason(reminder):
    """Why the email must not go out, or ""."""
    if not settings_for(reminder.user).email_enabled:
        return "The user turned off reminder emails."
    return why_neither(reminder)


def why_no_alert(reminder):
    """The same for the phone alert."""
    if reminder.deadline_at <= timezone.now():
        return "The deadline passed before this could be sent."
    if not settings_for(reminder.user).push_enabled:
        return "The user turned off phone alerts."
    return why_neither(reminder)


def why_neither(reminder):
    user, subscription = reminder.user, reminder.subscription
    if user.is_suspended:
        return "The account is suspended."
    if not user.is_active:
        return "The account is not active."
    if subscription.mute_reminders:
        return "This subscription is muted."
    if reminder.type == Reminder.Type.STOPPED:
        # The email says it is over, so it must not go out if the user changed their mind.
        return "The subscription is active again." if subscription.is_tracked else ""
    if not subscription.is_tracked and reminder.type != Reminder.Type.DELETED:
        return f"The subscription is marked as {subscription.get_state_display().lower()}."
    return ""


# --- The email ---------------------------------------------------------------


def build_email(reminder, address):
    subscription = reminder.subscription
    # A line break in the name would make the subject invalid.
    name = " ".join(subscription.display_name.split())
    site = settings.SITE_URL.rstrip("/")
    price = money(subscription.price, subscription.currency)
    state_label = subscription.get_state_display().lower()

    with timezone.override(ZoneInfo(settings_for(reminder.user).timezone)):
        if subscription.is_trial:
            what, verb, when = "trial", "ends", subscription.ends_words
        else:
            what, verb = "subscription", "renews"
            when = days_until_words(subscription.next_charge_date)

        if reminder.type == Reminder.Type.DELETED:
            template = "deleted"
            subject = f"Your {name} {what} was deleted (LeakGuard)"
        elif reminder.type == Reminder.Type.STOPPED:
            template = "stopped"
            subject = f"Your {name} {what} is marked as {state_label} (LeakGuard)"
        elif reminder.type == Reminder.Type.ADDED:
            template = "saved"
            subject = f"{name} {what} added, it {verb} {when} (LeakGuard)"
        elif reminder.type == Reminder.Type.CHANGED:
            template = "saved"
            subject = f"{name} {what} changed, it now {verb} {when} (LeakGuard)"
        else:
            template = "trial_reminder" if subscription.is_trial else "renewal_reminder"
            subject = f"Your {name} {what} {verb} {when} (LeakGuard)"
        if subscription.is_trial:
            charge_is_ahead = not subscription.end_has_passed
        else:
            charge_is_ahead = subscription.next_charge_date >= timezone.localdate()
        turn_off_url = make_link(reminder.user)
        is_close = subscription.is_trial and subscription.urgency == "due"
        context = {
            "name": name,
            "what": what,
            "is_change": reminder.type == Reminder.Type.CHANGED,
            "subscription": subscription,
            "state_label": state_label,
            "charge_is_ahead": charge_is_ahead,
            "amount": price,
            "price": f"{price}/{subscription.cycle_word}",
            # The colour of the amount box: red on the last two days, amber before that
            "tint": "#FBEBEC" if is_close else "#FBF1DF",
            "mark": "#CF3F48" if is_close else "#C07A0C",
            "coming": upcoming_reminders(subscription),
            "item_url": site + reverse("subscriptions:detail", args=[subscription.pk]),
            "guide_url": site + reverse("subscriptions:cancel_guide", args=[subscription.pk]),
            "turn_off_url": turn_off_url,
        }
        # Gmail and others then show their own "Unsubscribe" button. It sends a POST.
        headers = {
            "List-Unsubscribe": f"<{turn_off_url}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        }
        message = make_email(subject, f"reminders/email/{template}", context, address, headers)

    if template == "saved" and subscription.is_trial:  # for Apple Calendar and Outlook
        message.attach(calendar_file_name(subscription), build_ics(subscription), "text/calendar")
    return message


# --- Recording what happened -------------------------------------------------


def add_log(reminder, subject, address, error=""):
    # The user may have deleted the item or the account while the email was going out.
    if not User.objects.filter(pk=reminder.user_id).exists():
        return
    EmailLog.objects.create(
        user_id=reminder.user_id,
        reminder=Reminder.objects.filter(pk=reminder.pk).first(),
        subject=subject[:200],
        to_address=address,
        status=EmailLog.Status.FAILED if error else EmailLog.Status.SENT,
        error=error,
        attempt_number=reminder.attempts + 1,
    )


@transaction.atomic
def record_success(reminder, subject, address):
    add_log(reminder, subject, address)
    Reminder.objects.filter(pk=reminder.pk).update(
        status=Status.SENT,
        sent_at=timezone.now(),
        attempts=reminder.attempts + 1,
        next_attempt_at=None,
        last_error="",
    )


@transaction.atomic
def record_failure(reminder, subject, address, error):
    text = f"{type(error).__name__}: {error}"
    add_log(reminder, subject, address, error=text)
    attempts = reminder.attempts + 1
    if attempts >= MAX_ATTEMPTS:
        status, next_attempt_at = Status.FAILED, None
    else:
        wait = timedelta(seconds=RETRY_WAITS[attempts - 1])
        status, next_attempt_at = Status.PENDING, timezone.now() + wait
    Reminder.objects.filter(pk=reminder.pk).update(
        status=status, attempts=attempts, next_attempt_at=next_attempt_at, last_error=text
    )


def login_is_missing():
    uses_smtp = settings.EMAIL_BACKEND == "django.core.mail.backends.smtp.EmailBackend"
    return uses_smtp and not (settings.EMAIL_HOST_USER and settings.EMAIL_HOST_PASSWORD)


def report_login_problem(text, write):
    """Save the problem and print it. Returns False if it was already reported."""
    if WorkerHeartbeat.load().last_error == text:
        return False
    save_heartbeat(last_error=text)
    write(text)
    return True
