from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("subscriptions/", include("subscriptions.urls")),
    path("reminders/", include("reminders.urls")),
    path("", include("guides.urls")),
    path("", include("core.urls")),
]
