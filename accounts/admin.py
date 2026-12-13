from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from adminpanel.audit import AuditedAdminMixin

from .models import User


@admin.register(User)
class UserAdmin(AuditedAdminMixin, DjangoUserAdmin):
    """Django's user admin, changed to use email instead of a username."""

    ordering = ["email"]
    list_display = ["email", "first_name", "is_active", "is_suspended", "is_staff", "created_at"]
    list_filter = ["is_active", "is_suspended", "is_staff"]
    search_fields = ["email", "first_name"]
    readonly_fields = ["last_login", "created_at"]
    fieldsets = [
        (None, {"fields": ["email", "password", "first_name"]}),
        ("Access", {"fields": ["is_active", "is_suspended", "is_staff", "is_superuser"]}),
        ("Dates", {"fields": ["last_login", "created_at"]}),
    ]
    add_fieldsets = [
        (None, {"fields": ["email", "usable_password", "password1", "password2"]}),
    ]
