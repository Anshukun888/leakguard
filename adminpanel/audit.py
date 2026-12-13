"""Writes the audit log, for the /manage/ pages and for edits in Django's /admin/."""

from .models import AuditLog


def record(admin, action, target):
    AuditLog.objects.create(admin=admin, action=action, target=target[:200])


class AuditedAdminMixin:
    """Put this first in a ModelAdmin. Django already calls these methods after every edit."""

    def audit_target(self, obj):
        """A number, not str(obj): str() of a user is their email address."""
        name = obj._meta.verbose_name
        return f"{name[0].upper()}{name[1:]} {obj.pk}"

    def log_addition(self, request, obj, message):
        record(request.user, AuditLog.Action.ADD, self.audit_target(obj))
        return super().log_addition(request, obj, message)

    def log_change(self, request, obj, message):
        record(request.user, AuditLog.Action.CHANGE, self.audit_target(obj))
        return super().log_change(request, obj, message)

    def log_deletions(self, request, queryset):
        # Django calls this just before it deletes.
        for obj in queryset:
            record(request.user, AuditLog.Action.DELETE, self.audit_target(obj))
        return super().log_deletions(request, queryset)
