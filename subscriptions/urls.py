from django.urls import path

from . import views

app_name = "subscriptions"

urlpatterns = [
    path("add/trial/", views.add, {"kind": "trial"}, name="add_trial"),
    path("add/regular/", views.add, {"kind": "regular"}, name="add_regular"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/edit/", views.edit, name="edit"),
    path("<int:pk>/delete/", views.delete, name="delete"),
    path("<int:pk>/mute/", views.set_mute, name="mute"),
    path("<int:pk>/state/", views.set_state, name="state"),
]
