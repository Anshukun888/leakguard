from django.conf import settings
from django.db import models


class AuditLog(models.Model):
    """One thing an admin did. Rows are only ever added."""

    class Action(models.TextChoices):
        RETRY = "retry", "Retried a failed reminder"
        SEND_NOW = "send_now", "Sent due reminders now"
        SUSPEND = "suspend", "Suspended"
        REACTIVATE = "reactivate", "Reactivated"
        ADD = "add", "Added"
        CHANGE = "change", "Changed"
        DELETE = "delete", "Deleted"

    # The row stays when the admin's own account is deleted.
    admin = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="audit_logs"
    )
    action = models.CharField(max_length=20, choices=Action.choices)
    # Users appear as "User 12", so a deleted person's email does not stay here.
    target = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.get_action_display()}: {self.target}"

    @property
    def who(self):
        return self.admin or "Deleted account"
