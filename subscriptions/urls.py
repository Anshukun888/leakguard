from django.urls import path

from . import views

app_name = "subscriptions"

urlpatterns = [
    path("add/trial/", views.add, {"kind": "trial"}, name="add_trial"),
    path("add/regular/", views.add, {"kind": "regular"}, name="add_regular"),
    path("quick-add/", views.quick_add, name="quick_add"),
    path("preview/", views.preview, name="preview"),
    path("trials/", views.item_list, {"kind": "trial"}, name="trials"),
    path("regular/", views.item_list, {"kind": "regular"}, name="regular"),
    path("calendar/", views.month, name="month"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/calendar.ics", views.calendar_file, name="calendar"),
    path("<int:pk>/cancel/", views.cancel_guide, name="cancel_guide"),
    path("<int:pk>/edit/", views.edit, name="edit"),
    path("<int:pk>/delete/", views.delete, name="delete"),
    path("<int:pk>/mute/", views.set_mute, name="mute"),
    path("<int:pk>/snooze/", views.snooze_reminder, name="snooze"),
    path("<int:pk>/state/", views.set_state, name="state"),
]
