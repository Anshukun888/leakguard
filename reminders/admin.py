from django.contrib import admin

from .models import EmailLog, Reminder, ReminderSettings, WorkerHeartbeat


class ReadOnlyAdmin(admin.ModelAdmin):
    """Staff can look but not edit. Deleting stays allowed, or staff could not delete a user."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(ReminderSettings)
class ReminderSettingsAdmin(admin.ModelAdmin):
    list_display = ["user", "email_enabled", "send_time", "timezone"]
    list_select_related = ["user"]
    raw_id_fields = ["user"]


@admin.register(Reminder)
class ReminderAdmin(ReadOnlyAdmin):
    list_display = ["id", "user", "type", "remind_at", "status", "attempts"]
    list_filter = ["status", "type"]
    list_select_related = ["user"]
    exclude = ["subscription"]


@admin.register(EmailLog)
class EmailLogAdmin(ReadOnlyAdmin):
    list_display = ["id", "to_address", "status", "attempt_number", "created_at"]
    list_filter = ["status"]
    # The subject names the service, and staff must not see what people subscribe to.
    exclude = ["subject"]


@admin.register(WorkerHeartbeat)
class WorkerHeartbeatAdmin(ReadOnlyAdmin):
    list_display = ["last_check_at", "last_sent_count", "last_error"]
