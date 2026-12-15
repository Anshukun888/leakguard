from django.urls import path

from . import views

app_name = "reminders"

urlpatterns = [
    path("settings/", views.settings_page, name="settings"),
    path("off/", views.turn_off, name="off"),
    path("off/<str:code>/", views.unsubscribe, name="unsubscribe"),
    path("push/subscribe/", views.push_subscribe, name="push_subscribe"),
    path("push/test/", views.push_test, name="push_test"),
    path("push/token/", views.push_token, name="push_token"),
    path("push/<int:pk>/remove/", views.push_remove, name="push_remove"),
]
