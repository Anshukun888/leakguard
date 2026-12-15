from django.contrib import admin

from adminpanel.audit import AuditedAdminMixin

from .models import EmailLog, Reminder, ReminderSettings, WorkerHeartbeat


class ReadOnlyAdmin(AuditedAdminMixin, admin.ModelAdmin):
    """Staff can look but not edit. Deleting stays allowed, or staff could not delete a user."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(ReminderSettings)
class ReminderSettingsAdmin(AuditedAdminMixin, admin.ModelAdmin):
    list_display = ["user", "email_enabled", "push_enabled", "send_time", "timezone"]
    list_select_related = ["user"]
    raw_id_fields = ["user"]


@admin.register(Reminder)
class ReminderAdmin(ReadOnlyAdmin):
    list_display = ["id", "type", "remind_at", "status", "attempts"]
    list_filter = ["status", "type"]
    # No user: /manage/ lists services by time, and the two together would tell
    # staff who uses what.
    exclude = ["subscription", "user", "dedupe_key"]


@admin.register(EmailLog)
class EmailLogAdmin(ReadOnlyAdmin):
    list_display = ["id", "channel", "to_address", "status", "attempt_number", "created_at"]
    list_filter = ["channel", "status"]
    # The subject names the service, and staff must not see what people subscribe to.
    exclude = ["subject"]


@admin.register(WorkerHeartbeat)
class WorkerHeartbeatAdmin(ReadOnlyAdmin):
    list_display = ["last_check_at", "last_sent_count", "last_error"]
