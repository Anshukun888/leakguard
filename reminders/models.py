from datetime import time
from zoneinfo import available_timezones

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


def validate_time_zone(name):
    if name not in available_timezones():
        raise ValidationError("Choose a time zone from the list.")


class ReminderSettings(models.Model):
    """When and where one user gets reminders."""

    class RenewalDays(models.IntegerChoices):
        NEVER = 0, "Never"
        ONE = 1, "1 day before"
        THREE = 3, "3 days before"
        SEVEN = 7, "7 days before"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reminder_settings"
    )
    email_enabled = models.BooleanField(default=True)
    # On while the user has at least one device, unless they pause it. See devices.py.
    push_enabled = models.BooleanField(default=False)
    trial_3d = models.BooleanField(default=True)
    trial_1d = models.BooleanField(default=True)
    trial_day_of = models.BooleanField(default=True)
    renewal_days = models.PositiveSmallIntegerField(
        choices=RenewalDays.choices, default=RenewalDays.THREE
    )
    send_time = models.TimeField(default=time(8, 0))
    timezone = models.CharField(
        max_length=50, default="Asia/Kathmandu", validators=[validate_time_zone]
    )
    reminder_email = models.EmailField(blank=True)  # blank = the account email

    class Meta:
        ordering = ["user"]
        verbose_name_plural = "reminder settings"

    def __str__(self):
        return f"Reminder settings for {self.user}"

    @property
    def address(self):
        return self.reminder_email or self.user.email

    @property
    def is_on(self):
        """Reminders arrive in at least one way."""
        return self.email_enabled or self.push_enabled


class PushSubscription(models.Model):
    """One browser on one device that gets phone alerts."""

    MAX_FAILURES = 5  # in a row; after that we stop trying

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="push_devices"
    )
    endpoint = models.CharField(max_length=1000, unique=True)
    # The browser's keys. Only that browser can read what we send.
    p256dh = models.CharField(max_length=100)
    auth = models.CharField(max_length=50)
    browser = models.CharField(max_length=30)
    platform = models.CharField(max_length=30)
    created_at = models.DateTimeField(auto_now_add=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    failure_count = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return self.name

    @property
    def name(self):
        return f"{self.browser} on {self.platform}"

    @property
    def is_reachable(self):
        return self.failure_count < self.MAX_FAILURES


class Reminder(models.Model):
    """One email that is waiting, was sent, or was stopped."""

    class Type(models.TextChoices):
        ADDED = "trial_added", "item added"
        CHANGED = "changed", "date changed"
        DELETED = "deleted", "item deleted"
        STOPPED = "stopped", "cancelled or not using"
        TRIAL_3D = "trial_3d", "3 days before"
        TRIAL_1D = "trial_1d", "1 day before"
        TRIAL_DAY_OF = "trial_day_of", "final day"
        RENEWAL = "renewal", "before renewal"
        SNOOZE = "snooze", "you asked for this later"

    # These are sent at once, after the user did something. The others wait for a date.
    NOTICES = [Type.ADDED, Type.CHANGED, Type.DELETED, Type.STOPPED]

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Skipped"
        CANCELLED = "cancelled", "Cancelled"
        MISSED = "missed", "Missed"

    subscription = models.ForeignKey(
        "subscriptions.Subscription", on_delete=models.CASCADE, related_name="reminders"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reminders"
    )
    type = models.CharField(max_length=20, choices=Type.choices)
    remind_at = models.DateTimeField()
    deadline_at = models.DateTimeField(help_text="When the trial ends or the charge happens.")
    # One row per subscription, type and deadline, so nobody gets the same email twice.
    dedupe_key = models.CharField(max_length=100, unique=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    # Pending: do not try before this time.
    # Sending: if it is still "sending" at this time, the worker died. Try again.
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["remind_at"]
        indexes = [models.Index(fields=["status", "remind_at"])]

    def __str__(self):
        # No service name: staff see this text in the admin.
        return f"Reminder {self.pk} ({self.get_type_display()})"


class PushDelivery(models.Model):
    """One reminder that goes to one device. The email has its own status in Reminder."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    reminder = models.ForeignKey(Reminder, on_delete=models.CASCADE, related_name="alerts")
    device = models.ForeignKey(PushSubscription, on_delete=models.CASCADE, related_name="alerts")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True, blank=True)  # the same meaning as in Reminder
    last_error = models.TextField(blank=True)

    class Meta:
        ordering = ["pk"]
        verbose_name_plural = "push deliveries"
        constraints = [
            models.UniqueConstraint(fields=["reminder", "device"], name="one_alert_per_device")
        ]
        indexes = [models.Index(fields=["status"])]

    def __str__(self):
        return f"Alert {self.pk} ({self.status})"


class EmailLog(models.Model):
    """One attempt to send one email or one phone alert. Rows are only ever added."""

    class Channel(models.TextChoices):
        EMAIL = "email", "Email"
        PUSH = "push", "Phone alert"

    class Status(models.TextChoices):
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="email_logs"
    )
    reminder = models.ForeignKey(
        Reminder, on_delete=models.SET_NULL, null=True, blank=True, related_name="email_logs"
    )
    channel = models.CharField(max_length=10, choices=Channel.choices, default=Channel.EMAIL)
    subject = models.CharField(max_length=200)
    to_address = models.CharField(max_length=254)  # for an alert: "Chrome on Android"
    status = models.CharField(max_length=10, choices=Status.choices)
    error = models.TextField(blank=True)
    attempt_number = models.PositiveSmallIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        # No subject: it names the service, and staff see this text in the admin.
        return f"{self.get_channel_display()} {self.pk} ({self.status})"


class WorkerHeartbeat(models.Model):
    """One row that shows whether send_reminders, or cron-job.org, is running."""

    last_check_at = models.DateTimeField(null=True, blank=True)
    last_sent_count = models.PositiveIntegerField(default=0)
    last_error = models.TextField(blank=True)
    last_source = models.CharField(max_length=10, blank=True)  # "worker" or "cron"
    # When the host last refused to connect to Firefox's push service.
    firefox_blocked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        if self.last_check_at is None:
            return "Worker has not run yet"
        return f"Last check {timezone.localtime(self.last_check_at):%d %b %Y %H:%M:%S}"

    @classmethod
    def load(cls):
        return cls.objects.get_or_create(pk=1)[0]
