"""Numbers and actions for the /manage/ pages.

Staff see totals, never one person's subscriptions. So nothing here returns a
service name, price or trial date together with a user.
"""

import re
from datetime import timedelta
from smtplib import SMTPException

from django.conf import settings
from django.db import transaction
from django.db.models import Avg, Count, Max, Q
from django.db.models.functions import Lower, Trim, TruncDay
from django.urls import reverse
from django.utils import timezone
from django.utils.timesince import timesince

from accounts.models import User
from accounts.services import delete_account, send_password_reset
from feedback.models import Feedback
from guides.models import CancelGuide, Category, Service
from guides.search import search_services
from guides.services import is_in_catalog, match_service
from reminders import sending
from reminders.models import (
    EmailLog,
    PushSubscription,
    Reminder,
    ReminderSettings,
    WorkerHeartbeat,
)
from reminders.services import retry_failed, settings_for
from subscriptions.models import Subscription

from . import analytics
from .audit import describe, record
from .models import AuditLog

Action = AuditLog.Action
Status = Reminder.Status

WORKER_IS_LATE_AFTER = timedelta(minutes=2)
LISTED_REMINDERS = 10
LISTED_FAILURES = 20
LISTED_CUSTOM_NAMES = 50
LISTED_MISSING = 4
LISTED_FOUND = 6
LISTED_ACTIVITY = 8
ACTIVITY_DAYS = timedelta(days=14)
ACTION_ICONS = {
    Action.RETRY: "refresh-cw",
    Action.SEND_NOW: "send",
    Action.RESET_EMAIL: "mail",
    Action.ADD: "plus",
    Action.VERIFY: "check",
    Action.REVIEW: "check",
    Action.DELETE: "trash-2",
    Action.SUSPEND: "lock",
    Action.REACTIVATE: "user",
    Action.MAKE_STAFF: "shield-check",
    Action.REMOVE_STAFF: "shield-check",
    Action.BACKUP: "download",
}
# A name that only one person typed could tell staff something about that person.
PEOPLE_PER_CUSTOM_NAME = 2


class ActionError(Exception):
    """An admin action that did not work. The page shows the text."""


def count_of(number, word):
    """1 reminder, 2 reminders"""
    return f"{number} {word}{'' if number == 1 else 's'}"


# --- Hiding personal details -------------------------------------------------


def mask_address(address):
    """sita@gmail.com becomes s***@gmail.com."""
    name, _, domain = address.rpartition("@")
    return f"{name[:1]}***@{domain}"


def mask_addresses(text):
    """Gmail's error messages often repeat the address the email was for."""
    return re.sub(r"[^\s<>()\[\]'\",;:]+@[\w.-]+\w", lambda found: mask_address(found[0]), text)


def safe_subject(subject):
    """What the email was about, without the service name and the date.

    The real subject is like "Your Netflix trial ends in 3 days (LeakGuard)". Next
    to an address it would tell staff what that person uses.
    """
    if " was deleted (" in subject:
        return "Item deleted"
    if " added, it " in subject:
        return "Item added"
    if " changed, it now " in subject:
        return "Date changed"
    if " trial ends " in subject:
        return "Trial reminder"
    if " renews " in subject:
        return "Renewal reminder"
    return "Reminder"


# --- Worker ------------------------------------------------------------------


def worker_status():
    """Is something sending the reminders? Locally that is send_reminders, on the live site
    it is cron-job.org, which calls reminders/cron.py."""
    heartbeat = WorkerHeartbeat.load()
    never = heartbeat.last_check_at is None
    is_cron = heartbeat.last_source == "cron" or (never and bool(settings.CRON_SECRET))
    status = {"is_cron": is_cron, "error": mask_addresses(heartbeat.last_error), "running": False}
    name = "Reminders" if is_cron else "Worker"
    if never:
        return {**status, "text": "Stopped, it has never run", "pill": f"{name} stopped"}
    age = timezone.now() - heartbeat.last_check_at
    late = timedelta(minutes=settings.CRON_HEALTHY_MINUTES) if is_cron else WORKER_IS_LATE_AFTER
    running = age < late
    seconds = max(0, int(age.total_seconds()))
    minutes = seconds // 60
    if seconds < 60:
        ago = f"{seconds} s"
    elif is_cron and minutes < 60:
        ago = f"{minutes} min"
    else:
        ago = timesince(heartbeat.last_check_at, depth=1)
    word = "running" if running else "stopped"
    if is_cron:
        text, last = f"Last run {ago} ago", "run"
    else:
        text, last = f"{word.capitalize()}, last check {ago} ago", "check"
    return {
        **status,
        "running": running,
        "text": text,
        "pill": f"{name} {word} · last {last} {ago} ago",
    }


def login_problem():
    """For the red line on every page: Gmail does not accept our login."""
    error = WorkerHeartbeat.load().last_error
    return error if error in (sending.LOGIN_MISSING, sending.LOGIN_REJECTED) else ""


# --- The lower part of the overview ------------------------------------------


def time_ago(moment):
    age = timesince(moment, depth=1)
    return "Just now" if age.startswith("0") else f"{age} ago"


def per_day(rows):
    """How many of these rows were made on each of the last days, with the latest time."""
    rows = rows.filter(created_at__gt=timezone.now() - ACTIVITY_DAYS).order_by()
    rows = rows.annotate(day=TruncDay("created_at", tzinfo=analytics.ZONE)).values("day")
    return rows.annotate(number=Count("pk"), latest=Max("created_at"))


def activity():
    """What happened lately, the newest first. Only counts, and what admins did."""
    items = []

    def add(icon, text, time, url_name="", query="", detail="", status=""):
        url = reverse(f"adminpanel:{url_name}") + query if url_name else ""
        items.append(
            {"icon": icon, "text": text, "time": time, "url": url, "detail": detail, "status": status}
        )

    failed_emails = EmailLog.objects.filter(
        status=EmailLog.Status.FAILED, channel=EmailLog.Channel.EMAIL
    )
    for day in per_day(User.objects.filter(is_staff=False)):
        text = "1 person signed up" if day["number"] == 1 else f"{day['number']} people signed up"
        add("user", text, day["latest"], "users")
    for day in per_day(failed_emails):
        text = f"{count_of(day['number'], 'email')} failed"
        add("mail", text, day["latest"], "emails", "?channel=email&status=failed", status="due")
    new = new_feedback().aggregate(number=Count("pk"), latest=Max("created_at"))
    if new["number"]:
        text = f"{new['number']} new feedback message{'' if new['number'] == 1 else 's'}"
        add("message-square", text, new["latest"], "feedback")
    for log in AuditLog.objects.select_related("admin")[:LISTED_ACTIVITY]:
        add(ACTION_ICONS.get(log.action, "pencil"), str(log), log.created_at, "audit", detail=log.who)
    items.sort(key=lambda item: item["time"], reverse=True)
    for item in items:
        item["ago"] = time_ago(item["time"])
    if old := guides_to_review().count():
        add("book-open", guide_text(old), None, "guides", "?review=needed", status="soon")
        items.insert(0, items.pop())  # something to do, so it stays at the top
    return items[:LISTED_ACTIVITY]


def guides_to_review():
    return CancelGuide.objects.filter(needs_review_filter())


def guide_text(number):
    return f"{count_of(number, 'cancel guide')} to check again"


def overview_context():
    """The parts of the overview that do not change with the period."""
    missing = [row for row in popular_custom_names() if not row["in_catalog"]]
    return {
        "worker": worker_status(),
        "activity": activity(),
        "guide_count": guides_to_review().count(),
        "failed_count": Reminder.objects.filter(status=Status.FAILED).count(),
        "retry_count": retryable().count(),
        "missing_names": missing[:LISTED_MISSING],
    }


def search(text):
    """Users by email and services by name, for the field at the top of every page."""
    text = text.strip()
    if not text:
        return {"q": "", "found_users": [], "found_services": []}
    services = search_services(text, Service.objects.select_related("category"))
    return {
        "q": text,
        "found_users": User.objects.filter(email__icontains=text).order_by("email")[:LISTED_FOUND],
        "found_services": services[:LISTED_FOUND],
    }


# --- Reminder health ---------------------------------------------------------


def health_context():
    counts = reminder_counts()
    failed_total = next(number for value, _, number in counts if value == Status.FAILED)
    return {
        "worker": worker_status(),
        "counts": counts,
        "failed_total": failed_total,
        "next_reminders": next_reminders(),
        "failed_reminders": failed_reminders(),
        "retry_count": retryable().count(),
        "channels": channel_rows(),
        "push_people": ReminderSettings.objects.filter(push_enabled=True).count(),
        "browsers": list(
            PushSubscription.objects.order_by("browser")
            .values("browser")
            .annotate(number=Count("pk"))
        ),
        "firefox_blocked_at": WorkerHeartbeat.load().firefox_blocked_at,
    }


def channel_rows():
    """How many tries worked, for emails and for phone alerts."""
    rows = []
    for channel, name in [("email", "Email"), ("push", "Phone alerts")]:
        logs = EmailLog.objects.filter(channel=channel)
        sent = logs.filter(status=EmailLog.Status.SENT).count()
        total = logs.count()
        rate = f"{round(100 * sent / total)}%" if total else "No data yet"
        rows.append({"name": name, "sent": sent, "failed": total - sent, "rate": rate})
    return rows


def reminder_counts():
    """[("sent", "Sent", 12), ...] with every status, also when it is 0."""
    rows = Reminder.objects.order_by().values_list("status").annotate(Count("pk"))
    counts = dict(rows)
    return [(value, label, counts.get(value, 0)) for value, label in Status.choices]


def next_reminders():
    """Service name and time only: no user, and not the names people typed themselves."""
    waiting = Reminder.objects.filter(status=Status.PENDING)
    rows = waiting.select_related("subscription__service").order_by("remind_at")
    return [
        {
            "service": r.subscription.service.name if r.subscription.service else "",
            "time": r.remind_at,
        }
        for r in rows[:LISTED_REMINDERS]
    ]


def retryable():
    """Failed reminders that can still arrive in time."""
    return Reminder.objects.filter(status=Status.FAILED, deadline_at__gt=timezone.now())


def failed_reminders():
    """No service name and no user, only what is needed to find the problem."""
    failed = Reminder.objects.filter(status=Status.FAILED).order_by("-remind_at")
    now = timezone.now()
    return [
        {
            "pk": r.pk,
            "type": r.get_type_display(),
            "time": r.remind_at,
            "error": mask_addresses(r.last_error),
            "can_retry": r.deadline_at > now,
        }
        for r in failed[:LISTED_FAILURES]
    ]


@transaction.atomic
def retry_reminder(admin, reminder_id):
    if not retry_failed(reminder_id):
        raise ActionError(
            f"Reminder {reminder_id} cannot be retried. It is not failed, or it is too late."
        )
    record(admin, Action.RETRY, f"Reminder {reminder_id}")


@transaction.atomic
def retry_all(admin):
    """Queue every failed reminder that can still arrive in time. Returns how many."""
    queued = sum(retry_failed(pk) for pk in list(retryable().values_list("pk", flat=True)))
    record(admin, Action.RETRY, f"All failed ({count_of(queued, 'reminder')})")
    return queued


def send_now(admin):
    """Send what is due. Returns a sentence, or raises ActionError if some did not go out."""
    due = len(sending.due_reminder_ids())
    # Logged first, so there is a record even if sending stops half way.
    record(admin, Action.SEND_NOW, f"{count_of(due, 'reminder')} due")
    sent = sending.send_due_reminders(lambda line: None, is_worker=False)
    if due == 0:
        return "No reminders are due."
    text = f"{count_of(sent, 'reminder')} sent."
    left = due - sent
    if left <= 0:
        return text
    error = WorkerHeartbeat.load().last_error
    if error in (sending.LOGIN_MISSING, sending.LOGIN_REJECTED):
        raise ActionError(f"{text} {error}")
    were = "was" if left == 1 else "were"
    raise ActionError(f"{text} {left} {were} not sent. The counts and the email log show why.")


# --- Email log ---------------------------------------------------------------


def email_rows(logs):
    """The rows of the email log, without the personal parts."""
    now = timezone.now()
    rows = []
    for log in logs:
        reminder = log.reminder
        # Only the last attempt gets a button. The earlier ones are about the same reminder.
        is_email = log.channel == EmailLog.Channel.EMAIL
        can_retry = (
            is_email
            and log.status == EmailLog.Status.FAILED
            and reminder is not None
            and reminder.status == Status.FAILED
            and reminder.deadline_at > now
            and reminder.attempts == log.attempt_number
        )
        rows.append(
            {
                "time": log.created_at,
                "subject": safe_subject(log.subject),
                "channel": log.get_channel_display(),
                "to": mask_address(log.to_address) if is_email else log.to_address,
                "status": log.status,
                "status_text": log.get_status_display(),
                "attempt": log.attempt_number,
                "error": mask_addresses(log.error),
                "retry_pk": reminder.pk if can_retry else None,
            }
        )
    return rows


# --- Users -------------------------------------------------------------------


def users_with_trial_count():
    """The number of trials is the only thing staff see about what a person tracks."""
    trials = Count("subscriptions", filter=Q(subscriptions__trial_end_at__isnull=False))
    # order_by is needed: a query that counts ignores the order in the model.
    return User.objects.annotate(trial_count=trials).order_by("email")


def why_not(admin, user, action):
    """Why this admin cannot do this to this user, or "" if it is fine."""
    if user.is_superuser and not admin.is_superuser:
        return "Only a superuser can change this account."
    if action == "reset-password":
        if is_blocked(user):
            return "Reactivate the account first."
        if not user.has_usable_password():
            return "This account has no password. The person logs in with Google."
    elif user == admin:
        return "You cannot do this to your own account."
    elif action == "make-staff" and user.subscriptions.exists():
        # Staff cannot open the pages for trials, so they could not change or stop these.
        return "This person tracks trials. Add a separate staff account instead."
    return ""


@transaction.atomic
def create_user(admin, form):
    user = form.save(commit=False)
    user.is_staff = form.cleaned_data["role"] == "staff"
    user.is_active = user.email_verified = form.cleaned_data["email_verified"]
    user.save()
    settings_for(user)  # creates the default reminder settings
    role = "staff" if user.is_staff else "test account"
    record(admin, Action.ADD, f"{describe(user)} ({role})")
    return user


def is_blocked(user):
    """Suspended here, or turned off in /admin/. Someone who has not confirmed their
    address cannot log in either, but staff did not do that."""
    return user.is_suspended or not (user.is_active or user.is_waiting)


@transaction.atomic
def set_suspended(admin, user, suspended):
    """The worker skips reminders of suspended accounts, and they cannot log in."""
    # /admin/ can also turn an account off. Reactivating undoes both.
    if is_blocked(user) == suspended:
        return
    user.is_suspended = suspended
    if not suspended and not user.is_waiting:
        user.is_active = True
    user.save(update_fields=["is_suspended", "is_active"])
    record(admin, Action.SUSPEND if suspended else Action.REACTIVATE, describe(user))


@transaction.atomic
def set_staff(admin, user, staff):
    if user.is_staff == staff:
        return
    user.is_staff = staff
    user.save(update_fields=["is_staff"])
    record(admin, Action.MAKE_STAFF if staff else Action.REMOVE_STAFF, describe(user))


def send_reset_email(admin, user):
    try:
        send_password_reset(user)
    except (SMTPException, OSError) as error:
        raise ActionError(
            "The email could not be sent. Check the internet connection and the Gmail login "
            "in .env, then try again."
        ) from error
    record(admin, Action.RESET_EMAIL, describe(user))


@transaction.atomic
def delete_user(admin, user):
    record(admin, Action.DELETE, describe(user))
    delete_account(user.pk)


# --- Saving and deleting services, categories, guides, feedback and settings -


@transaction.atomic
def save_form(admin, form):
    """Save any of the add and edit forms, and write it to the audit log."""
    adding = form.instance.pk is None
    saved = form.save()
    if adding or form.has_changed():
        record(admin, Action.ADD if adding else Action.CHANGE, describe(saved))
    return saved


def save_service(admin, form):
    old_logo = form.initial.get("uploaded_logo")
    service = save_form(admin, form)
    if old_logo and old_logo.name != service.uploaded_logo.name:
        delete_file(old_logo)


def delete_file(logo):
    try:
        logo.storage.delete(logo.name)
    except OSError:
        pass  # Windows refuses while a program reads it. A left-over logo does no harm.


def why_not_delete(item):
    """Why a service or category cannot be deleted, or "" if it can."""
    if isinstance(item, Category):
        used, one, many, tip = item.services.count(), "service uses", "services use", ""
    elif isinstance(item, Service):
        used, one, many = item.subscription_set.count(), "subscription uses", "subscriptions use"
        tip = " Untick Active to hide it instead."
    else:
        return ""
    if not used:
        return ""
    return f"Can't delete {item.name}: {used} {one if used == 1 else many} it.{tip}"


def delete_item(admin, item):
    logo = item.uploaded_logo if isinstance(item, Service) else None
    with transaction.atomic():
        record(admin, Action.DELETE, describe(item))
        item.delete()
    if logo:
        delete_file(logo)


# --- Cancel guides, feedback and custom services -----------------------------


def needs_review_filter():
    """The same rule as CancelGuide.needs_review, for use in filter()."""
    return Q(last_verified=None) | Q(last_verified__lt=CancelGuide.review_limit())


@transaction.atomic
def mark_all(admin, mark, items):
    """The same click for every ticked row. Returns how many."""
    for item in items:
        mark(admin, item)
    return len(items)


@transaction.atomic
def mark_verified(admin, guide):
    guide.last_verified = timezone.localdate()
    guide.save(update_fields=["last_verified"])
    record(admin, Action.VERIFY, describe(guide))


@transaction.atomic
def mark_reviewed(admin, feedback):
    if feedback.is_reviewed:
        return
    feedback.is_reviewed = True
    feedback.save(update_fields=["is_reviewed"])
    record(admin, Action.REVIEW, describe(feedback))


def new_feedback():
    return Feedback.objects.filter(is_reviewed=False)


def feedback_stats():
    return Feedback.objects.aggregate(average=Avg("rating"), total=Count("pk"))


def popular_custom_names():
    """Names people typed because the service is not in the catalog. Only counts."""
    rows = (
        Subscription.objects.exclude(custom_name="")
        .order_by()
        .values(name=Lower(Trim("custom_name")))
        .annotate(people=Count("user", distinct=True))
        .filter(people__gte=PEOPLE_PER_CUSTOM_NAME)
        .order_by("-people", "name")[:LISTED_CUSTOM_NAMES]
    )
    services = list(Service.objects.all())
    names = []
    for row in rows:
        known = is_in_catalog(row["name"], services)
        # Perhaps a typo of a service that is there. Staff decide.
        similar = None if known else match_service(row["name"], services)
        names.append({**row, "in_catalog": known, "similar": similar})
    return names
