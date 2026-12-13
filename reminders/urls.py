from django.urls import path

from . import views

app_name = "reminders"

urlpatterns = [
    path("settings/", views.settings_page, name="settings"),
    path("off/", views.turn_off, name="off"),
]
