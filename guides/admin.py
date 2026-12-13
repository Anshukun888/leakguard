from django.contrib import admin

from adminpanel.audit import AuditedAdminMixin

from .models import CancelGuide, Category, Service


@admin.register(Category)
class CategoryAdmin(AuditedAdminMixin, admin.ModelAdmin):
    list_display = ["name", "slug", "sort_order"]
    prepopulated_fields = {"slug": ["name"]}


class CancelGuideInline(admin.StackedInline):
    model = CancelGuide
    extra = 0


@admin.register(Service)
class ServiceAdmin(AuditedAdminMixin, admin.ModelAdmin):
    list_display = ["name", "category", "region", "sort_order", "is_active"]
    list_editable = ["sort_order", "is_active"]
    list_filter = ["is_active", "category", "region"]
    search_fields = ["name", "aliases"]
    prepopulated_fields = {"slug": ["name"]}
    inlines = [CancelGuideInline]


@admin.register(CancelGuide)
class CancelGuideAdmin(AuditedAdminMixin, admin.ModelAdmin):
    list_display = ["service", "last_verified", "review_needed"]
    list_select_related = ["service"]
    search_fields = ["service__name"]

    @admin.display(description="Needs review")
    def review_needed(self, guide):
        return "Yes" if guide.needs_review else "No"
