from django.contrib import admin

from adminpanel.audit import AuditedAdminMixin

from .models import Feedback


@admin.register(Feedback)
class FeedbackAdmin(AuditedAdminMixin, admin.ModelAdmin):
    """Staff can read and delete feedback, but not write it for someone."""

    list_display = ["created_at", "user", "rating", "message"]
    list_filter = ["rating"]
    list_select_related = ["user"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
