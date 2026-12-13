"""Writes the audit log, for the /manage/ pages and for edits in Django's /admin/."""

from django.utils.text import capfirst

from core.models import SiteSettings
from guides.models import CancelGuide, Category, Service

from .models import AuditLog


def record(admin, action, target):
    AuditLog.objects.create(admin=admin, action=action, target=target[:200])


def describe(obj):
    """"Service: Netflix" for the catalog. Anything else gets a number, such as "User 12",
    because str() of a user is their email address."""
    kind = capfirst(obj._meta.verbose_name)
    if isinstance(obj, (Service, Category)):
        return f"{kind}: {obj.name}"
    if isinstance(obj, CancelGuide):
        return f"{kind}: {obj.service.name}"
    if isinstance(obj, SiteSettings):
        return kind  # there is only one
    return f"{kind} {obj.pk}"


class AuditedAdminMixin:
    """Put this first in a ModelAdmin. Django already calls these methods after every edit."""

    def log_addition(self, request, obj, message):
        record(request.user, AuditLog.Action.ADD, describe(obj))
        return super().log_addition(request, obj, message)

    def log_change(self, request, obj, message):
        record(request.user, AuditLog.Action.CHANGE, describe(obj))
        return super().log_change(request, obj, message)

    def log_deletions(self, request, queryset):
        # Django calls this just before it deletes.
        for obj in queryset:
            record(request.user, AuditLog.Action.DELETE, describe(obj))
        return super().log_deletions(request, queryset)
