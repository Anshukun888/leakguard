from django.contrib import admin

from adminpanel.audit import AuditedAdminMixin

from .models import SiteSettings


@admin.register(SiteSettings)
class SiteSettingsAdmin(AuditedAdminMixin, admin.ModelAdmin):
    """Read-only here. /manage/settings/ has the form that checks the currencies."""

    list_display = ["default_send_time", "sender_name", "default_currency"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
