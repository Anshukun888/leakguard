from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import models


class LoginDay(models.Model):
    """One row for each day a person logged in.

    Django keeps only the last login. That is not enough to say how many people
    logged in last week, so the analytics page needs this.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="login_days"
    )
    day = models.DateField()

    class Meta:
        ordering = ["-day"]
        constraints = [models.UniqueConstraint(fields=["user", "day"], name="one_row_per_day")]

    def __str__(self):
        return f"User {self.user_id} on {self.day}"


class AddOnlyQuerySet(models.QuerySet):
    """Stops AuditLog.objects.filter(...).update() and .delete()."""

    def update(self, **values):
        raise PermissionDenied("The audit log cannot be changed.")

    def delete(self):
        raise PermissionDenied("The audit log cannot be deleted.")


class AuditLog(models.Model):
    """One thing an admin did. Rows are only ever added."""

    class Action(models.TextChoices):
        RETRY = "retry", "Retried a failed reminder"
        SEND_NOW = "send_now", "Sent due reminders now"
        SUSPEND = "suspend", "Suspended"
        REACTIVATE = "reactivate", "Reactivated"
        MAKE_STAFF = "make_staff", "Made staff"
        REMOVE_STAFF = "remove_staff", "Removed from staff"
        RESET_EMAIL = "reset_email", "Sent password reset email"
        ADD = "add", "Added"
        CHANGE = "change", "Changed"
        VERIFY = "verify", "Marked as verified"
        REVIEW = "review", "Marked as reviewed"
        DELETE = "delete", "Deleted"
        BACKUP = "backup", "Downloaded a database backup"

    # The row stays when the admin's own account is deleted.
    admin = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="audit_logs"
    )
    action = models.CharField(max_length=20, choices=Action.choices)
    # Users appear as "User 12", so a deleted person's email does not stay here.
    target = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AddOnlyQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.get_action_display()}: {self.target}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PermissionDenied("The audit log cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionDenied("The audit log cannot be deleted.")

    @property
    def who(self):
        return self.admin or "Deleted account"
