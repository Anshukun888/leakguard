from django.contrib import admin

from .models import AuditLog, LoginDay


@admin.register(LoginDay)
class LoginDayAdmin(admin.ModelAdmin):
    """Read-only. Deleting stays allowed, or a user could not be deleted in /admin/."""

    list_display = ["day", "user"]
    list_filter = ["day"]
    list_select_related = ["user"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    """Read-only for everyone, so nobody can hide what they did."""

    list_display = ["created_at", "who", "action", "target"]
    list_filter = ["action"]
    list_select_related = ["admin"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
