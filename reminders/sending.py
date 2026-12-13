"""Sends the reminders that are due. The send_reminders command calls this every 30 seconds."""

import time
from datetime import timedelta
from smtplib import SMTPAuthenticationError
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from core.dates import days_until_words
from core.models import SiteSettings
from core.templatetags.money import money
from subscriptions.lifecycle import catch_up_renewals

from .models import EmailLog, Reminder, WorkerHeartbeat
from .services import settings_for, upcoming_reminders

Status = Reminder.Status

RETRY_WAITS = [20, 60]  # seconds to wait after the 1st and 2nd failure
MAX_ATTEMPTS = 3
STUCK_AFTER = timedelta(minutes=10)
SECONDS_BETWEEN_EMAILS = 1

LOGIN_REJECTED = (
    "Gmail rejected the login. Check EMAIL_HOST_USER and EMAIL_HOST_PASSWORD in .env, "
    "then restart this command."
)
LOGIN_MISSING = (
    "Set EMAIL_HOST_USER and EMAIL_HOST_PASSWORD in .env, then restart this command."
)


# --- One pass over the due reminders -----------------------------------------


def send_due_reminders(write, is_worker=True, only=None):
    """Send everything that is due and return how many emails were sent.

    `write` prints one line. It is called once per sent email, and once for a
    new problem with the Gmail login. The admin button passes is_worker=False,
    so pressing it does not make a stopped worker look alive. `only` is the id of
    one reminder, to send just that one.
    """
    if is_worker:
        save_heartbeat(last_check_at=timezone.now(), last_sent_count=0)
    release_stuck()

    sent = 0
    tried = 0
    for pk in due_reminder_ids() if only is None else [only]:
        if login_is_missing():
            report_login_problem(LOGIN_MISSING, write)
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
            break
        except Exception as error:  # one bad email must not stop the others
            record_failure(reminder, subject, address, error)
        else:
            record_success(reminder, subject, address)
            sent += 1
            save_heartbeat(last_error="")
            if is_worker:
                save_heartbeat(last_check_at=timezone.now(), last_sent_count=sent)
            write(f"Sent {reminder.type} reminder to {address}")
    catch_up_renewals()  # last, so reminders for the old date were handled first
    return sent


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
    user, subscription = reminder.user, reminder.subscription
    if user.is_suspended:
        return "The account is suspended."
    if not user.is_active:
        return "The account is not active."
    if not settings_for(user).email_enabled:
        return "The user turned off all reminders."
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
            "calendar_url": site + reverse("subscriptions:calendar", args=[subscription.pk]),
            "settings_url": site + reverse("reminders:settings"),
            "turn_off_url": site + reverse("reminders:off"),
        }
        text = render_to_string(f"reminders/email/{template}.txt", context)
        html = render_to_string(f"reminders/email/{template}.html", context)

    message = EmailMultiAlternatives(
        subject=subject, body=text, from_email=SiteSettings.load().sender, to=[address]
    )
    message.attach_alternative(html, "text/html")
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
