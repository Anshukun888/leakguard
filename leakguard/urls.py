from django.contrib import admin
from django.urls import include, path

from reminders import cron

urlpatterns = [
    path("admin/", admin.site.urls),
    path("manage/", include("adminpanel.urls")),
    path("accounts/", include("accounts.urls")),
    path("feedback/", include("feedback.urls")),
    path("subscriptions/", include("subscriptions.urls")),
    path("reminders/", include("reminders.urls")),
    path("cron/send-reminders/", cron.send_reminders, name="cron"),
    path("", include("guides.urls")),
    path("", include("core.urls")),
]
