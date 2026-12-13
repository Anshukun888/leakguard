"""Numbers and actions for the /manage/ pages.

Staff see totals, never one person's subscriptions. So nothing here returns a
service name together with a user.
"""

from datetime import timedelta

from django.db import transaction
from django.db.models import Count, F, Q
from django.db.models.functions import Lower, Trim
from django.utils import timezone
from django.utils.timesince import timesince

from accounts.models import User
from accounts.services import delete_account
from guides.models import CancelGuide
from reminders import sending
from reminders.models import Reminder, WorkerHeartbeat
from reminders.services import retry_failed
from subscriptions.models import Subscription

from .audit import record
from .models import AuditLog

Action = AuditLog.Action
Status = Reminder.Status

WORKER_IS_LATE_AFTER = timedelta(minutes=2)
LISTED_REMINDERS = 10
LISTED_FAILURES = 20
# A name that only one person typed could tell staff something about that person.
PEOPLE_PER_CUSTOM_NAME = 2


# --- Numbers -----------------------------------------------------------------


def trial_stats():
    # A kept trial becomes a regular subscription but keeps its trial end date.
    cancelled_in_time = Q(
        state=Subscription.State.CANCELLED, cancelled_at__lt=F("trial_end_at")
    )
    return Subscription.objects.filter(trial_end_at__isnull=False).aggregate(
        added=Count("pk"),
        cancelled_in_time=Count("pk", filter=cancelled_in_time),
        kept=Count("pk", filter=Q(state=Subscription.State.KEPT)),
    )


def reminder_counts():
    """[("sent", "Sent", 12), ...] with every status, also when it is 0."""
    rows = Reminder.objects.order_by().values_list("status").annotate(Count("pk"))
    counts = dict(rows)
    return [(value, label, counts.get(value, 0)) for value, label in Status.choices]


def popular_custom_names():
    """Names people typed because the service is not in the catalog."""
    return (
        Subscription.objects.exclude(custom_name="")
        .order_by()
        .values(name=Lower(Trim("custom_name")))
        .annotate(people=Count("user", distinct=True))
        .filter(people__gte=PEOPLE_PER_CUSTOM_NAME)
        .order_by("-people", "name")[:10]
    )


def worker_status():
    heartbeat = WorkerHeartbeat.load()
    if heartbeat.last_check_at is None:
        return {
            "running": False,
            "text": "Stopped, it has never run",
            "error": heartbeat.last_error,
        }
    age = timezone.now() - heartbeat.last_check_at
    running = age < WORKER_IS_LATE_AFTER
    seconds = max(0, int(age.total_seconds()))
    ago = f"{seconds} s" if seconds < 60 else timesince(heartbeat.last_check_at, depth=1)
    return {
        "running": running,
        "text": f"{'Running' if running else 'Stopped'}, last check {ago} ago",
        "error": heartbeat.last_error,
    }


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


def failed_reminders():
    """No service name, because the error text can contain the user's email address."""
    failed = Reminder.objects.filter(status=Status.FAILED).order_by("-remind_at")
    now = timezone.now()
    return [
        {
            "pk": r.pk,
            "type": r.get_type_display(),
            "time": r.remind_at,
            "error": r.last_error,
            "can_retry": r.deadline_at > now,
        }
        for r in failed[:LISTED_FAILURES]
    ]


def overview_context():
    counts = reminder_counts()
    totals = {value: number for value, _, number in counts}
    guides = CancelGuide.objects.select_related("service")
    return {
        "user_count": User.objects.count(),
        "trials": trial_stats(),
        "counts": counts,
        "totals": totals,
        "worker": worker_status(),
        "next_reminders": next_reminders(),
        "failed_reminders": failed_reminders(),
        "custom_names": popular_custom_names(),
        "people_per_name": PEOPLE_PER_CUSTOM_NAME,
        "guides_to_review": [guide for guide in guides if guide.needs_review],
    }


# --- Actions. Each one writes to the audit log. ------------------------------


def count_reminders(number):
    return f"{number} reminder{'' if number == 1 else 's'}"


@transaction.atomic
def retry_reminder(admin, reminder_id):
    if not retry_failed(reminder_id):
        return False
    record(admin, Action.RETRY, f"Reminder {reminder_id}")
    return True


def send_now(admin):
    """Send what is due. Returns (worked, message for the admin)."""
    due = len(sending.due_reminder_ids())
    # Logged first, so there is a record even if sending stops half way.
    record(admin, Action.SEND_NOW, f"{count_reminders(due)} due")
    sent = sending.send_due_reminders(lambda line: None, is_worker=False)
    if due == 0:
        return True, "No reminders are due."
    text = f"{count_reminders(sent)} sent."
    left = due - sent
    if left <= 0:
        return True, text
    error = WorkerHeartbeat.load().last_error
    if error in (sending.LOGIN_MISSING, sending.LOGIN_REJECTED):
        return False, f"{text} {error}"
    were = "was" if left == 1 else "were"
    return False, f"{text} {left} {were} not sent. The counts and the email log show why."


@transaction.atomic
def set_suspended(admin, user, suspended):
    """The worker skips reminders of suspended accounts, and they cannot log in."""
    if user.is_suspended == suspended:
        return
    user.is_suspended = suspended
    user.save(update_fields=["is_suspended"])
    record(admin, Action.SUSPEND if suspended else Action.REACTIVATE, f"User {user.pk}")


@transaction.atomic
def delete_user(admin, user):
    record(admin, Action.DELETE, f"User {user.pk}")
    delete_account(user.pk)
